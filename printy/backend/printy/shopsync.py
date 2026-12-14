"""Stock sync with the shop site, through its "printy" function.

Printy sends the stock moves of the pieces linked to the site (Model.shop_part), what
its spools can still make and whether a supply is missing. It receives the site's
sales, refunds and corrections, and the pieces to make for orders taken without stock.
A piece made while an order waits for it goes to that order (a sale here).

Moves that came from the site carry source="shop" and are never sent back.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
import unicodedata
from contextlib import suppress
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import forecast, production
from . import settings as settings_store
from .db import SessionLocal, utcnow
from .ha import ha
from .models import Model, StockMove
from .spoolman import SpoolmanError, spoolman

log = logging.getLogger("printy.shop")

SHOP = "shop"
NOT_ON_SHOP = "none"
# The site is asked every 10 minutes (orders are rare); a change in Printy's stock is
# sent at once (poke), and opening Printy asks again if the last exchange is older
# than FRESH_S (freshen).
INTERVAL_S = 600
FRESH_S = 60
MAX_MOVES = 400


class ShopError(Exception):
    pass


def norm(text: str | None) -> str:
    """Lowercase, without accents: "Pêche" -> "peche"."""
    t = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()


def color_name(part: dict) -> str:
    """The colour as the site writes it: "Socle Cannelé · Vert sauge" -> "Vert sauge"."""
    label = str(part.get("label") or "")
    if "·" in label:
        return label.split("·")[-1].strip()
    return str(part.get("color") or "").capitalize()


class Catalog:
    """The site's pieces, and how Printy's pieces and colours map to them."""

    def __init__(self, parts: list[dict] | None, overrides: dict[str, str] | None = None) -> None:
        self.parts = {p["sku"]: p for p in parts or [] if isinstance(p, dict) and isinstance(p.get("sku"), str)}
        self.codes = {p["color"] for p in self.parts.values() if p.get("color")}
        self.by_name = {norm(color_name(p)): p["color"] for p in self.parts.values() if p.get("color")}
        self.overrides = overrides or {}

    def code(self, variant: str) -> str | None:
        """Site colour code of a Printy colour: its name, or one of its words ("Vert sauge
        mat" -> "vert"), or the choice made in the settings."""
        if variant in self.overrides:
            chosen = self.overrides[variant]
            return chosen if chosen in self.codes else None
        n = norm(variant)
        if n in self.by_name:
            return self.by_name[n]
        if n in self.codes:
            return n
        words = set(re.split(r"[^a-z0-9]+", n))
        hits = [c for c in self.codes if c in words]
        return hits[0] if len(hits) == 1 else None

    @staticmethod
    def linked(model: Model) -> bool:
        return model.kind != production.SUPPLY and bool(model.shop_part) and model.shop_part != NOT_ON_SHOP

    def sku(self, model: Model, variant: str) -> str | None:
        if not self.linked(model):
            return None
        part = model.shop_part or ""
        if part.startswith("shade:"):
            return part if part in self.parts else None  # one colour on the site
        code = self.code(variant)
        sku = f"{part}:{code}" if code else None
        return sku if sku in self.parts else None

    def skus_of(self, model: Model) -> list[str]:
        if not self.linked(model):
            return []
        part = model.shop_part or ""
        return [k for k in self.parts if k == part or k.startswith(part + ":")]


def linked_models(s: Session) -> list[Model]:
    return [
        m
        for m in s.scalars(
            select(Model).where(
                Model.kind != production.SUPPLY, Model.shop_part.is_not(None), Model.shop_part != NOT_ON_SHOP
            ).order_by(Model.id)
        )
    ]


def local_stock(s: Session, cat: Catalog) -> dict[str, int]:
    """Pieces in Printy per site piece."""
    out: dict[str, int] = {}
    for m in linked_models(s):
        for sku in cat.skus_of(m):
            out.setdefault(sku, 0)
        for item in production.stock_of(s, m.id):
            sku = cat.sku(m, item.variant)
            if sku:
                out[sku] = out.get(sku, 0) + item.quantity
    return out


def unmatched_colors(s: Session, cat: Catalog) -> list[str]:
    """Colours of bases in Printy that match no colour of the site."""
    names: set[str] = set()
    for m in linked_models(s):
        if (m.shop_part or "").startswith("shade:"):
            continue
        for item in production.stock_of(s, m.id):
            if item.variant != production.NO_COLOR and cat.code(item.variant) is None:
                names.add(item.variant)
    return sorted(names)


def target(s: Session, cat: Catalog, sku: str) -> tuple[Model, str, str | None] | None:
    """Where a move of the site lands in Printy: the model linked to the piece, and its
    colour holding the most pieces (or the site's colour name)."""
    part = cat.parts.get(sku)
    if part is None:
        return None
    linked_part = sku if part.get("kind") == "shade" else sku.rsplit(":", 1)[0]
    model = next((m for m in linked_models(s) if m.shop_part == linked_part), None)
    if model is None:
        return None
    items = [i for i in production.stock_of(s, model.id) if cat.sku(model, i.variant) == sku]
    if items:
        best = max(items, key=lambda i: i.quantity)
        return model, best.variant, best.color
    if part.get("kind") == "shade":
        return model, production.NO_COLOR, None
    return model, color_name(part), None


def capacities(s: Session, cat: Catalog, fc: dict[str, Any]) -> list[dict]:
    """Per site piece: what the spools can still make, and whether the supplies that
    leave with it (cord, bulb) are there."""
    caps: dict[str, int] = {}
    supplies_ok: dict[str, bool] = {}
    supplies = list(s.scalars(select(Model).where(Model.kind == production.SUPPLY, Model.consume_tag.is_not(None))))
    left = {sup.id: sum(i.quantity for i in production.stock_of(s, sup.id)) for sup in supplies}
    by_model = fc.get("by_model") or {}
    by_tag = fc.get("by_tag") or {}
    for m in linked_models(s):
        rows = list(by_model.get(m.id, []))
        for tag in m.tags or []:
            rows += by_tag.get(tag, [])
        for row in rows:
            sku = cat.sku(m, row["variant"])
            if sku:
                caps[sku] = caps.get(sku, 0) + int(row.get("coming") or 0)
        missing = any(sup.consume_tag in (m.tags or []) and left[sup.id] < max(1, sup.consume_qty or 1) for sup in supplies)
        for sku in cat.skus_of(m):
            caps.setdefault(sku, 0)
            supplies_ok[sku] = supplies_ok.get(sku, True) and not missing
    return [{"sku": k, "capacity": v, "supplies_ok": supplies_ok.get(k, True)} for k, v in sorted(caps.items())]


class ShopSync:
    def __init__(self) -> None:
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._ran_at = 0.0  # time.monotonic() of the last exchange started

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="shop-sync")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task

    def poke(self) -> None:
        """Something changed in the stock: sync now rather than at the next round."""
        self._wake.set()

    def freshen(self) -> bool:
        """Printy is being looked at: sync now if the last exchange is older than FRESH_S.
        True when an exchange was asked for."""
        if self._task is None or time.monotonic() - self._ran_at < FRESH_S:
            return False
        self._ran_at = time.monotonic()  # one request, however many pages ask
        self._wake.set()
        return True

    async def _loop(self) -> None:
        while True:
            try:
                await self.run()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("shop sync failed")
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=INTERVAL_S)
            self._wake.clear()

    async def run(self, align: list[str] | None = None) -> None:
        """One exchange with the site. `align`: site pieces whose stock is set to Printy's."""
        self._ran_at = time.monotonic()
        async with self._lock:
            with SessionLocal() as s:
                opts = settings_store.get_all(s)
                url = str(opts.get("shop_url") or "").strip()
                key = str(opts.get("shop_key") or "").strip()
                if not url or not key:
                    return
                state: dict[str, Any] = dict(opts.get("shop_sync") or {})
                cat = Catalog(state.get("parts"), opts.get("shop_colors"))
                instance = state.setdefault("instance", secrets.token_hex(4))
                top = s.scalar(select(func.max(StockMove.id))) or 0
                pushed = state.get("pushed_move_id")
                if pushed is None:
                    pushed = top  # first exchange: the past stays in Printy

                rows = s.execute(
                    select(StockMove, Model)
                    .join(Model, Model.id == StockMove.model_id)
                    .where(
                        StockMove.id > pushed,
                        StockMove.id <= top,
                        or_(StockMove.source.is_(None), StockMove.source != SHOP),
                        Model.kind != production.SUPPLY,
                        Model.shop_part.is_not(None),
                        Model.shop_part != NOT_ON_SHOP,
                    )
                    .order_by(StockMove.id)
                    .limit(MAX_MOVES)
                ).all()
                if len(rows) == MAX_MOVES:
                    top = rows[-1][0].id
                moves: list[dict] = []
                origin: dict[str, tuple[int, str]] = {}
                for mv, m in rows:
                    sku = cat.sku(m, mv.variant)
                    if sku and mv.delta:
                        mid = f"{instance}-{mv.id}"
                        moves.append({"id": mid, "sku": sku, "delta": mv.delta})
                        origin[mid] = (m.id, mv.variant)
                if align:
                    stock = local_stock(s, cat)
                    stamp = secrets.token_hex(4)
                    moves += [
                        {"id": f"{instance}-set-{stamp}-{i}", "sku": sku, "set": stock.get(sku, 0)}
                        for i, sku in enumerate(align)
                        if sku in cat.parts
                    ]

                payload: dict[str, Any] = {
                    "cursor": state.get("cursor"),
                    "backorders": bool(opts.get("shop_backorders")),
                    "moves": moves,
                }
                fc: dict[str, Any] | None = {"by_model": {}, "by_tag": {}}
                if spoolman.enabled:
                    try:
                        fc = forecast.compute(s, await spoolman.spools())
                    except SpoolmanError:
                        fc = None  # the site keeps what it last knew
                if fc is not None and cat.parts:
                    payload["parts"] = capacities(s, cat, fc)

            try:
                data = await self._post(url, key, payload)
            except ShopError as exc:
                self._save(lambda st: st.update(error=str(exc), error_at=utcnow().isoformat()))
                log.warning("shop sync: %s", exc)
                return

            with SessionLocal() as s:
                fresh = self._apply(s, state, data, origin, top)
                targets = settings_store.get(s, "notify_targets") or []
                labels = {p["sku"]: p.get("label") or p["sku"] for p in data.get("parts") or []}
        if fresh and targets:
            await self._notify(targets, fresh, labels)

    @staticmethod
    async def _post(url: str, key: str, payload: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.post(url, json=payload, headers={"x-printy-key": key})
        except httpx.HTTPError as exc:
            raise ShopError(f"Site injoignable ({exc.__class__.__name__}).") from exc
        if r.status_code == 401:
            raise ShopError("Clé refusée par le site.")
        if r.status_code == 503:
            raise ShopError("Synchronisation pas encore activée sur le site (clé absente).")
        if r.status_code >= 400:
            raise ShopError(f"Le site a répondu {r.status_code}.")
        try:
            data = r.json()
        except ValueError as exc:
            raise ShopError("Réponse du site illisible.") from exc
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ShopError("Réponse du site inattendue.")
        return data

    @staticmethod
    def _save(change) -> None:  # noqa: ANN001
        with SessionLocal() as s:
            state = dict(settings_store.get(s, "shop_sync") or {})
            change(state)
            settings_store.set_many(s, {"shop_sync": state})

    @staticmethod
    def _apply(s: Session, state: dict, data: dict, origin: dict[str, tuple[int, str]], top: int) -> list[dict]:
        """Records what the site said; returns the pieces to make that are new."""
        overrides = settings_store.get(s, "shop_colors") or {}
        cat = Catalog(data.get("parts"), overrides)

        # Pieces just made that went to an order waiting for them
        for res in data.get("applied") or []:
            src = origin.get(str(res.get("id")))
            if src is None:
                continue
            model = s.get(Model, src[0])
            for a in res.get("allocated") or []:
                qty = int(a.get("quantity") or 0)
                if model is None or qty <= 0:
                    continue
                production.move(s, model.id, src[1], -qty, "sale", note=f"Commande {a.get('order')} (site)", source=SHOP)
                production.consume_supplies(s, model, qty, source=SHOP)

        # Sales, refunds and corrections on the site
        for mv in data.get("moves") or []:
            delta = int(mv.get("delta") or 0)
            where = target(s, cat, str(mv.get("sku") or ""))
            if not delta or where is None:
                continue
            model, variant, color = where
            kind, order = mv.get("kind"), mv.get("order")
            if kind == "sale":
                reason, note, sold = "sale", f"Commande {order} (site)", -delta
            elif kind == "restock":
                reason, note, sold = "sale", f"Commande {order} annulée (site)", -delta
            else:
                reason, note, sold = "adjust", "Corrigé sur le site", 0
            production.move(s, model.id, variant, delta, reason, color=color, note=note, source=SHOP)
            if sold:
                production.consume_supplies(s, model, sold, source=SHOP)

        known = {(b.get("order"), b.get("sku")) for b in state.get("backorders") or []}
        backorders = [b for b in data.get("backorders") or [] if isinstance(b, dict)]
        fresh = [b for b in backorders if (b.get("order"), b.get("sku")) not in known]
        state.update(
            cursor=data.get("cursor"),
            pushed_move_id=top,
            parts=data.get("parts") or [],
            backorders=backorders,
            backorders_on=data.get("backorders_on") is True,
            last_ok=utcnow().isoformat(),
            error=None,
            error_at=None,
        )
        settings_store.set_many(s, {"shop_sync": state})  # commits the moves too
        return fresh

    @staticmethod
    async def _notify(targets: list[str], fresh: list[dict], labels: dict[str, str]) -> None:
        by_order: dict[str, list[str]] = {}
        for b in fresh:
            by_order.setdefault(str(b.get("order")), []).append(
                f"{b.get('missing')} × {labels.get(str(b.get('sku')), b.get('sku'))}"
            )
        lines = [f"Commande {order} : {', '.join(items)}." for order, items in by_order.items()]
        await ha.notify(
            targets,
            "Printy : à fabriquer pour le site",
            " ".join(lines) + " Pas en stock : planifie l'impression depuis le planning.",
            tag="printy-shop",
        )


shop_sync = ShopSync()

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import settings as settings_store
from ..db import get_session
from ..shopsync import Catalog, color_name, local_stock, shop_sync, target, unmatched_colors

router = APIRouter(tags=["shop"])
DB = Annotated[Session, Depends(get_session)]


def status(s: Session) -> dict:
    opts = settings_store.get_all(s)
    state = opts.get("shop_sync") or {}
    cat = Catalog(state.get("parts"), opts.get("shop_colors"))
    stock = local_stock(s, cat)
    to_make = []
    for b in state.get("backorders") or []:
        sku = str(b.get("sku") or "")
        part = cat.parts.get(sku, {})
        where = target(s, cat, sku)
        to_make.append({
            "order": b.get("order"),
            "sku": sku,
            "label": part.get("label") or sku,
            "piece": sku if part.get("kind") == "shade" else sku.rsplit(":", 1)[0],
            "color_code": part.get("color"),
            "missing": b.get("missing"),
            "paid_at": b.get("paid_at"),
            "model_id": where[0].id if where else None,
            "model_name": where[0].name if where else None,
        })
    differences = [
        {"sku": sku, "label": part.get("label") or sku, "site": part.get("stock"), "printy": stock[sku]}
        for sku, part in sorted(cat.parts.items())
        if sku in stock and part.get("active") and part.get("stock") != stock[sku]
    ]
    colors = {p["color"]: color_name(p) for p in cat.parts.values() if p.get("color")}
    # Pieces of the site to link a model to: a shade, or a base model (all colours)
    pieces: dict[str, dict] = {}
    for sku, p in sorted(cat.parts.items()):
        key = sku if p.get("kind") == "shade" else sku.rsplit(":", 1)[0]
        label = str(p.get("label") or key).split("·")[0].strip()
        piece = pieces.setdefault(key, {"key": key, "label": label, "on_sale": False})
        piece["on_sale"] = piece["on_sale"] or bool(p.get("active"))
    return {
        "configured": bool(opts.get("shop_url") and opts.get("shop_key")),
        "backorders": bool(opts.get("shop_backorders")),
        "backorders_on": state.get("backorders_on"),
        "last_ok": state.get("last_ok"),
        "error": state.get("error"),
        "error_at": state.get("error_at"),
        "to_make": to_make,
        "differences": differences,
        "unmatched_colors": unmatched_colors(s, cat),
        "colors": sorted(
            ({"code": code, "name": name} for code, name in colors.items()), key=lambda c: c["name"]
        ),
        "colors_chosen": opts.get("shop_colors") or {},
        "pieces": list(pieces.values()),
    }


@router.get("/shop")
def get_status(s: DB):
    # looked at: fresh news from the site in a moment (the page asks again)
    refreshing = shop_sync.freshen() if settings_store.get_all(s).get("shop_url") else False
    return {**status(s), "refreshing": refreshing}


@router.post("/shop/sync")
async def sync_now(s: DB):
    await shop_sync.run()
    s.expire_all()
    return {**status(s), "refreshing": False}


class AlignIn(BaseModel):
    skus: list[str] = Field(default_factory=list, max_length=200)


@router.post("/shop/align")
async def align(body: AlignIn, s: DB):
    """The site's stock of these pieces becomes Printy's."""
    await shop_sync.run(align=body.skus)
    s.expire_all()
    return get_status(s)

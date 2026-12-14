from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import forecast, production
from .. import settings as settings_store
from ..db import get_session
from ..models import Job, JobStatus, Model, StockItem, StockMove
from ..spoolfinish import rule_tags
from ..spoolman import Spool, SpoolmanError, spoolman
from ..job_ops import add_event
from ..shopsync import shop_sync
from . import serialize

router = APIRouter(tags=["stock"])
DB = Annotated[Session, Depends(get_session)]


def product(s: Session, m: Model, stocked: bool | None = None) -> dict:
    items = production.stock_of(s, m.id)
    total = sum(i.quantity for i in items)
    if stocked is None:
        stocked = bool(items) or s.scalar(select(StockMove.id).where(StockMove.model_id == m.id).limit(1)) is not None
    supply = m.kind == production.SUPPLY
    return {
        **serialize.model(m),
        "stock": [{"variant": i.variant, "color": i.color, "quantity": i.quantity} for i in items],
        "stock_total": total,
        "stocked": stocked or supply,  # in stock now or at some point; a supply always counts
        "stock_low": m.stock_alert is not None and total < m.stock_alert,
        "energy": production.model_energy(s, m) if not supply else {"kwh_per_piece": None, "measured_on": 0, "history": []},
    }


@router.get("/stock")
def list_stock(s: DB):
    """Articles: every model with something printable or something in stock, and the
    supplies (bought items)."""
    in_stock = set(s.scalars(select(StockItem.model_id)))
    stocked = in_stock | set(s.scalars(select(StockMove.model_id).distinct()))
    models = s.scalars(select(Model).options(selectinload(Model.sliced), selectinload(Model.sources))).all()
    out = [
        product(s, m, m.id in stocked)
        for m in models
        if m.active_sliced or m.id in in_stock or m.kind == production.SUPPLY
    ]
    out.sort(key=lambda p: (not p["stock_low"], p["stock_total"] == 0, p["name"].lower()))
    return out


class MoveIn(BaseModel):
    model_id: int
    variant: str = Field(min_length=1, max_length=120)
    color: str | None = Field(default=None, max_length=9)
    delta: int = Field(ge=-1000, le=1000)
    reason: Literal["sale", "adjust", "defect", "print"] = "adjust"
    note: str = ""


@router.post("/stock/move")
def stock_move(body: MoveIn, s: DB):
    m = s.get(Model, body.model_id)
    if m is None:
        raise HTTPException(404, "Produit introuvable.")
    if body.delta == 0:
        raise HTTPException(422, "Quantité nulle.")
    production.move(s, m.id, body.variant.strip(), body.delta, body.reason, color=body.color, note=body.note)
    if body.reason == "sale":
        production.consume_supplies(s, m, -body.delta)
    s.commit()
    shop_sync.poke()
    return product(s, m)


class SupplyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(0, ge=0, le=100000)
    stock_alert: int | None = Field(None, ge=0, le=100000)
    tags: list[str] = []
    consume_tag: str | None = Field(None, max_length=80)
    consume_qty: int = Field(1, ge=1, le=100)
    icon: str | None = Field(None, pattern=r"^[a-z-]{0,30}$")


@router.post("/stock/supplies")
def create_supply(body: SupplyIn, s: DB):
    """A bought item (cord, bulb): stock only, never printed."""
    m = Model(
        name=body.name.strip(),
        kind=production.SUPPLY,
        tags=serialize.clean_tags(body.tags),
        stock_alert=body.stock_alert,
        consume_tag=serialize.clean_tag(body.consume_tag),
        consume_qty=body.consume_qty,
        icon=body.icon or None,
    )
    s.add(m)
    s.flush()
    if body.quantity:
        production.move(s, m.id, production.NO_COLOR, body.quantity, "adjust", note="Stock de départ")
    s.commit()
    return product(s, m)


class ItemRef(BaseModel):
    model_id: int
    variant: str = Field(min_length=1, max_length=120)


@router.post("/stock/remove-variant")
def remove_variant(body: ItemRef, s: DB):
    """Drop an empty colour line from a product; its moves stay in the history."""
    m = s.get(Model, body.model_id)
    if m is None:
        raise HTTPException(404, "Produit introuvable.")
    item = s.scalar(
        select(StockItem).where(StockItem.model_id == m.id, StockItem.variant == body.variant)
    )
    if item is None:
        raise HTTPException(404, "Couleur introuvable.")
    if item.quantity > 0:
        raise HTTPException(409, "Il reste des pièces de cette couleur : retire-les d’abord.")
    s.delete(item)
    s.commit()
    return product(s, m)


@router.get("/stock/forecast")
async def stock_forecast(s: DB):
    """What the spools will still print, per spool and per product and colour."""
    settings_store.get_all(s)  # applies the configured URL
    if not spoolman.enabled:
        return {"enabled": False, "error": None, "spools": [], "by_model": {}, "by_tag": {}}
    try:
        spools = await spoolman.spools()
    except SpoolmanError as exc:
        return {"enabled": True, "error": str(exc), "spools": [], "by_model": {}, "by_tag": {}}
    data = forecast.compute(s, spools)
    info = {sp.id: sp.to_dict() for sp in spools}
    data["spools"] = [{**info[f["spool_id"]], **f} for f in data["spools"]]
    return {"enabled": True, "error": None, **data}


@router.get("/stock/plan-options")
def plan_options(s: DB, material: str | None = None, color: str | None = None):
    """Tags and model versions a spool of this material can be meant for; the tags
    remembered for this kind of spool come first."""
    rules = settings_store.get(s, "tag_rules") or []
    suggested = rule_tags(rules, Spool(0, "", None, material, color, None, None)) if (material or color) else []
    models = s.scalars(select(Model).options(selectinload(Model.sliced))).all()
    out = []
    tags: set[str] = set()
    for m in models:
        tags.update(m.tags or [])
        versions = [
            v for v in m.active_sliced
            if v.filament_g and (not material or not v.material or v.material.lower() == material.lower())
        ]
        if not versions:
            continue
        out.append({
            "model_id": m.id,
            "model_name": m.name,
            "tags": m.tags or [],
            "versions": [
                {
                    "sliced_id": v.id,
                    "label": forecast.version_label(v),
                    "filament_g": v.filament_g,
                    "pieces": max(1, v.pieces or 1),
                    "material": v.material,
                }
                for v in versions
            ],
        })
    out.sort(key=lambda x: x["model_name"].lower())
    rest = sorted(t for t in tags if t not in suggested)
    return {"suggested_tags": suggested, "tags": [*suggested, *rest], "models": out}


@router.get("/stock/moves")
def stock_moves(s: DB, model_id: int | None = None, limit: int = 40):
    stmt = select(StockMove, Model.name).join(Model, Model.id == StockMove.model_id)
    if model_id is not None:
        stmt = stmt.where(StockMove.model_id == model_id)
    rows = s.execute(stmt.order_by(StockMove.at.desc()).limit(min(limit, 200))).all()
    return [
        {
            "id": mv.id,
            "model_id": mv.model_id,
            "model_name": name,
            "variant": mv.variant,
            "delta": mv.delta,
            "reason": mv.reason,
            "job_id": mv.job_id,
            "note": mv.note,
            "at": mv.at.isoformat(),
        }
        for mv, name in rows
    ]


@router.post("/jobs/{job_id}/defect")
def mark_defect(job_id: int, s: DB):
    """A print that looked finished but is not sellable: its pieces leave the stock."""
    job = s.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Impression introuvable.")
    if job.status != JobStatus.FINISHED:
        raise HTTPException(409, "Seule une impression terminée peut être marquée comme ratée.")
    if job.stock_added:
        last = s.scalar(
            select(StockMove).where(StockMove.job_id == job.id, StockMove.reason == "print").limit(1)
        )
        variant = last.variant if last else production.NO_COLOR
        production.move(s, job.sliced_file.model_id, variant, -job.stock_added, "defect", job_id=job.id)
        job.stock_added = 0
    job.status = JobStatus.FAILED
    add_event(job, "defect", "Marquée comme ratée : pièces retirées du stock.")
    s.commit()
    return serialize.job(job, events=True)

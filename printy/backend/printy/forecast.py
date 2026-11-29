"""Theoretical stock: the pieces in stock plus what the spools will still print.

Each spool can be meant for a tag and one model version (a SpoolPlan). What a spool
will still give:
- the prints already planned on it (open jobs), each in its own model;
- then, with what is left once those are taken off:
  - with a model chosen: as many prints of it as fit;
  - with only a tag: as many pieces as fit at the average weight of a piece among
    the tag's models (each by its lightest version per piece), rounded down: a low
    estimate, whatever the tag's models end up being printed.
  Slicer estimate plus the margin, the reserve on the core excluded.
Pieces come out in the spool's colour, under its name, like a finished print.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .models import OPEN_STATUSES, Job, Model, SlicedFile, SpoolPlan
from .spoolman import Spool, limits


def version_label(v: SlicedFile) -> str:
    return v.label or ", ".join(
        x for x in (v.printer_model, f"{v.layer_height} mm" if v.layer_height else None) if x
    )


def piece_g(v: SlicedFile) -> float:
    return (v.filament_g or 0) / max(1, v.pieces or 1)


def fits(v: SlicedFile, material: str | None) -> bool:
    return bool(v.filament_g) and (not material or not v.material or v.material.lower() == material.lower())


def tag_piece_g(models: list[Model], tag: str, material: str | None) -> float | None:
    """Average grams per piece among the tag's models that fit the material."""
    per_model = [
        min(piece_g(v) for v in vs)
        for m in models
        if tag in (m.tags or []) and (vs := [v for v in m.active_sliced if fits(v, material)])
    ]
    return sum(per_model) / len(per_model) if per_model else None


def plans(s: Session) -> dict[int, SpoolPlan]:
    rows = s.scalars(select(SpoolPlan).options(selectinload(SpoolPlan.sliced).selectinload(SlicedFile.model)))
    return {p.spool_id: p for p in rows}


def plan_dict(plan: SpoolPlan | None) -> dict[str, Any] | None:
    if plan is None:
        return None
    v = plan.sliced
    return {
        "tag": plan.tag,
        "sliced_id": v.id if v else None,
        "model_id": v.model_id if v else None,
        "model_name": v.model.name if v else None,
        "version": version_label(v) if v else "",
        "filament_g": v.filament_g if v else None,
        "pieces_per_print": max(1, v.pieces or 1) if v else None,
    }


def compute(s: Session, spools: list[Spool]) -> dict[str, Any]:
    """Per spool what it will still print, and per model and colour the pieces to come."""
    by_plan = plans(s)
    jobs: dict[int, list[Job]] = {}
    for j in s.scalars(
        select(Job).where(Job.spool_id.is_not(None), Job.status.in_([st.value for st in OPEN_STATUSES]))
    ):
        jobs.setdefault(j.spool_id, []).append(j)

    models = list(s.scalars(select(Model).options(selectinload(Model.sliced))))
    coming: dict[int, dict[str, dict[str, Any]]] = {}  # model -> variant -> {color, coming}
    by_tag: dict[str, dict[str, dict[str, Any]]] = {}  # tag -> variant -> {color, coming}

    def put(table: dict, key: Any, spool: Spool, pieces: int) -> None:
        if pieces <= 0:
            return
        row = table.setdefault(key, {}).setdefault(spool.name, {"color": spool.color, "coming": 0})
        row["coming"] += pieces

    def add(model_id: int, spool: Spool, pieces: int) -> None:
        put(coming, model_id, spool, pieces)

    out_spools = []
    for sp in spools:
        planned_g = 0.0
        planned_pieces = 0
        for j in jobs.get(sp.id, []):
            f = j.sliced_file
            planned_g += f.filament_g or 0
            n = max(1, f.pieces or 1)
            planned_pieces += n
            add(f.model_id, sp, n)
        plan = by_plan.get(sp.id)
        prints = pieces = 0
        per_piece = None
        v = plan.sliced if plan else None
        available = limits.usable(sp.remaining_g) - planned_g if sp.remaining_g is not None else 0
        if v is not None and v.filament_g:
            prints = max(0, int(available // limits.need(v.filament_g)))
            pieces = prints * max(1, v.pieces or 1)
            add(v.model_id, sp, pieces)
        elif plan is not None and plan.tag:
            per_piece = tag_piece_g(models, plan.tag, sp.material)
            if per_piece:
                pieces = max(0, int(available // limits.need(per_piece)))
                put(by_tag, plan.tag, sp, pieces)
        out_spools.append({
            "spool_id": sp.id,
            "plan": plan_dict(plan),
            "prints": prints,  # still to plan, with the spool's model
            "pieces": pieces,  # with its model, or its tag's average piece
            "piece_g": round(per_piece, 1) if per_piece else None,  # the tag's average piece
            "planned_pieces": planned_pieces,  # already planned on the spool
        })
    return {
        "spools": out_spools,
        "by_model": {
            mid: [{"variant": k, **v} for k, v in sorted(rows.items())] for mid, rows in coming.items()
        },
        # spools meant for a tag without a model: pieces of the tag, not of a product
        "by_tag": {
            tag: [{"variant": k, **v} for k, v in sorted(rows.items())] for tag, rows in by_tag.items()
        },
    }

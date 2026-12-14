from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, utcnow


class Model(Base):
    """Something to print, e.g. "Vague — abat-jour"."""

    __tablename__ = "models"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    # production (V3)
    stock_alert: Mapped[int | None] = mapped_column(Integer, nullable=True)  # warn under this total
    # "print": made on a printer, listed in the library; "supply": bought (cord, bulb),
    # stock only. A supply may leave with each sale of a piece carrying consume_tag.
    kind: Mapped[str] = mapped_column(String(20), default="print", server_default=text("'print'"))
    photo: Mapped[str | None] = mapped_column(String(500), nullable=True)  # relative to library dir
    consume_tag: Mapped[str | None] = mapped_column(String(80), nullable=True)
    consume_qty: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # a supply's icon when it has no photo ("plug", "lightbulb"...); null: guessed from its name
    icon: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # the piece sold on the shop (lamarmotte-web), as its SKU starts: "shade:mira",
    # "base:socle-2"; "none" when it is not sold there. Drives the preview and the sync.
    shop_part: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    sliced: Mapped[list[SlicedFile]] = relationship(
        back_populates="model", cascade="all, delete-orphan", order_by="SlicedFile.created_at"
    )
    sources: Mapped[list[SourceFile]] = relationship(
        back_populates="model", cascade="all, delete-orphan", order_by="SourceFile.created_at"
    )

    @property
    def active_sliced(self) -> list[SlicedFile]:
        """Versions offered for printing (replaced ones are kept for their history)."""
        return [f for f in self.sliced if f.archived_at is None]


class SlicedFile(Base):
    """A ready-to-print file for one printer / profile."""

    __tablename__ = "sliced_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(500))  # relative to library dir
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    thumbnail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    printer_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filament_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    filament_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    material: Mapped[str | None] = mapped_column(String(40), nullable=True)
    color: Mapped[str | None] = mapped_column(String(9), nullable=True)
    layer_height: Mapped[float | None] = mapped_column(Float, nullable=True)
    nozzle: Mapped[float | None] = mapped_column(Float, nullable=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    pieces: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # pieces per print
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # replaced by a newer version: hidden from planning, kept with its print history
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # a newer file for the same printer and material arrived: may replace this version
    # (id of the older version, until the user decides)
    replaces_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    model: Mapped[Model] = relationship(back_populates="sliced")


class PendingFile(Base):
    """An imported file whose name matches no model: waits for the user to file it."""

    __tablename__ = "pending_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(500))  # relative to library dir
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # sliced | source
    suggested_name: Mapped[str] = mapped_column(String(200))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # duration, filament, material...
    thumbnail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SourceFile(Base):
    """Optional unsliced source (STL, 3MF project)."""

    __tablename__ = "source_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(500))
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    model: Mapped[Model] = relationship(back_populates="sources")


class Printer(Base):
    __tablename__ = "printers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    driver: Mapped[str] = mapped_column(String(40))
    host: Mapped[str] = mapped_column(String(255), default="")
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    switch_entity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    power_entity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    camera_source: Mapped[str] = mapped_column(String(20), default="printer")  # printer | ha | none
    camera_entity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    power_on_lead_min: Mapped[int] = mapped_column(Integer, default=10)
    cooldown_temp: Mapped[float] = mapped_column(Float, default=45.0)
    bed_cleared_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    loaded_spool_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Spoolman id
    last_finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # A print launched by Printy has ended: cut the plug once the printer has cooled.
    # Stored so that a restart of Printy does not forget it.
    power_off_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # last "piece still on the bed" reminder, one per finished print
    bed_reminded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    @property
    def bed_clear(self) -> bool:
        """The bed was declared empty after the last print ended."""
        if self.bed_cleared_at is None:
            return False
        return self.last_finished_at is None or self.bed_cleared_at >= self.last_finished_at


class JobStatus(StrEnum):
    SCHEDULED = "scheduled"
    POWERING_ON = "powering_on"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    READY = "ready"
    STARTING = "starting"
    PRINTING = "printing"
    PAUSED = "paused"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_ATTENTION = "needs_attention"


ACTIVE_STATUSES = {
    JobStatus.POWERING_ON,
    JobStatus.AWAITING_CONFIRMATION,
    JobStatus.READY,
    JobStatus.STARTING,
    JobStatus.PRINTING,
    JobStatus.PAUSED,
}
OPEN_STATUSES = ACTIVE_STATUSES | {JobStatus.SCHEDULED, JobStatus.NEEDS_ATTENTION}
CLOSED_STATUSES = {JobStatus.FINISHED, JobStatus.FAILED, JobStatus.CANCELLED}
# nothing sent to the printer yet (or the launch failed): such a print is simply deleted
NOT_STARTED_STATUSES = {
    JobStatus.SCHEDULED,
    JobStatus.POWERING_ON,
    JobStatus.AWAITING_CONFIRMATION,
    JobStatus.READY,
    JobStatus.NEEDS_ATTENTION,
}


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    sliced_file_id: Mapped[int] = mapped_column(ForeignKey("sliced_files.id", ondelete="RESTRICT"))
    printer_id: Mapped[int] = mapped_column(ForeignKey("printers.id", ondelete="RESTRICT"))
    start_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    duration_s: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default=JobStatus.SCHEDULED, index=True)
    confirm_required: Mapped[bool] = mapped_column(Boolean, default=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    confirm_resent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # reminder sent
    notified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    powered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    spool_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Spoolman id
    filament_used_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    progress_end: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0..1 reached when it ended
    spool_reported: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # production (V3)
    energy_wh: Mapped[float | None] = mapped_column(Float, nullable=True)
    stock_added: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # pieces put in stock
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    sliced_file: Mapped[SlicedFile] = relationship()
    printer: Mapped[Printer] = relationship()
    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobEvent.at"
    )

    @property
    def end_at(self) -> datetime:
        if self.started_at is not None and self.finished_at is not None:
            return self.finished_at  # ended: its real length, pauses included
        base = self.started_at or self.start_at
        return base + timedelta(seconds=self.duration_s)


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default="")

    job: Mapped[Job] = relationship(back_populates="events")


class StockItem(Base):
    """Pieces in stock for one product and one colour."""

    __tablename__ = "stock_items"
    __table_args__ = (UniqueConstraint("model_id", "variant"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    variant: Mapped[str] = mapped_column(String(120))  # "Blanc mat", or "Sans couleur"
    color: Mapped[str | None] = mapped_column(String(9), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)


class StockMove(Base):
    __tablename__ = "stock_moves"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    variant: Mapped[str] = mapped_column(String(120))
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))  # print | sale | adjust | defect
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    # "shop": came from the shop site (a sale there, a piece made for an order), never sent back
    source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class SpoolPlan(Base):
    """What a Spoolman spool is meant for: a tag, and the model version it will print."""

    __tablename__ = "spool_plans"

    spool_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)  # Spoolman id
    tag: Mapped[str | None] = mapped_column(String(80), nullable=True)
    sliced_id: Mapped[int | None] = mapped_column(
        ForeignKey("sliced_files.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    sliced: Mapped[SlicedFile | None] = relationship()

"""Theoretical stock: what the spools meant for a model will still print."""

import io
from datetime import timedelta

from fastapi.testclient import TestClient

from printy.db import SessionLocal, init_db, utcnow
from printy.main import app
from printy.models import Job, Model, SlicedFile, SpoolPlan
from printy.spoolman import Spool, spoolman

from .conftest import upload_new
from .test_gcode import ORCA


def test_spool_plan_feeds_the_forecast(monkeypatch):
    init_db()
    client = TestClient(app)
    green = Spool(91, "Vert sapin", "Sunlu", "PLA", "#1E5631", 450.0, None)
    loose = Spool(92, "Noir", "Sunlu", "PLA", "#000000", 1000.0, None)

    async def fake_spools(*_a, **_k):
        return [green, loose]

    monkeypatch.setattr(spoolman, "spools", fake_spools)
    monkeypatch.setattr(spoolman, "spools_or_empty", fake_spools)
    monkeypatch.setattr(type(spoolman), "enabled", property(lambda self: True))
    pid = client.post("/api/v1/printers", json={"name": "prev", "driver": "demo", "camera_source": "none"}).json()["id"]
    r = upload_new(client, files=[("files", ("sapin_prev.gcode", io.BytesIO(ORCA.encode() + b"; forecast\n")))])
    model_id = r.json()["imported"][0]["model_id"]
    with SessionLocal() as s:
        s.get(Model, model_id).tags = ["noel-test"]
        f = s.query(SlicedFile).filter(SlicedFile.model_id == model_id).one()
        f.filament_g, f.material, f.pieces = 100.0, "PLA", 2
        sliced_id = f.id
        s.commit()

    try:
        opts = client.get("/api/v1/stock/plan-options?material=PLA").json()
        mine = next(m for m in opts["models"] if m["model_id"] == model_id)
        assert mine["tags"] == ["noel-test"] and mine["versions"][0]["sliced_id"] == sliced_id
        petg = client.get("/api/v1/stock/plan-options?material=PETG").json()["models"]
        assert all(m["model_id"] != model_id for m in petg)  # a PLA file does not fit a PETG spool

        res = client.put("/api/v1/spools/91/plan", json={"tag": "noel-test", "sliced_id": sliced_id})
        assert res.status_code == 200, res.text
        assert res.json()["plan"]["model_id"] == model_id

        # 450 g, 105 g per print (+5 %): 4 prints of 2 pieces
        fc = client.get("/api/v1/stock/forecast").json()
        by_spool = {x["spool_id"]: x for x in fc["spools"]}
        assert by_spool[91]["prints"] == 4 and by_spool[91]["pieces"] == 8
        assert by_spool[92]["plan"] is None and by_spool[92]["pieces"] == 0
        assert fc["by_model"][str(model_id)] == [{"variant": "Vert sapin", "color": "#1E5631", "coming": 8}]

        # a print planned on the spool counts once: 2 pieces planned + 3 more prints
        job = client.post("/api/v1/jobs", json={
            "sliced_file_id": sliced_id, "printer_id": pid, "spool_id": 91,
            "start_at": (utcnow() + timedelta(days=2)).isoformat(),
        })
        assert job.status_code in (200, 201), job.text
        fc = client.get("/api/v1/stock/forecast").json()
        g = next(x for x in fc["spools"] if x["spool_id"] == 91)
        assert g["planned_pieces"] == 2 and g["prints"] == 3
        assert fc["by_model"][str(model_id)][0]["coming"] == 8

        # only the tag: the average piece of the tag's models (50 g here), rounded down
        client.put("/api/v1/spools/92/plan", json={"tag": "noel-test", "sliced_id": None})
        fc = client.get("/api/v1/stock/forecast").json()
        black = next(x for x in fc["spools"] if x["spool_id"] == 92)
        assert black["piece_g"] == 50.0 and black["pieces"] == 19  # 1000 g / 52.5 g
        assert fc["by_tag"]["noel-test"] == [{"variant": "Noir", "color": "#000000", "coming": 19}]
        assert all(r["variant"] != "Noir" for r in fc["by_model"][str(model_id)])

        spools = client.get("/api/v1/spools").json()["spools"]
        assert next(x for x in spools if x["id"] == 91)["plan"]["tag"] == "noel-test"

        # cleared
        assert client.put("/api/v1/spools/91/plan", json={"tag": None, "sliced_id": None}).json()["plan"] is None
    finally:
        with SessionLocal() as s:
            for j in s.query(Job).filter(Job.printer_id == pid):
                s.delete(j)
            for p in s.query(SpoolPlan):
                s.delete(p)
            s.commit()

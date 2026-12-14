"""Spool proposed when planning: a piece made in several colours ignores its file colour."""

import io

from fastapi.testclient import TestClient

from printy.db import SessionLocal, init_db
from printy.main import app
from printy.models import Printer
from printy.spoolman import Spool, spoolman

from .conftest import upload_new
from .test_gcode import ORCA  # beige PLA

BEIGE = Spool(11, "Beige", "Elegoo", "PLA", "#F5F5DC", 800.0, None)  # the file's colour
GREEN = Spool(12, "Vert sauge", "Elegoo", "PLA", "#777E71", 800.0, None)


def test_base_keeps_the_loaded_spool(monkeypatch):
    init_db()

    async def fake_spools(fresh=False):
        return [BEIGE, GREEN]

    monkeypatch.setattr(spoolman, "spools", fake_spools)
    client = TestClient(app)
    client.patch("/api/v1/settings", json={"spoolman_url": "http://spoolman.test:7912"})
    r = upload_new(client, files=[("files", ("socle_choix.gcode", io.BytesIO(ORCA.encode() + b"; choix\n")))])
    model_id = r.json()["imported"][0]["model_id"]
    sliced = client.get(f"/api/v1/models/{model_id}").json()["sliced"][0]
    pid = client.post("/api/v1/printers", json={"name": "Choix", "driver": "demo", "camera_source": "none"}).json()["id"]
    with SessionLocal() as s:
        s.get(Printer, pid).loaded_spool_id = GREEN.id
        s.commit()
    q = f"color={sliced['color'].replace('#', '%23')}&material=PLA&printer_id={pid}"

    # a piece in one colour: the file's colour wins
    res = client.get(f"/api/v1/spools?{q}&model_id={model_id}").json()
    assert res["suggested_id"] == BEIGE.id
    assert next(x for x in res["spools"] if x["id"] == BEIGE.id)["match"] is True

    # a base sold on the site: whatever colour, the spool on the printer stays
    client.patch(f"/api/v1/models/{model_id}", json={"shop_part": "base:socle-2"})
    res = client.get(f"/api/v1/spools?{q}&model_id={model_id}").json()
    assert res["suggested_id"] == GREEN.id
    assert not any(x["match"] for x in res["spools"])

    client.patch("/api/v1/settings", json={"spoolman_url": ""})

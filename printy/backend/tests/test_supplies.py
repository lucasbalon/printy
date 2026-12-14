"""Stock articles: bought supplies that leave with each sold piece, and photos."""

import io

from fastapi.testclient import TestClient
from PIL import Image

from printy.db import init_db
from printy.main import app

from .conftest import upload_new
from .test_gcode import ORCA


def _qty(client, model_id):
    return next(p for p in client.get("/api/v1/stock").json() if p["id"] == model_id)["stock_total"]


def test_supply_leaves_with_each_sold_piece():
    init_db()
    client = TestClient(app)
    r = upload_new(client, files=[("files", ("socle_fourniture.gcode", io.BytesIO(ORCA.encode() + b"; supply\n")))])
    base_id = r.json()["imported"][0]["model_id"]
    client.patch(f"/api/v1/models/{base_id}", json={"tags": ["Socles"]})

    cord = client.post("/api/v1/stock/supplies", json={
        "name": "Cordon avec interrupteur", "quantity": 10, "stock_alert": 5, "consume_tag": " Socles ",
    })
    assert cord.status_code == 200, cord.text
    cord = cord.json()
    assert cord["kind"] == "supply" and cord["consume_tag"] == "socles" and cord["stock_total"] == 10
    assert cord["stocked"] and not cord["stock_low"]

    # a supply is stock only: not in the library, its tags not offered there
    assert base_id in [m["id"] for m in client.get("/api/v1/models").json()]
    assert cord["id"] not in [m["id"] for m in client.get("/api/v1/models").json()]

    move = {"model_id": base_id, "variant": "Noir", "color": "#000000"}
    client.post("/api/v1/stock/move", json={**move, "delta": 3, "reason": "adjust"})
    assert _qty(client, cord["id"]) == 10  # adding pieces takes no cord

    client.post("/api/v1/stock/move", json={**move, "delta": -1, "reason": "sale"})
    assert _qty(client, base_id) == 2
    assert _qty(client, cord["id"]) == 9

    # the sale is cancelled: the cord comes back
    client.post("/api/v1/stock/move", json={**move, "delta": 1, "reason": "sale"})
    assert _qty(client, base_id) == 3
    assert _qty(client, cord["id"]) == 10

    # stop the consumption: a sale no longer takes a cord
    client.patch(f"/api/v1/models/{cord['id']}", json={"consume_tag": ""})
    client.post("/api/v1/stock/move", json={**move, "delta": -1, "reason": "sale"})
    assert _qty(client, cord["id"]) == 10


def test_photo_upright_and_light():
    init_db()
    client = TestClient(app)
    sup = client.post("/api/v1/stock/supplies", json={"name": "Ampoule LED E14"}).json()
    assert sup["photo"] is None and sup["stock_total"] == 0

    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), "#FC940D").save(buf, "PNG")
    r = client.post(f"/api/v1/models/{sup['id']}/photo", files={"file": ("ampoule.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    first = r.json()["photo"]
    assert first

    got = client.get(f"/api/v1/models/{sup['id']}/photo")
    assert got.status_code == 200
    img = Image.open(io.BytesIO(got.content))
    assert img.format == "JPEG" and max(img.size) == 1200

    # a new photo gets a new name (the browser cache follows)
    r = client.post(f"/api/v1/models/{sup['id']}/photo", files={"file": ("b.png", buf.getvalue(), "image/png")})
    assert r.json()["photo"] != first

    bad = client.post(f"/api/v1/models/{sup['id']}/photo", files={"file": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 422

    assert client.delete(f"/api/v1/models/{sup['id']}/photo").json()["photo"] is None
    assert client.get(f"/api/v1/models/{sup['id']}/photo").status_code == 404


def test_shop_part_association():
    init_db()
    client = TestClient(app)
    r = upload_new(client, files=[("files", ("socle_cannele_site.gcode", io.BytesIO(ORCA.encode() + b"; shop\n")))])
    mid = r.json()["imported"][0]["model_id"]
    assert client.get(f"/api/v1/models/{mid}").json()["shop_part"] is None
    assert client.patch(f"/api/v1/models/{mid}", json={"shop_part": "base:socle-2"}).json()["shop_part"] == "base:socle-2"
    assert client.patch(f"/api/v1/models/{mid}", json={"shop_part": "none"}).json()["shop_part"] == "none"
    assert client.patch(f"/api/v1/models/{mid}", json={"shop_part": "lampe entière"}).status_code == 422
    assert client.patch(f"/api/v1/models/{mid}", json={"shop_part": ""}).json()["shop_part"] is None

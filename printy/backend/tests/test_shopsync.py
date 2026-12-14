"""Stock sync with the shop site, against a fake site that answers like its "printy"
function (shop_printy_sync)."""

import io

import pytest
from fastapi.testclient import TestClient

from printy import shopsync
from printy.db import init_db
from printy.main import app
from printy.shopsync import Catalog, ShopError

from .conftest import upload_new
from .test_gcode import ORCA

BASE = "base:essai-sync"
CORAIL = f"{BASE}:corail"
VERT = f"{BASE}:vert"


class FakeSite:
    def __init__(self) -> None:
        self.parts = {
            CORAIL: {"kind": "base", "model": "essai-sync", "color": "corail", "label": "Socle Essai · Corail", "stock": 0, "active": True},
            VERT: {"kind": "base", "model": "essai-sync", "color": "vert", "label": "Socle Essai · Vert sauge", "stock": 0, "active": True},
        }
        self.journal: list[dict] = []
        self.backorders: list[dict] = []
        self.applied: dict[str, dict] = {}
        self.received: list[dict] = []
        self.fail: str | None = None

    def site_move(self, sku: str, delta: int, kind: str, order: str | None = None) -> None:
        self.parts[sku]["stock"] += delta
        self.journal.append({"id": len(self.journal) + 1, "sku": sku, "delta": delta, "kind": kind, "order": order})

    async def post(self, _url: str, key: str, payload: dict) -> dict:
        if self.fail:
            raise ShopError(self.fail)
        assert key == "cle-essai"
        self.received.append(payload)
        applied = []
        for m in payload["moves"]:
            if m["id"] in self.applied:
                applied.append(self.applied[m["id"]])
                continue
            part = self.parts[m["sku"]]
            if "set" in m:
                part["stock"] = m["set"]
                res = {"id": m["id"], "sku": m["sku"], "stock": m["set"]}
            else:
                left, alloc = m["delta"], []
                if left > 0:
                    for b in self.backorders:
                        take = min(left, b["quantity"] - b["fulfilled"]) if b["sku"] == m["sku"] else 0
                        if take:
                            b["fulfilled"] += take
                            alloc.append({"order": b["order"], "quantity": take})
                            left -= take
                    part["stock"] += left
                else:
                    part["stock"] = max(0, part["stock"] + left)
                res = {"id": m["id"], "sku": m["sku"], "allocated": alloc}
            self.applied[m["id"]] = res
            applied.append(res)
        cursor = payload["cursor"]
        moves = [] if cursor is None else [j for j in self.journal if j["id"] > cursor]
        return {
            "ok": True,
            "cursor": len(self.journal),
            "moves": moves,
            "applied": applied,
            "backorders": [
                {"order": b["order"], "sku": b["sku"], "missing": b["quantity"] - b["fulfilled"], "quantity": b["quantity"]}
                for b in self.backorders
                if b["fulfilled"] < b["quantity"]
            ],
            "parts": [{"sku": k, **v} for k, v in self.parts.items()],
            "backorders_on": payload["backorders"],
        }


@pytest.fixture
def site(monkeypatch):
    fake = FakeSite()
    monkeypatch.setattr(shopsync.ShopSync, "_post", staticmethod(fake.post))
    sent: list[tuple] = []

    async def notify(targets, title, message, **kw):
        sent.append((title, message))

    monkeypatch.setattr(shopsync.ha, "notify", notify)
    fake.notified = sent
    return fake


def _stock(client, model_id, variant=None):
    p = next(p for p in client.get("/api/v1/stock").json() if p["id"] == model_id)
    if variant is None:
        return p["stock_total"]
    return next((i["quantity"] for i in p["stock"] if i["variant"] == variant), 0)


def test_catalog_maps_printy_colours_to_the_site():
    cat = Catalog([{"sku": f"{BASE}:{k}", "kind": "base", "color": k, "label": f"Socle · {n}"} for k, n in
                   [("vert", "Vert sauge"), ("peche", "Pêche"), ("rouge", "Rouge")]])
    assert cat.code("Vert sauge") == "vert"
    assert cat.code("PÊCHE") == "peche"
    assert cat.code("Rouge brique mat") == "rouge"
    assert cat.code("Bleu nuit") is None
    assert cat.code("Rouge et vert") is None  # two candidates: ask
    assert Catalog(cat.parts.values(), {"Bleu nuit": "vert"}).code("Bleu nuit") == "vert"


def test_sync_with_the_site(site):
    init_db()
    client = TestClient(app)
    r = upload_new(client, files=[("files", ("socle_essai_sync.gcode", io.BytesIO(ORCA.encode() + b"; shop sync\n")))])
    base_id = r.json()["imported"][0]["model_id"]
    assert client.patch(f"/api/v1/models/{base_id}", json={"tags": ["essaisync"], "shop_part": BASE}).status_code == 200
    cord = client.post("/api/v1/stock/supplies", json={"name": "Cordon essai", "quantity": 3, "consume_tag": "essaisync"}).json()
    corail = {"model_id": base_id, "variant": "Corail", "color": "#FF6E66"}
    client.post("/api/v1/stock/move", json={**corail, "delta": 3, "reason": "print"})

    # not configured: nothing goes out
    assert client.post("/api/v1/shop/sync").json()["configured"] is False
    assert site.received == []

    settings = client.patch("/api/v1/settings", json={
        "shop_url": "https://site.example/functions/v1/printy", "shop_key": "cle-essai",
        "shop_backorders": True, "notify_targets": ["notify.essai"],
    }).json()
    assert settings["shop_key_set"] is True and "shop_key" not in settings and "shop_sync" not in settings

    # first exchange: Printy's past is not sent, the gap shows
    st = client.post("/api/v1/shop/sync").json()
    assert site.received[0]["cursor"] is None and site.received[0]["moves"] == []
    assert site.received[0]["backorders"] is True
    assert st["error"] is None and st["last_ok"] and st["backorders_on"] is True
    assert {"sku": CORAIL, "label": "Socle Essai · Corail", "site": 0, "printy": 3} in st["differences"]

    # the site takes Printy's stock
    st = client.post("/api/v1/shop/align", json={"skus": [CORAIL]}).json()
    assert site.parts[CORAIL]["stock"] == 3 and not any(d["sku"] == CORAIL for d in st["differences"])
    # what the spools can make, and the supplies (no Spoolman: nothing to come)
    sent_parts = {p["sku"]: p for p in site.received[-1]["parts"]}
    assert sent_parts[CORAIL] == {"sku": CORAIL, "capacity": 0, "supplies_ok": True}

    # a print in Printy goes to the site
    client.post("/api/v1/stock/move", json={**corail, "delta": 2, "reason": "print"})
    client.post("/api/v1/shop/sync")
    assert site.parts[CORAIL]["stock"] == 5
    client.post("/api/v1/shop/sync")  # nothing new: nothing sent twice
    assert site.received[-1]["moves"] == [] and site.parts[CORAIL]["stock"] == 5

    # a sale on the site: out of Printy's stock, with its cord
    site.site_move(CORAIL, -1, "sale", "LM-1001")
    client.post("/api/v1/shop/sync")
    assert _stock(client, base_id, "Corail") == 4
    assert _stock(client, cord["id"]) == 2
    assert site.received[-1]["moves"] == []  # not sent back

    # an order without stock: a vert base to make, notified once
    site.backorders.append({"order": "LM-1002", "sku": VERT, "quantity": 2, "fulfilled": 0})
    st = client.post("/api/v1/shop/sync").json()
    assert [(b["order"], b["missing"], b["model_id"], b["color_code"]) for b in st["to_make"]] == [("LM-1002", 2, base_id, "vert")]
    client.post("/api/v1/shop/sync")
    assert len(site.notified) == 1 and "LM-1002" in site.notified[0][1] and "Socle Essai · Vert sauge" in site.notified[0][1]

    # Printy makes 3 vert bases: 2 go to the order, 1 to the stock of the site
    client.post("/api/v1/stock/move", json={"model_id": base_id, "variant": "Vert sauge", "color": "#777E71", "delta": 3, "reason": "print"})
    st = client.post("/api/v1/shop/sync").json()
    assert st["to_make"] == []
    assert site.parts[VERT]["stock"] == 1
    assert _stock(client, base_id, "Vert sauge") == 1
    assert _stock(client, cord["id"]) == 0  # 2 cords left with the order
    moves = client.get("/api/v1/stock/moves", params={"model_id": base_id}).json()
    assert any(m["note"] == "Commande LM-1002 (site)" and m["delta"] == -2 for m in moves)
    # no cord left: the site is told at the next exchange
    client.post("/api/v1/shop/sync")
    assert {p["sku"]: p["supplies_ok"] for p in site.received[-1]["parts"]}[VERT] is False

    # the site refunds an order: pieces come back to Printy (and the cords)
    site.site_move(CORAIL, 1, "restock", "LM-1001")
    client.post("/api/v1/shop/sync")
    assert _stock(client, base_id, "Corail") == 5 and _stock(client, cord["id"]) == 1

    # a correction on the site
    site.site_move(CORAIL, -2, "admin")
    client.post("/api/v1/shop/sync")
    assert _stock(client, base_id, "Corail") == 3 and _stock(client, cord["id"]) == 1

    # a colour the site does not know: listed, then chosen in the settings
    client.post("/api/v1/stock/move", json={"model_id": base_id, "variant": "Bleu nuit", "color": "#123456", "delta": 1, "reason": "print"})
    st = client.post("/api/v1/shop/sync").json()
    assert st["unmatched_colors"] == ["Bleu nuit"]
    client.patch("/api/v1/settings", json={"shop_colors": {"Bleu nuit": "vert"}})
    assert client.get("/api/v1/shop").json()["unmatched_colors"] == []

    # the site cannot be reached: said, and nothing is lost
    site.fail = "Site injoignable (ConnectError)."
    client.post("/api/v1/stock/move", json={**corail, "delta": 1, "reason": "print"})
    st = client.post("/api/v1/shop/sync").json()
    assert st["error"] == "Site injoignable (ConnectError)."
    site.fail = None
    before = site.parts[CORAIL]["stock"]
    st = client.post("/api/v1/shop/sync").json()
    assert st["error"] is None and site.parts[CORAIL]["stock"] == before + 1


def test_freshen_asks_once_a_minute(monkeypatch):
    """Opening Printy asks the site again, but not on every page of a busy minute."""
    from printy import shopsync

    sync = shopsync.ShopSync()
    assert sync.freshen() is False  # not started: nothing to wake
    sync._task = object()  # type: ignore[assignment]
    clock = [1000.0]
    monkeypatch.setattr(shopsync.time, "monotonic", lambda: clock[0])
    assert sync.freshen() is True
    assert sync._wake.is_set()
    sync._wake.clear()
    clock[0] += 30
    assert sync.freshen() is False
    clock[0] += shopsync.FRESH_S
    assert sync.freshen() is True

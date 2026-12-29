import json
import time
from unittest.mock import Mock

import pytest
import yaml
from fastapi.testclient import TestClient

from agentdeck.core import Deck, Event
from agentdeck.hardware import render_key
from agentdeck.mesh import Mesh
from agentdeck.server import create_app
from agentdeck.usage import Sample, Window, digest

GOOGLE = ["gemini-web", "antigravity"]


def reading(agent, used=22):
    now = time.time()
    return Sample(
        agent=agent,
        ref=digest(agent + ":example"),
        at=now,
        windows=[Window(minutes=300, used=used, reset=int(now) + 3600)],
        context=37 if agent == "antigravity" else None,
    )


def test_upgrade_and_shortcuts(tmp_path):
    profile = {
        "brightness": 48,
        "agents": [
            {"id": "claude", "name": "Claude Code"},
            {"id": "codex", "name": "Dev", "enabled": False},
        ],
        "accounts": {"claude": "shared"},
    }
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(profile))
    d = Deck(tmp_path)
    assert d.settings.accounts == {"claude": "shared"}
    assert not d.settings.agents[1].enabled
    assert d.settings.brightness == 48
    assert d.settings.meters == ["codex", "claude"]
    with pytest.raises(ValueError):
        d.configure({"meters": ["codex", "codex"]})
    d.configure({"meters": GOOGLE})
    d.event(Event(agent="custom", id="1", title="test", status="working"))
    d.db.close()
    d = Deck(tmp_path)
    try:
        assert d.settings.meters == GOOGLE
        assert d.snapshot()["keys"][10]["note"] == "No data"
        for a in GOOGLE:
            d.usage.record(reading(a))
        keys = d.snapshot()["keys"]
        assert [keys[i]["action"] for i in [10, 14]] == GOOGLE
        assert keys[10]["value"] == "78%"
        d.press(14)
        for provider in ("antigravity", "gemini-web", "codex", "claude", "antigravity"):
            assert d.snapshot()["usageView"] == provider
            assert render_key(d.snapshot()["keys"][4]).size == (72, 72)
            d.press(12)
    finally:
        d.db.close()


def test_google_api(tmp_path):
    app = create_app(tmp_path, False, False)
    with TestClient(app, base_url="http://localhost:8765") as client:
        client.headers["Authorization"] = "Bearer " + app.state.deck.token
        assert (
            client.post("/api/settings", json={"meters": GOOGLE}).json()["meters"]
            == GOOGLE
        )
        assert (
            client.post(
                "/api/settings", json={"meters": ["unknown", "claude"]}
            ).status_code
            == 422
        )
        for a in GOOGLE:
            assert client.post(
                "/api/events",
                json={
                    "agent": a,
                    "id": "example",
                    "title": "task",
                    "status": "working",
                },
            ).is_success
            assert client.post("/api/usage", json=reading(a).model_dump()).is_success
        state = client.get("/api/state").json()
        assert {p["agent"] for p in state["usage"]} == set(GOOGLE)
        assert [
            s["context"]["used"] for s in state["sessions"] if s.get("context")
        ] == [37]


@pytest.fixture
def pair(tmp_path):
    a, b = [Mesh(tmp_path / k, Deck(tmp_path / k), 0) for k in ("left", "right")]
    a.me = {"id": "nOne", "name": "Windows", "ip": "127.0.0.1"}
    b.me = {"id": "nTwo", "name": "Omarchy", "ip": "127.0.0.1"}
    a.peers = {b.me["id"]: b.me}
    b.peers = {a.me["id"]: a.me}
    try:
        yield a, b
    finally:
        for x in (a, b):
            x.listen(None)
            x.deck.db.close()


def test_google_sync(pair):
    a, b = pair
    for m in (a, b):
        m.deck.configure({"accounts": {k: "same" for k in GOOGLE}})
    for m, agent in zip((a, b), GOOGLE):
        m.deck.event(
            Event(
                agent=agent,
                id="example",
                title="session",
                status="working",
                url="https://example.com/hidden",
            )
        )
        m.deck.usage.record(reading(agent))
    a.deck.usage.record(reading("claude"))
    legacy = json.loads(a.packet(b.me["id"], usage=True))
    assert "google" not in legacy
    assert [s["agent"] for s in legacy["usage"]] == ["claude"]
    packet = a.packet(b.me["id"], usage=True, google=True)
    assert b"example.com" not in packet
    b.verify = Mock(return_value=True)
    b.listen("127.0.0.1")
    a.port = b.server.server_port
    a.exchange(b.me)
    for m in (a, b):
        state = m.deck.snapshot()
        assert state["network"]["peers"][0]["googleUsage"]
        assert len(state["sessions"]) == 2
        assert len(state["usage"]) == 3
        assert [
            s["context"]["used"] for s in state["sessions"] if s.get("context")
        ] == [37]
    b.deck.usage.record(reading("gemini-web", used=55))
    a.exchange(b.me)
    for m in (a, b):
        google = {
            p["agent"]: p["windows"][0]["remaining"] for p in m.deck.snapshot()["usage"]
        }
        assert google["gemini-web"] == 45 and google["antigravity"] == 78
    a.last[b.me["id"]] = time.monotonic() - 30
    a.expire()
    assert not a.describe()["peers"][0]["googleUsage"]

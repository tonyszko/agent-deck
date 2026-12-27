import pytest
from fastapi.testclient import TestClient

from agentdeck import focus
from agentdeck.core import Deck, Event
from agentdeck.server import create_app


def test_api(tmp_path):
    with TestClient(
        create_app(tmp_path, False, discover=False), base_url="http://localhost:8765"
    ) as client:
        assert client.get("/api/state").status_code == 401
        assert client.get("/api/bootstrap").status_code == 403
        assert (
            client.get(
                "/api/bootstrap",
                headers={"Host": "external", "sec-fetch-site": "same-origin"},
            ).status_code
            == 403
        )
        token = client.get(
            "/api/bootstrap", headers={"sec-fetch-site": "same-origin"}
        ).json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        assert (
            client.post(
                "/api/events",
                json={
                    "id": "1",
                    "agent": "a",
                    "title": "x",
                    "status": "idle",
                    "url": "file:///tmp/x",
                },
            ).status_code
            == 422
        )

        def post(path, **values):
            result = client.post("/api/" + path, json=values)
            assert result.status_code == 200, result.text
            return result.json()

        for i in range(12):
            post("events", id=str(i), agent="codex", title=str(i), status="working")
        post("events", id="0", agent="claude", title="same id", status="approval")
        state = lambda: client.get("/api/state").json()
        assert len(state()["keys"]) == 15
        assert state()["pages"] == 2
        post("press", index=11)
        assert state()["keys"][0]["id"] == "claude:0"
        post("press", index=11)
        post("press", index=14)
        assert state()["page"] == 2
        post("swap", a=2, b=9)
        assert state()["keys"][9]["agent"] == "claude"
        post("settings", demo=True)
        post("swap", a=0, b=9)
        post("dismiss", id="demo-0")
        assert len(post("settings", demo=False)["sessions"]) == 13
        post("events", id="0", agent="claude", title="done", status="review")
        with client.websocket_connect(
            "ws://localhost:8765/api/live", headers={"origin": "http://localhost:8765"}
        ) as ws:
            ws.send_text(token)
            assert ws.receive_json()["keys"][12]["count"] == 1
    deck = Deck(tmp_path)
    assert deck.slots[19]["status"] == "review"
    assert deck.slots[0]["status"] == "unknown"
    deck.db.close()


def test_agents(tmp_path):
    deck = Deck(tmp_path)
    ev = Event(id="a", agent="custom", title="Work", status="input")
    assert deck.event(ev)
    agents = deck.snapshot()["agents"]
    agents[-1]["enabled"] = False
    deck.configure({"agents": agents})
    assert not deck.event(ev)
    assert not deck.snapshot()["sessions"]
    with pytest.raises(ValueError):
        deck.configure({"agents": agents * 2})
    deck.db.close()


def test_deck_only_shows_actionable_sessions(tmp_path, monkeypatch):
    deck = Deck(tmp_path)

    def send(i, status):
        deck.event(Event(id=str(i), agent="custom", title="Task", status=status))

    for i, status in enumerate(
        [
            "unknown",
            "working",
            "idle",
            "approval",
            "offline",
            "input",
            "error",
            "review",
        ]
    ):
        send(i, status)
    for i in range(8, 24):
        send(i, "unknown")
    state = deck.snapshot()
    assert len(state["sessions"]) == 24
    assert state["pages"] == 1
    assert [k["status"] for k in state["keys"] if k["kind"] == "session"] == [
        "working",
        "approval",
        "input",
        "error",
        "review",
    ]
    deck.swap(0, 9)
    deck.swap(1, 2)
    monkeypatch.setattr(focus, "activate", lambda key, long: key["id"])
    assert deck.press(9) == "custom:1"
    assert deck.press(1) == "custom:5"
    assert deck.press(2) == "custom:3"
    assert deck.slots[0]["status"] == "unknown"
    for key, count in [(11, 3), (12, 1)]:
        deck.press(key)
        assert sum(k["kind"] == "session" for k in deck.snapshot()["keys"]) == count
        deck.press(key)
        assert deck.press(9) == "custom:1"
    for i in range(8):
        send(i, "idle")
    assert all(k["kind"] == "empty" for k in deck.snapshot()["keys"][:10])
    for i in range(11):
        send(i, "review")
    deck.press(14)
    assert deck.snapshot()["page"] == 2
    send(0, "unknown")
    assert deck.snapshot()["page"] == deck.snapshot()["pages"] == 1
    assert len(deck.snapshot()["sessions"]) == 24
    deck.db.close()


def test_focus(monkeypatch):
    urls = []
    monkeypatch.setattr(focus.webbrowser, "open", urls.append)
    key = {
        "kind": "session",
        "id": "chatgpt:x",
        "title": "Work",
        "url": "https://chatgpt.com/c/x",
    }
    focus.activate(key)
    focus.activate(key, True)
    assert urls == [key["url"], "http://127.0.0.1:8765/#session/chatgpt%3Ax"]


def test_linux(monkeypatch):
    calls = []

    def run(args, timeout):
        calls.append(args)
        return b'[{"pid":44,"address":"0xff"}]' if len(calls) == 1 else b"ok"

    monkeypatch.setattr(focus.subprocess, "check_output", run)
    assert focus.hyprland([42, 44])
    assert calls[-1][-1] == "address:0xff"

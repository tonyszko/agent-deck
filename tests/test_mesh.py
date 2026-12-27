import json
import time
from unittest.mock import Mock

import pytest

from agentdeck import mesh
from agentdeck.core import Deck, Event


@pytest.fixture
def pair(tmp_path):
    a, b = [mesh.Mesh(tmp_path / k, Deck(tmp_path / k), 0) for k in ("left", "right")]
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


def insert(m, status="review"):
    m.deck.event(
        Event(
            id="private-session",
            agent="codex",
            title="project",
            status=status,
            pid=123,
            url="https://example.com/hidden",
            detail="private detail",
        )
    )


def test_bidirectional_over_tcp(pair, monkeypatch):
    a, b = pair
    insert(a, "working")
    insert(b)
    b.verify = Mock(return_value=False)
    b.listen(b.me["ip"])
    a.port = b.server.server_port
    a.exchange(b.me)
    assert len(a.deck.slots) == len(b.deck.slots) == 1
    b.verify.return_value = True
    a.exchange(b.me)
    assert len(a.deck.slots) == len(b.deck.slots) == 2
    state = a.deck.snapshot()
    assert state["network"]["peers"][0]["online"]
    assert [x["device"] for x in state["sessions"]] == ["Windows", "Omarchy"]
    assert len({x["id"] for x in state["sessions"]}) == 2
    assert "pid" not in state["sessions"][1]
    packet = a.packet("nTwo")
    assert len(json.loads(packet)["sessions"]) == 1
    for private in (b"private", b"example.com", a.deck.token.encode(), b'"pid"'):
        assert private not in packet
    activate = Mock()
    monkeypatch.setattr("agentdeck.focus.activate", activate)
    a.deck.press(1)
    assert activate.call_args.args[1] is True
    a.deck.press(1, True)
    a.exchange(b.me)
    assert b.deck.slots[0]["status"] == "reviewed"
    assert a.deck.snapshot()["keys"][12]["count"] == 0
    insert(b, "working")
    insert(b)
    a.exchange(b.me)
    assert a.deck.snapshot()["keys"][12]["count"] == 1
    a.last["nTwo"] = time.monotonic() - 16
    a.expire()
    assert a.deck.slots[1]["status"] == "offline"
    a.exchange(b.me)
    assert a.deck.slots[1]["status"] == "review"
    b.deck.dismiss("codex:private-session")
    a.exchange(b.me)
    assert len(a.deck.slots) == 1


def test_packet_validation_and_stale_review(pair):
    a, b = pair
    insert(a)
    payload = a.packet("nTwo")
    obj = json.loads(payload)
    obj["sessions"][0]["url"] = "https://example.com"
    with pytest.raises(ValueError):
        b.accept(a.me, json.dumps(obj))
    b.accept(a.me, payload)
    b.deck.press(0, True)
    insert(a, "working")
    insert(a)
    a.accept(b.me, b.packet("nOne"))
    assert a.deck.slots[0]["status"] == "review"
    b.peers = {}
    b.expire()
    assert not b.deck.slots
    with pytest.raises(ValueError):
        b.accept(a.me, payload)


def test_pair(tmp_path, monkeypatch):
    def node(i, user):
        return {
            "ID": str(i),
            "HostName": "PC" + str(i),
            "TailscaleIPs": [f"100.90.1.{i}"],
            "UserID": user,
        }

    status = {
        "BackendState": "Running",
        "Self": node(1, 42),
        "Peer": {"a": node(2, 42), "b": node(3, 43)},
    }
    monkeypatch.setattr(mesh, "tailscale", lambda *args: status)
    with pytest.raises(ValueError):
        mesh.configure(tmp_path, "pair", "PC3")
    mesh.configure(tmp_path, "pair", "pc2")
    assert mesh.pins(tmp_path) == {"2": "PC2"}
    mesh.configure(tmp_path, "unpair", "PC2")
    assert not mesh.pins(tmp_path)

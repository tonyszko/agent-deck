import json
import time
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from agentdeck import hooks
from agentdeck.core import Deck, Event
from agentdeck.hardware import render_key
from agentdeck.mesh import Mesh
from agentdeck.usage import extract, read_codex, tone


def data(agent="codex", used=94):
    now = int(time.time())
    if agent == "claude":
        return {
            "session_id": "abc",
            "rate_limits": {
                "five_hour": {"used_percentage": used, "resets_at": now + 1800}
            },
            "context_window": {"context_window_size": 200000, "used_percentage": 43.5},
        }
    return {
        "type": "token_count",
        "info": {
            "model_context_window": 100000,
            "last_token_usage": {"total_tokens": 60000},
            "total_token_usage": {"total_tokens": 1000000},
        },
        "rate_limits": {
            "limit_id": "codex",
            "primary": {
                "window_minutes": 300,
                "used_percent": used,
                "resets_at": now + 1000,
            },
            "secondary": {
                "window_minutes": 10080,
                "used_percent": 30,
                "resets_at": now + 500000,
            },
        },
    }


def test_logs(tmp_path):
    p = tmp_path / "test.jsonl"
    row = json.dumps(
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "event_msg",
            "payload": data(),
        }
    ).encode()
    p.write_bytes(b"z" * 80000 + b"\n" + row + b"\n" + row[:70])
    offset, samples = read_codex(p, "test", 0)
    assert len(samples) == 1 and samples[0].context == 60
    assert samples[0].windows[1].used == 30
    with p.open("ab") as f:
        f.write(row[70:] + b"\n")
    end, more = read_codex(p, "test", offset)
    assert len(more) == 1 and read_codex(p, "test", end)[1] == []


def test_hardware_and_expiry(tmp_path):
    d = Deck(tmp_path)
    d.event(Event(agent="codex", id="id", title="name", status="working"))
    at = time.time()
    s = extract("codex", "id", data(), at)
    d.usage.record(s)
    assert d.snapshot()["keys"][10]["value"] == "6%"
    d.press(10)
    keys = d.snapshot()["keys"]
    assert keys[5]["value"] == "60%" and keys[1]["value"] == "70%"
    for key in keys:
        assert render_key(key).size == (72, 72)
    d.press(10)
    assert d.snapshot()["keys"][0]["kind"] == "session"
    d.db.close()
    d = Deck(tmp_path)
    assert d.snapshot()["sessions"][0]["context"]["used"] == 60
    s.windows[0].reset = int(at) - 1
    s.at += 1
    d.usage.record(s)
    assert d.snapshot()["usage"][0]["windows"][0]["remaining"] is None
    assert d.snapshot()["keys"][10]["value"] == "70%"
    d.db.close()


def test_claude(tmp_path, monkeypatch):
    s = extract("claude", "abc", data("claude"), time.time())
    assert s.context == 43.5 and s.windows[0].used == 94
    assert not extract("claude", "abc", {}, time.time()).windows
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    path = hooks.install("claude")
    assert json.loads(path.read_text())["statusLine"]["command"].endswith(
        " agentdeck-claude-usage"
    )
    path.write_text(json.dumps({"statusLine": {"command": "custom"}}))
    hooks.install("claude")
    hooks.install("claude", True)
    assert json.loads(path.read_text())["statusLine"]["command"] == "custom"


def test_sync_and_legacy(tmp_path):
    a, b = [Mesh(tmp_path / k, Deck(tmp_path / k), 0) for k in ("A", "B")]
    for m, k in [(a, "A"), (b, "B")]:
        m.me = {"id": k, "name": k, "ip": "127.0.0.1"}
        m.deck.configure({"accounts": {"codex": "shared"}})
        m.deck.event(Event(agent="codex", id="id", title="project", status="working"))
    a.peers = {"B": b.me}
    b.peers = {"A": a.me}
    now = time.time()
    a.deck.usage.record(extract("codex", "id", data(used=10), now - 300))
    b.deck.usage.record(extract("codex", "id", data(used=80), now))
    assert "usage" not in json.loads(a.packet("B"))
    b.verify = Mock(return_value=True)
    b.listen("127.0.0.1")
    try:
        a.port = b.server.server_port
        a.exchange(b.me)
        for m in (a, b):
            s = m.deck.snapshot()
            assert (
                len(s["usage"]) == 1 and s["usage"][0]["windows"][0]["remaining"] == 20
            )
            assert all(x["context"]["used"] == 60 for x in s["sessions"])
            assert s["network"]["peers"][0]["usage"]
        b.deck.configure({"accounts": {"codex": "business"}})
        b.deck.usage.record(extract("codex", "id", data(used=30), now + 1))
        a.exchange(b.me)
        assert len(a.deck.snapshot()["usage"]) == 2
        a.last["B"] -= 20
        a.expire()
        assert len(a.deck.snapshot()["usage"]) == 1
    finally:
        b.listen(None)
        for m in (a, b):
            m.deck.db.close()


@pytest.mark.parametrize(
    "n,expected",
    [
        (0, "critical"),
        (5, "critical"),
        (10, "danger"),
        (25, "warn"),
        (26, "good"),
        (None, "muted"),
    ],
)
def test_threshold(n, expected):
    assert tone(n) == expected

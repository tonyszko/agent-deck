import json
import os
import sqlite3
import time
from datetime import UTC, datetime
from uuid import uuid4

from agentdeck.core import Deck, Event
from agentdeck.discovery import Discovery


def line(kind, stamp):
    return (
        json.dumps(
            {
                "timestamp": datetime.fromtimestamp(stamp, UTC).isoformat(),
                "type": "event_msg",
                "payload": {"type": kind},
            },
            separators=(",", ":"),
        )
        + "\n"
    )


def session(home, client="Codex Desktop"):
    tid = str(uuid4())
    path = home / "sessions" / f"rollout-{tid}.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "type": "session_meta",
                "payload": {
                    "id": tid,
                    "originator": client,
                    "source": "vscode",
                    "cwd": "/code/example",
                },
            }
        )
        + "\n"
    )
    return tid, path


def test_start_live_restart_and_dismiss(tmp_path):
    now = time.time() - 20
    tid, path = session(tmp_path)
    session(tmp_path, "VS Code")
    with path.open("a") as f:
        f.write(line("task_started", now))
    deck = Deck(tmp_path / "data")
    watcher = Discovery(deck, tmp_path)
    watcher.scan()
    assert len(deck.slots) == 1
    assert deck.slots[0]["status"] == "working"
    watcher.scan()
    assert len(deck.history) == 1
    _second, other = session(tmp_path)
    with other.open("a") as f:
        f.write(line("task_started", now + 1))
    with path.open("a") as f:
        f.write(line("task_complete", now + 2).rstrip())
    watcher.scan()
    assert len(deck.slots) == 2
    assert deck.slots[0]["status"] == "working"
    with path.open("a") as f:
        f.write("\n")
    watcher.scan()
    assert deck.slots[0]["status"] == "review"
    deck.dismiss("codex:" + tid)
    deck.db.close()
    deck = Deck(tmp_path / "data")
    watcher = Discovery(deck, tmp_path)
    watcher.scan()
    assert len(deck.slots) == 1
    assert deck.slots[1]["status"] == "working"
    with path.open("a") as f:
        f.write(line("task_started", time.time() + 1))
    watcher.scan()
    assert deck.slots[0]["status"] == "working"
    deck.db.close()


def test_catalog(tmp_path):
    db = sqlite3.connect(tmp_path / "state_5.sqlite")
    db.execute(
        "CREATE TABLE threads(id,rollout_path,cwd,updated_at,archived,originator,source)"
    )
    tid, path = session(tmp_path)
    stamp = time.time() - 7200
    with path.open("a") as f:
        f.write(line("task_started", stamp))
    os.utime(path, (stamp, stamp))
    for ident, src, client in [
        (tid, "vscode", "Codex Desktop"),
        (str(uuid4()), "vscode", None),
        (str(uuid4()), "subagent", "Codex Desktop"),
        (str(uuid4()), "vscode", "VS Code"),
    ]:
        db.execute(
            "INSERT INTO threads VALUES(?,?,?,?,?,?,?)",
            (ident, str(path), "/project", stamp, 0, client, src),
        )
    db.commit()
    deck = Deck(tmp_path / "data")
    watcher = Discovery(deck, tmp_path)
    watcher.scan()
    assert len(deck.slots) == 2
    assert {s["status"] for s in deck.slots.values()} == {"unknown"}
    deck.event(Event(id=tid, agent="codex", title="project", status="approval"))
    watcher.scan()
    key = deck.snapshot()["keys"][0]
    assert key["id"] == "codex:" + tid
    assert key["status"] == "approval"
    db.execute("UPDATE threads SET archived=1 WHERE id=?", (tid,))
    db.commit()
    watcher.scan()
    assert len(deck.slots) == 1
    db.close()
    deck.db.close()


def test_new_session_promoted(tmp_path):
    deck = Deck(tmp_path / "data")
    for i in range(10):
        deck.event(Event(id=str(i), agent="codex", title="project", status="unknown"))
    tid, path = session(tmp_path)
    with path.open("a") as f:
        f.write(line("task_started", time.time()))
    Discovery(deck, tmp_path).scan()
    assert len(deck.slots) == 11
    assert "codex:" + tid in [k["id"] for k in deck.snapshot()["keys"]]
    deck.db.close()

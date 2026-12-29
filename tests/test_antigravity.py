import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from agentdeck import antigravity as agy
from agentdeck import hooks
from agentdeck.usage import digest


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path / ".gemini"


def test_install_and_remove(home):
    path = home / "config/hooks.json"
    settings = home / "antigravity-cli/settings.json"
    path.parent.mkdir(parents=True)
    other = b'{"linter":{"enabled":false}}'
    path.write_bytes(other)
    assert hooks.install("antigravity") == path
    hooks.install("antigravity")
    assert [b.read_bytes() for b in path.parent.glob("*.bak")] == [other]
    block = json.loads(path.read_bytes())[agy.KEY]
    assert set(block) == {"PreInvocation", "Stop"}
    for value in block.values():
        assert value[0]["command"].endswith(" hook antigravity")
    line = json.loads(settings.read_bytes())["statusLine"]
    assert line["command"].endswith(" agentdeck-antigravity-usage")
    assert line["stack_with_default"] is True
    hooks.install("antigravity", True)
    assert json.loads(path.read_bytes()) == json.loads(other)
    assert json.loads(settings.read_bytes()) == {}


def test_preflight_and_custom_status(home):
    settings = home / "antigravity-cli/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{")
    with pytest.raises(ValueError):
        hooks.install("antigravity")
    assert not (home / "config/hooks.json").exists()
    source = b'{"statusLine":{"command":"my-stats"},"foo":12}'
    settings.write_bytes(source)
    hooks.install("antigravity")
    hooks.install("antigravity", True)
    assert settings.read_bytes() == source


@pytest.mark.parametrize(
    ("reason", "idle", "expected"),
    [
        ("NO_TOOL_CALL", True, "review"),
        ("ERROR", True, "error"),
        ("USER_CANCELED", True, "idle"),
        ("NO_TOOL_CALL", False, "working"),
    ],
)
def test_hooks(reason, idle, expected, monkeypatch, capsys):
    raw = {
        "conversationId": "abc",
        "cwd": "/private/project",
        "hookEventName": "Stop",
        "lastUserInput": "secret",
        "fullyIdle": idle,
        "terminationReason": reason,
        "transcriptPath": "/home/user/.gemini/antigravity-cli/brain/abc/transcript.jsonl",
    }
    post = Mock()
    monkeypatch.setattr(hooks, "_post", post)
    monkeypatch.setattr(
        hooks, "_agent_pid", lambda name: 123 if name == "agy" else None
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(raw)))
    hooks.receive("antigravity")
    post.assert_called_once_with(
        {
            "id": "abc",
            "title": "project",
            "agent": "antigravity",
            "status": expected,
            "pid": 123,
        }
    )
    assert capsys.readouterr().out == "{}\n"
    assert (
        agy.event(raw | {"hookEventName": "PreInvocation"}, False)["status"]
        == "working"
    )
    assert agy.event(raw | {"rootConversationId": "other"}, False) is None
    shared = raw | {"transcriptPath": "/.gemini/antigravity/brain/transcript.jsonl"}
    assert agy.event(shared, False)["status"] == expected
    monkeypatch.setattr(hooks, "_agent_pid", lambda name: None)
    assert (
        agy.event(
            raw | {"transcriptPath": "/.gemini/antigravity/brain/transcript.jsonl"},
            False,
        )
        is None
    )


def test_statusline(monkeypatch, capsys):
    raw = {
        "conversation_id": "abc",
        "cwd": r"C:\Temp\work",
        "agent_state": "tool_use",
        "tool_confirmation_pending": True,
        "email": "secret",
        "conversation_title": "secret",
        "context_window": {"used_percentage": 17.4, "context_window_size": 200000},
        "quota": {
            "gemini-weekly": {
                "remaining_fraction": 0.9378,
                "reset_time": "2099-01-01T00:00:00Z",
            },
            "gemini-5h": {"remaining_fraction": 0, "reset_in_seconds": 3600},
            "other-5h": {"remaining_fraction": 1, "reset_in_seconds": 900},
        },
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(raw)))
    post = Mock()
    monkeypatch.setattr(hooks, "_post", post)
    hooks.receive("antigravity", usage=True)
    event, measurement = post.call_args_list
    assert "secret" not in repr(post.call_args_list)
    assert event.args[0]["status"] == "approval"
    assert measurement.kwargs == {"usage": True}
    sample = measurement.args[0]
    assert sample["ref"] == digest("antigravity:abc")
    assert sample["context"] == 17.4 and sample["size"] == 200000
    assert [(w["minutes"], w["used"]) for w in sample["windows"]] == [
        (10080, 6.22),
        (300, 100),
    ]
    assert not capsys.readouterr().out
    assert agy.event({"conversation_id": "abc", "agent_state": "idle"}, True) is None


def test_usage_command_envelope():
    def bucket(key, remaining):
        return {
            "id": key,
            "remaining_fraction": remaining,
            "reset_time": "2030-01-03T00:00:00Z",
        }

    groups = [
        {
            "name": "Gemini Models",
            "buckets": [bucket("gemini-weekly", 0.87), bucket("gemini-5h", 0.72)],
        },
        {"name": "Claude and GPT models", "buckets": [bucket("other-5h", 0.11)]},
    ]
    payload = {
        "command": {"name": "usage", "data": {"groups": groups}},
        "usage": {"total_tokens": 0},
    }
    reading = agy.sample(payload, 1)
    assert {w.minutes: w.used for w in reading.windows} == {300: 28, 10080: 13}
    assert reading.context is None


def test_ignore_ambiguous_values():
    q = {"remaining_fraction": 0.5, "reset_in_seconds": 123}
    for bad in [
        {"remaining_amount": 10, "reset_in_seconds": 123},
        q | {"disabled": True},
        q | {"reset_time": "bad"},
        q | {"remaining_fraction": 2},
        q | {"reset_in_seconds": -1},
    ]:
        assert not agy.sample({"quota": {"gemini-weekly": bad}}, 1).windows
    assert not agy.sample({"quota": {"gemini-unknown": q}}, 1).windows


@pytest.mark.parametrize("fallback", [False, True])
def test_refresh(tmp_path, monkeypatch, fallback):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path
    if fallback:
        folder = tmp_path / ("agy" if os.name == "nt" else ".local") / "bin"
        folder.mkdir(parents=True)
    binary = folder / ("agy.exe" if os.name == "nt" else "agy")
    binary.touch(mode=0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    post = Mock(return_value=True)
    run = Mock(
        return_value=Mock(
            stdout=b'{"buckets":[{"bucketId":"gemini-weekly","remainingFraction":0.7,"resetInSeconds":1234}]}'
        )
    )
    monkeypatch.setattr(agy.subprocess, "run", run)
    monkeypatch.setattr(hooks, "_post", post)
    agy.refresh()
    assert run.call_args.args[0] == [binary, "usage", "--json"]
    assert post.call_args.args[0]["windows"][0]["used"] == 30


@pytest.mark.parametrize("reviewed", [False, True])
def test_late_statusline_after_stop(tmp_path, monkeypatch, reviewed):
    from agentdeck.core import Deck, Event
    from agentdeck.usage import Sample

    deck = Deck(tmp_path)

    def deliver(payload, usage=False):
        if usage:
            deck.usage.record(Sample.model_validate(payload))
        else:
            deck.event(Event.model_validate(payload))
        return True

    def send(data, line=False):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
        hooks.receive("antigravity", usage=line)

    monkeypatch.setattr(hooks, "_post", deliver)
    monkeypatch.setattr(hooks, "_agent_pid", lambda name: 234)
    hook = {"conversationId": "test", "cwd": "project"}
    start = hook | {"hookEventName": "PreInvocation"}
    line = {
        "conversation_id": "test",
        "agent_state": "working",
        "context_window": {"used_percentage": 3.53},
    }
    try:
        send(start)
        send(line | {"tool_confirmation_pending": True}, True)
        assert deck.snapshot()["sessions"][0]["status"] == "approval"
        send(line, True)
        assert deck.snapshot()["sessions"][0]["status"] == "working"
        send(hook | {"hookEventName": "Stop", "fullyIdle": True})
        if reviewed:
            deck.press(0, True)
        ended = deck.snapshot()["sessions"][0]
        send(line | {"context_window": {"used_percentage": 4.82}}, True)
        after = deck.snapshot()["sessions"][0]
        assert after["updated"] == ended["updated"]
        assert after["status"] == ("reviewed" if reviewed else "review")
        assert after["context"]["used"] == 4.82
        assert "statusline" not in after
        send(start)
        assert deck.snapshot()["sessions"][0]["status"] == "working"
    finally:
        deck.db.close()

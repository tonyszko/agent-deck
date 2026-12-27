import io
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from agentdeck import hooks


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("AGENTDECK_HOME", raising=False)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))


@pytest.mark.parametrize(
    "agent,filename", [("codex", "hooks.json"), ("claude", "settings.json")]
)
def test_safe_merge(tmp_path, agent, filename):
    path = tmp_path / agent / filename
    assert hooks.install(agent, uninstall=True) == path
    assert not path.exists()
    path.parent.mkdir()
    custom = {"type": "command", "command": "echo agentdeck hook codex"}
    original = {
        "other": True,
        "hooks": {"Stop": [{"hooks": [custom]}], "OtherEvent": [{"hooks": [custom]}]},
    }
    old = json.dumps(original).encode()
    path.write_bytes(old)
    assert hooks.install(agent) == path
    hooks.install(agent)
    (backup,) = path.parent.glob("*.bak")
    assert backup.read_bytes() == old
    config = json.loads(path.read_bytes())
    assert len(config["hooks"]["Stop"]) == 2
    assert ("Notification" in config["hooks"]) == (agent == "claude")
    assert config["hooks"]["PermissionRequest"][0]["hooks"][0]["type"] == "command"
    # Keep an unrelated command even if someone moved it into our group.
    config["hooks"]["Stop"][-1]["hooks"].append(custom)
    path.write_text(json.dumps(config))
    hooks.install(agent, uninstall=True)
    hooks.install(agent, uninstall=True)
    original["hooks"]["Stop"].append({"hooks": [custom]})
    assert json.loads(path.read_bytes()) == original
    assert len(list(path.parent.glob("*.bak"))) == 2


@pytest.mark.parametrize(
    "data", [b"{", b'{"a":1,"a":2}', b'{"hooks":[]}', b'{"hooks":{"Stop":[{}]}}']
)
def test_invalid_config_untouched(tmp_path, data):
    path = tmp_path / "claude" / "settings.json"
    path.parent.mkdir()
    path.write_bytes(data)
    with pytest.raises((ValueError, TypeError)):
        hooks.install("claude")
    assert path.read_bytes() == data


def test_command_forms(monkeypatch):
    exe = "C:/My Apps/agentdeck.exe"
    monkeypatch.setattr(sys, "executable", exe)
    assert hooks._handler("claude")["args"] == [
        "-I",
        "-m",
        "agentdeck",
        "hook",
        "claude",
    ]
    assert hooks._handler("codex")["command"].endswith(" -I -m agentdeck hook codex")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert hooks._handler("claude")["command"] == exe
    assert hooks._handler("claude")["args"] == ["hook", "claude"]
    assert hooks._handler("codex")["command"].endswith(" hook codex")
    assert "-m" not in hooks._handler("codex")["command"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell expansion")
def test_unsafe_codex_path_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", "C:/%PATH%/agentdeck.exe")
    with pytest.raises(ValueError):
        hooks.install("codex")
    assert not (tmp_path / "codex" / "hooks.json").exists()


@pytest.mark.parametrize(
    "name,extra,status",
    [
        ("SessionStart", {}, "idle"),
        ("UserPromptSubmit", {}, "working"),
        ("PreToolUse", {"tool_name": "AskUserQuestion"}, "input"),
        ("PermissionRequest", {}, "approval"),
        ("PostToolUse", {}, "working"),
        ("Notification", {"notification_type": "permission_prompt"}, "approval"),
        ("Notification", {"notification_type": "elicitation_dialog"}, "input"),
        ("StopFailure", {}, "error"),
        ("Stop", {}, "review"),
        ("SessionEnd", {}, "offline"),
    ],
)
def test_receive_only_sends_metadata(
    tmp_path, monkeypatch, capsys, name, extra, status
):
    (tmp_path / ".agentdeck").mkdir()
    (tmp_path / ".agentdeck" / "token").write_text("local-token\n")
    raw = dict(
        session_id="abc",
        cwd=r"C:\private\Żółć",
        hook_event_name=name,
        prompt="secret",
        message="secret",
        tool_input={"command": "secret"},
        last_assistant_message="secret",
        **extra,
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(raw)))
    client = Mock()
    monkeypatch.setattr(hooks.http.client, "HTTPConnection", client)
    monkeypatch.setattr(hooks, "_agent_pid", lambda agent: 123)
    hooks.receive("claude")
    client.assert_called_once_with("127.0.0.1", 8765, timeout=0.5)
    method, path, body, headers = client.return_value.request.call_args.args
    assert (method, path) == ("POST", "/api/events")
    assert headers["Authorization"] == "Bearer local-token"
    assert json.loads(body) == {
        "agent": "claude",
        "id": "abc",
        "title": "Żółć",
        "status": status,
        "pid": 123,
    }
    assert capsys.readouterr() == ("", "")


def test_unavailable_deck_and_bad_input_are_silent(tmp_path, monkeypatch, capsys):
    client = Mock(side_effect=ConnectionRefusedError)
    monkeypatch.setattr(hooks.http.client, "HTTPConnection", client)
    good = '{"session_id":"x", "hook_event_name":"Stop"}'
    for data in [
        good,
        "{",
        "null",
        "{}",
        '{"session_id":"x", "hook_event_name":"Unexpected"}',
    ]:
        monkeypatch.setattr(sys, "stdin", io.StringIO(data))
        hooks.receive("codex")
    client.assert_not_called()
    (tmp_path / ".agentdeck").mkdir()
    (tmp_path / ".agentdeck" / "token").write_text("token")
    monkeypatch.setattr(sys, "stdin", io.StringIO(good))
    hooks.receive("codex")
    client.assert_called_once()
    assert capsys.readouterr() == ("", "")

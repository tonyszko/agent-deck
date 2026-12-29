"""Install and receive passive, user-scoped command hooks."""

import http.client
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path, PureWindowsPath

import psutil

_COMMON = {
    "SessionStart": "idle",
    "UserPromptSubmit": "working",
    "PreToolUse": "working",
    "PermissionRequest": "approval",
    "PostToolUse": "working",
    "Stop": "review",
    "Interrupt": "idle",
    "SessionEnd": "offline",
}
_EVENTS = {
    "codex": _COMMON,
    "claude": {
        **_COMMON,
        "PostToolUseFailure": "error",
        "StopFailure": "error",
        "Notification": None,
    },
}
_NOTIFICATIONS = {
    "permission_prompt": "approval",
    "elicitation_dialog": "input",
    "elicitation_url_dialog": "input",
    "agent_needs_input": "input",
    "idle_prompt": "review",
}
_MARK = "Agent Deck"


def _config(agent: str) -> Path:
    if agent == "codex":
        return Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "hooks.json"
    if agent == "claude":
        return (
            Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
            / "settings.json"
        )
    raise ValueError(f"Unknown agent {agent!r}")


def _handler(agent: str) -> dict:
    # Hooks run in arbitrary projects. Isolated mode keeps those projects off sys.path.
    args = [] if getattr(sys, "frozen", False) else ["-I", "-m", "agentdeck"]
    args.extend(["hook", agent])
    handler = {"type": "command", "timeout": 3, "statusMessage": _MARK}
    if agent == "claude":
        return dict(handler, command=sys.executable, args=args)
    if os.name == "nt":
        exe = Path(sys.executable).as_posix()
        if any(c in exe for c in '%!$`"\r\n'):
            raise ValueError("Unsafe character in the Codex hook executable path")
        command = f'"{exe}"' if any(c in exe for c in " &()^'") else exe
    else:
        command = shlex.quote(sys.executable)
    return dict(handler, command=" ".join([command, *args]))


def _owned(handler: dict, agent: str) -> bool:
    if handler.get("type") != "command" or handler.get("statusMessage") != _MARK:
        return False
    command = handler.get("command")
    if not isinstance(command, str):
        return False
    if agent == "claude":
        return handler.get("args") in (
            ["hook", agent],
            ["-I", "-m", "agentdeck", "hook", agent],
        )
    return command.endswith(" hook codex")


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _merge(config: dict, agent: str, uninstall: bool) -> None:
    if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
        raise TypeError("Expected a JSON settings object with an optional hooks object")
    hooks = config.setdefault("hooks", {})
    for event in _EVENTS[agent]:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise TypeError(f"Invalid hook list for {event}")
        kept = []
        for group in groups:
            handlers = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(handlers, list) or not all(
                isinstance(h, dict) for h in handlers
            ):
                raise ValueError(f"Invalid hook group for {event}")
            remaining = [h for h in handlers if not _owned(h, agent)]
            if remaining or not handlers:
                kept.append(dict(group, hooks=remaining))
        if not uninstall:
            kept.append({"hooks": [_handler(agent)]})
        if kept:
            hooks[event] = kept
        elif groups:
            del hooks[event]
    if not hooks:
        config.pop("hooks")


def _statusline(config, uninstall):
    current = config.get("statusLine")
    owned = isinstance(current, dict) and str(current.get("command", "")).endswith(
        " agentdeck-claude-usage"
    )
    if uninstall:
        if owned:
            config.pop("statusLine")
    elif not current or owned:
        exe = Path(sys.executable).as_posix()
        if any(c in exe for c in '%!$`"\r\n'):
            raise ValueError("Unsafe path for statusLine")
        prefix = '"' + exe + '"'
        if not getattr(sys, "frozen", False):
            prefix += " -I -m agentdeck"
        config["statusLine"] = {
            "type": "command",
            "command": prefix + " agentdeck-claude-usage",
        }


def install(agent: str, uninstall: bool = False) -> Path:
    """Merge into user settings, backing up the exact old bytes before replacement."""
    if agent == "antigravity":
        from .antigravity import install as install_agy

        return install_agy(uninstall)
    path = _config(agent)
    original, config = _read(path)
    if (
        uninstall
        and isinstance(config, dict)
        and config.get("hooks", {}) == {}
        and not config.get("statusLine")
    ):
        return path
    before = json.dumps(config, allow_nan=False)
    _merge(config, agent, uninstall)
    if agent == "claude":
        _statusline(config, uninstall)
    if json.dumps(config) != before:
        _write(path, original, config)
    return path


def _read(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to replace a symbolic link at {path}")
    original = path.read_bytes() if path.exists() else None
    config = {} if original is None else json.loads(original, object_pairs_hook=_unique)
    return original, config


def _write(path, original, config):
    data = (
        json.dumps(config, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            temp = Path(tmp.name)
            tmp.write(data)
        if original is not None:
            with tempfile.NamedTemporaryFile(
                dir=path.parent,
                prefix=f"{path.name}.agentdeck-",
                suffix=".bak",
                delete=False,
            ) as out:
                out.write(original)
            temp.chmod(path.stat().st_mode)
        if (path.read_bytes() if path.exists() else None) != original:
            raise ValueError(f"Settings changed during installation. Retry with {path}")
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _agent_pid(agent: str) -> int | None:
    # Shells, virtualenv launchers and frozen executables can add intermediate parents.
    try:
        for parent in psutil.Process().parents():
            if parent.name().lower().removesuffix(".exe") == agent:
                return parent.pid
    except psutil.Error:
        pass
    return None


def _event(agent: str, raw: dict) -> dict | None:
    session = raw.get("session_id")
    if not isinstance(session, str) or not session.strip():
        return None
    name = raw.get("hook_event_name")
    status = _EVENTS[agent].get(name)
    if name == "Notification" and agent == "claude":
        status = _NOTIFICATIONS.get(raw.get("notification_type"))
    if name == "PreToolUse" and raw.get("tool_name") in (
        "AskUserQuestion",
        "request_user_input",
    ):
        status = "input"
    if not status:
        return None
    title = PureWindowsPath(raw.get("cwd") or "").name or agent.capitalize()
    payload = {"id": session, "agent": agent, "title": title[:100], "status": status}
    if pid := _agent_pid(agent):
        payload["pid"] = pid
    return payload


def receive(agent: str, usage=False) -> None:
    """Observe only. Leave stdout empty and never fail a tool call if the deck is offline."""
    if agent == "antigravity":
        from .antigravity import receive as receive_agy

        return receive_agy(usage)
    try:
        stream = getattr(sys.stdin, "buffer", sys.stdin)
        raw = json.loads(stream.read(8 * 1024 * 1024))
        if usage:
            import time

            from .usage import extract

            if not isinstance(raw, dict) or not raw.get("session_id"):
                return
            sample = extract("claude", raw["session_id"], raw, time.time())
            text = [
                f"{'5h' if w.minutes == 300 else '7d'} {100 - w.used:g}% left"
                for w in sample.windows
            ]
            if sample.context is not None:
                text.append(f"Context {sample.context:g}% used")
            print(" | ".join(text) or "Agent Deck")
            if not text:
                return
            payload = sample.model_dump()
        else:
            payload = _event(agent, raw) if isinstance(raw, dict) else None
        if not payload:
            return
        _post(payload, usage)
    except (OSError, ValueError, TypeError, RecursionError, http.client.HTTPException):
        return


def _post(payload, usage=False):
    home = Path(os.environ.get("AGENTDECK_HOME", Path.home() / ".agentdeck"))
    token = (home / "token").read_text(encoding="utf-8").strip()
    if not token:
        return False
    # A direct connection avoids proxy settings and never follows redirects.
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=0.5)
    try:
        conn.request(
            "POST",
            "/api/usage" if usage else "/api/events",
            json.dumps(payload).encode(),
            {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        response.close()
        return response.status == 200
    finally:
        conn.close()

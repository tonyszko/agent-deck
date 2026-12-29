"""Antigravity CLI passive hooks, statusLine and optional on-demand quota refresh."""

import http.client
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path, PureWindowsPath

from . import hooks
from .usage import Sample, Window, digest

AGENT = "antigravity"
KEY = "agent-deck-antigravity"
STATUS_CMD = "agentdeck-antigravity-usage"
EVENTS = ("PreInvocation", "Stop")


def install(uninstall=False):
    """Validate both independent configuration files before modifying either."""
    base = Path.home() / ".gemini"
    events = base / "config" / "hooks.json"
    settings = base / "antigravity-cli" / "settings.json"
    original, data = hooks._read(events)
    previous, conf = hooks._read(settings)
    if not isinstance(data, dict) or not isinstance(conf, dict):
        raise TypeError("Expected Antigravity configuration objects")
    before = json.dumps(data, allow_nan=False)
    old = json.dumps(conf, allow_nan=False)
    if KEY in data:
        entry = data[KEY]
        if not (
            isinstance(entry, dict)
            and set(entry) == set(EVENTS)
            and all(
                isinstance(entry[k], list)
                and len(entry[k]) == 1
                and isinstance(entry[k][0], dict)
                and str(entry[k][0].get("command")).endswith(" hook antigravity")
                for k in EVENTS
            )
        ):
            raise ValueError(f"Existing custom hook named {KEY} in {events}")
        del data[KEY]
    current = conf.get("statusLine")
    if isinstance(current, dict) and str(current.get("command")).endswith(
        " " + STATUS_CMD
    ):
        conf.pop("statusLine")
    if not uninstall:
        command = hooks._handler(AGENT)["command"]
        data[KEY] = {
            k: [{"type": "command", "command": command, "timeout": 3}] for k in EVENTS
        }
        if "statusLine" not in conf:
            conf["statusLine"] = {
                "type": "command",
                "command": command.removesuffix("hook antigravity") + STATUS_CMD,
                "stack_with_default": True,
            }
        else:
            print(
                "Kept custom Antigravity statusLine. Forward its JSON to "
                "agentdeck agentdeck-antigravity-usage for usage and approval alerts.",
                file=sys.stderr,
            )
    if json.dumps(data) != before:
        hooks._write(events, original, data)
    if json.dumps(conf) != old:
        hooks._write(settings, previous, conf)
    return events


def _session(raw):
    value = (
        raw.get("conversation_id") or raw.get("session_id") or raw.get("conversationId")
    )
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:-]{1,200}", value):
        return value


def event(raw, statusline):
    session = _session(raw)
    if not session:
        return None
    pid = hooks._agent_pid("agy")
    if statusline:
        state = raw.get("agent_state")
        # Idle is also emitted after Stop and on redraw. It must not clear Review.
        status = {
            "working": "working",
            "tool_use": "working",
            "reviewing": "working",
            "authenticating": "input",
            "error": "error",
        }.get(state)
        if raw.get("tool_confirmation_pending") is True:
            status = "approval"
    else:
        if raw.get("rootConversationId", session) != session:
            return None
        # The global hooks file also applies to the IDE and standalone app.
        transcript = raw.get("transcriptPath")
        if not pid and (
            not transcript or "antigravity-cli" not in PureWindowsPath(transcript).parts
        ):
            return None
        name = raw.get("hookEventName")
        if name == "PreInvocation":
            status = "working"
        elif name == "Stop":
            reason = raw.get("terminationReason")
            if reason == "USER_CANCELED":
                status = "idle"
            elif reason in ("ERROR", "MAX_TOKEN_BUDGET_EXCEEDED") or raw.get("error"):
                status = "error"
            else:
                status = "working" if raw.get("fullyIdle") is False else "review"
        else:
            return None
    if not status:
        return None
    title = PureWindowsPath(raw.get("cwd") or "").name or "Antigravity"
    item = {"agent": AGENT, "id": session, "title": title[:100], "status": status}
    if statusline:
        item["statusline"] = True
    if pid:
        item["pid"] = pid
    return item


def _window(name, row, now):
    if not isinstance(row, dict) or row.get("disabled") or not isinstance(name, str):
        return None
    # Do not combine other providers' pools or treat absolute counts as percentages.
    bucket = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-")
    if re.fullmatch(r"gemini-(weekly|week|7-?days?|7d)", bucket):
        duration = 10080
    elif re.fullmatch(r"gemini-(five|5)-?h(ours?)?", bucket):
        duration = 300
    else:
        return None
    fraction = row.get("remaining_fraction", row.get("remainingFraction"))
    if type(fraction) not in (int, float) or not 0 <= fraction <= 1:
        return None
    reset = row.get("reset_time", row.get("resetTime"))
    if isinstance(reset, str):
        timestamp = datetime.fromisoformat(reset)
        if timestamp.tzinfo is None:
            return None
        reset = int(timestamp.timestamp())
    if reset is None:
        seconds = row.get("reset_in_seconds", row.get("resetInSeconds"))
        if type(seconds) in (float, int):
            reset = int(now + seconds)
    if type(reset) is not int or reset <= now:
        return None
    return Window(minutes=duration, reset=reset, used=round((1 - fraction) * 100, 4))


def sample(raw, now):
    windows = {}
    quotas = raw.get("quota") or raw.get("quotas") or raw.get("buckets") or {}
    # agy 1.6.5 returns a command envelope. The top-level "usage" is
    # token accounting for the command, not the subscription allowance.
    command = raw.get("command")
    if not quotas and isinstance(command, dict):
        data = command.get("data")
        groups = data.get("groups") if isinstance(data, dict) else None
        if isinstance(groups, list):
            quotas = [
                bucket
                for group in groups
                if isinstance(group, dict) and isinstance(group.get("buckets"), list)
                for bucket in group["buckets"]
            ]
    if isinstance(quotas, list):
        rows = (
            (r.get("id") or r.get("bucket_id") or r.get("bucketId"), r)
            for r in quotas
            if isinstance(r, dict)
        )
    else:
        rows = quotas.items() if isinstance(quotas, dict) else ()
    for name, row in rows:
        try:
            if w := _window(name, row, now):
                windows[w.minutes] = w
        except (ValueError, OverflowError, OSError):
            continue
    session = _session(raw)
    info = raw.get("context_window")
    size = percentage = None
    if session and isinstance(info, dict):
        size = info.get("context_window_size")
        percentage = info.get("used_percentage")
        if type(size) is not int or not 0 < size <= 1_000_000_000:
            size = None
        if type(percentage) not in (int, float) or not 0 <= percentage <= 100:
            percentage = None
    return Sample(
        agent=AGENT,
        ref=digest(AGENT + ":" + (session or "")),
        at=now,
        size=size,
        context=percentage,
        windows=list(windows.values()),
    )


def receive(statusline):
    # No decisions or edits to Antigravity's tool calls, even with no local server.
    if not statusline:
        print("{}")
    try:
        stream = getattr(sys.stdin, "buffer", sys.stdin)
        raw = json.loads(stream.read(8 * 1024 * 1024))
        if not isinstance(raw, dict):
            return
        if payload := event(raw, statusline):
            hooks._post(payload)
        if statusline:
            reading = sample(raw, time.time())
            if reading.windows or reading.context is not None:
                hooks._post(reading.model_dump(), usage=True)
    except (
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
        http.client.HTTPException,
    ):
        return


def refresh():
    # Resolve an installed binary only, never a project-local agy.exe from CWD.
    exe = "agy.exe" if os.name == "nt" else "agy"
    search = os.get_exec_path()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        search.append(str(Path(os.environ["LOCALAPPDATA"]) / "agy" / "bin"))
    elif os.name != "nt":
        search.append(str(Path.home() / ".local" / "bin"))
    binary = next(
        (
            p / exe
            for part in search
            if (p := Path(part)).is_absolute()
            and (p / exe).is_file()
            and os.access(p / exe, os.X_OK)
        ),
        None,
    )
    if not binary:
        raise ValueError("Install Antigravity CLI and add agy to PATH")
    try:
        run = subprocess.run(
            [binary, "usage", "--json"],
            timeout=20,
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        data = json.loads(run.stdout)
        if isinstance(data, list):
            data = {"buckets": data}
        if not isinstance(data, dict):
            raise TypeError("Unknown format")
        reading = sample(data, time.time())
    except (subprocess.SubprocessError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError(
            "Could not read agy usage --json. Check Google sign-in and CLI version."
        ) from exc
    if not reading.windows:
        raise ValueError(
            "No supported Gemini percentage windows. Check /usage or use statusLine."
        )
    if not hooks._post(reading.model_dump(), usage=True):
        raise ValueError("Check Agent Deck server")
    return f"Submitted {len(reading.windows)} Gemini quota windows"

"""Run against a packaged server on a free loopback port using a disposable profile."""

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4


def append(path, kind):
    with path.open("a") as f:
        f.write(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "type": "event_msg",
                    "payload": {"type": kind},
                }
            )
            + "\n"
        )


def begin(home):
    tid = str(uuid4())
    path = home / "sessions" / f"rollout-{tid}.jsonl"
    path.write_text(
        json.dumps(
            {
                "type": "session_meta",
                "payload": {
                    "id": tid,
                    "source": "vscode",
                    "originator": "Codex Desktop",
                    "cwd": "/example",
                },
            }
        )
        + "\n"
    )
    append(path, "task_started")
    return path


def check(home, expected):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            token = (home / "token").read_text().strip()
            req = Request(
                "http://127.0.0.1:8765/api/state",
                headers={"Authorization": "Bearer " + token},
            )
            with urlopen(req, timeout=2) as res:
                states = [x["status"] for x in json.load(res)["sessions"]]
            if states == expected:
                print(states)
                return
        except OSError:
            pass
        time.sleep(0.25)
    raise AssertionError(expected)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    (home / "sessions").mkdir()
    first = begin(home)
    proc = subprocess.Popen(
        [sys.argv[1], "serve", "--virtual"],
        env={**os.environ, "CODEX_HOME": tmp, "AGENTDECK_HOME": tmp},
    )
    try:
        check(home, ["working"])
        second = begin(home)
        check(home, ["working", "working"])
        append(first, "task_complete")
        append(second, "turn_aborted")
        check(home, ["review", "idle"])
    finally:
        proc.terminate()
        proc.wait(timeout=10)

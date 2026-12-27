"""Read local Codex Desktop metadata without changing Codex files."""

import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from .core import Event
from .usage import read_codex

LOG = logging.getLogger(__name__)
PHASES = {
    "task_started": "working",
    "task_complete": "review",
    "turn_aborted": "idle",
    "task_failed": "error",
    "request_user_input": "input",
    "exec_approval_request": "approval",
    "apply_patch_approval_request": "approval",
}
ACTIVE = {"working", "input", "approval"}
STALE = 3600
HEADER = re.compile(
    rb'^\{"timestamp":"([^"]+)","type":"event_msg","payload":\{"type":"([^"]+)"'
)


def catalog(home):
    paths = [p for p in home.glob("state_*.sqlite") if p.stem[6:].isdigit()]
    if not paths:
        return None
    path = max(paths, key=lambda p: int(p.stem[6:]))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)
    try:
        cols = {x[1] for x in db.execute("pragma table_info(threads)")}
        origin = "originator" if "originator" in cols else "NULL"
        rows = db.execute(f"""SELECT id,rollout_path,cwd,updated_at,archived,{origin}
            FROM threads WHERE source IN ('vscode','cli') ORDER BY updated_at DESC""").fetchall()
    finally:
        db.close()
    sessions = {}
    base = (home / "sessions").resolve()
    for tid, raw, cwd, updated, archived, client in rows:
        if client not in ("Codex Desktop", "codex_cli_rs", "codex_cli", None, ""):
            continue
        try:
            if str(UUID(tid)) != tid:
                continue
            path = Path((raw or "").removeprefix("\\\\?\\"))
            if (
                path.name.endswith(tid + ".jsonl")
                and path.is_relative_to(base)
                and path.resolve().is_relative_to(base)
            ):
                sessions[tid] = (path, cwd, updated, archived)
            else:
                sessions[tid] = (None, cwd, updated, archived)
        except (ValueError, TypeError, OSError):
            continue
    return sessions


def from_files(home):
    rows = {}
    for path in (home / "sessions").rglob("rollout-*.jsonl"):
        try:
            if not path.resolve().is_relative_to((home / "sessions").resolve()):
                continue
            with path.open("rb") as f:
                header = json.loads(f.readline(2**20))
            data = header["payload"]
            if (
                header["type"] != "session_meta"
                or data.get("source") not in ("vscode", "cli")
                or data.get("originator")
                not in (None, "Codex Desktop", "codex_cli_rs", "codex_cli")
            ):
                continue
            tid = str(UUID(data["id"]))
            rows[tid] = (path, data.get("cwd"), path.stat().st_mtime, False)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return rows


def last_phase(path, offset, previous):
    # Scan backwards in blocks. Ignore partial writes and skip huge tool payloads.
    with path.open("rb") as f:
        end = f.seek(0, 2)
        if end < offset:
            offset, previous = 0, None
        tail = b""
        pos = end
        complete = None
        while pos > offset:
            start = max(offset, pos - 65536)
            f.seek(start)
            block = f.read(pos - start)
            if complete is None:
                if b"\n" not in block:
                    pos = start
                    continue
                complete = start + block.rfind(b"\n") + 1
                block = block[: complete - start]
            parts = (block + tail).split(b"\n")
            tail = parts[0][:65536]
            for line in reversed(parts[1:] if start > offset else parts):
                if not line.startswith(b"{") or b"event_msg" not in line[:150]:
                    continue
                try:
                    match = HEADER.match(line)
                    if match:
                        timestamp, kind = (x.decode() for x in match.groups())
                    else:
                        e = json.loads(line)
                        if e["type"] != "event_msg":
                            continue
                        timestamp, kind = e["timestamp"], e["payload"]["type"]
                    status = PHASES.get(kind)
                    if status:
                        stamp = datetime.fromisoformat(timestamp).timestamp()
                        return complete or offset, (status, stamp)
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
            pos = start
        return complete or offset, previous


class Discovery:
    def __init__(self, deck, home=None):
        self.home = home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        self.deck = deck
        self.cache = {}
        self.usage_offsets = {}
        self.sent = {}
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=self.run, daemon=True, name="codex-desktop"
        )

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join()

    def run(self):
        failed = False
        while not self.stop_event.is_set():
            try:
                self.scan()
                failed = False
            except Exception:
                if not failed:
                    LOG.exception("Codex discovery temporarily unavailable")
                failed = True
            self.stop_event.wait(2)

    def scan(self):
        with self.deck.lock:
            if not any(
                a.id == "codex" and a.enabled for a in self.deck.settings.agents
            ):
                self.sent.clear()
                return
        try:
            rows = catalog(self.home)
        except sqlite3.Error:
            rows = None
        if rows is None:
            rows = from_files(self.home)
        events = []
        if self.deck.usage.rescan:
            self.cache.clear()
            self.usage_offsets.clear()
            self.deck.usage.rescan = False
        for tid, (path, cwd, updated, archived) in rows.items():
            if self.stop_event.is_set():
                return
            if archived:
                self.deck.archive("codex:" + tid)
                self.sent.pop(tid, None)
                self.cache.pop(tid, None)
                continue
            phase = None
            if path:
                try:
                    info = path.stat()
                    signature = (path, info.st_ino, info.st_mtime_ns, info.st_size)
                    old, offset, phase = self.cache.get(tid, (None, 0, None))
                    if signature != old:
                        if old and (old[:2] != signature[:2] or info.st_size <= old[3]):
                            offset, phase = 0, None
                        offset, phase = last_phase(path, offset, phase)
                        cursor = (
                            self.usage_offsets.get(tid, 0)
                            if old
                            and old[:2] == signature[:2]
                            and info.st_size > old[3]
                            else 0
                        )
                        cursor, readings = read_codex(path, tid, cursor)
                        self.usage_offsets[tid] = cursor
                        for sample in readings:
                            self.deck.usage.record(sample)
                        self.cache[tid] = (signature, offset, phase)
                    if (
                        phase
                        and phase[0] in ACTIVE
                        and time.time() - max(phase[1], info.st_mtime) > STALE
                    ):
                        phase = ("unknown", phase[1])
                except OSError:
                    phase = None
            status, stamp = phase or ("unknown", float(updated or 0))
            if self.sent.get(tid) == (status, stamp):
                continue
            project = Path(cwd or "").name or "Codex"
            event = Event(
                agent="codex",
                id=tid,
                title=f"{project[:60]} · {tid[-5:]}",
                status=status,
                detail="Codex Desktop",
            )
            events.append((event, stamp))
        for event, stamp in sorted(
            events, key=lambda pair: (pair[0].status not in ACTIVE, -pair[1])
        ):
            self.deck.event(event, observed=stamp)
            self.sent[event.id] = (event.status, stamp)

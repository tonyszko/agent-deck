import json
import secrets
import sqlite3
import time
from pathlib import Path
from threading import RLock
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from .usage import Monitor, Provider

GOOGLE_AGENTS = {"antigravity": "Antigravity CLI", "gemini-web": "Gemini Web"}

Status = Literal[
    "working", "approval", "input", "review", "error", "idle", "unknown", "offline"
]
ATTENTION = {"approval", "input", "error"}
ON_DECK = ATTENTION | {"working", "review"}


class Agent(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,48}$")
    name: str = Field(min_length=1, max_length=64)
    enabled: bool = True


class Settings(BaseModel):
    accounts: dict[Provider, str] = {}
    meters: list[Provider] = Field(
        default=["codex", "claude"], min_length=2, max_length=2
    )
    brightness: int = Field(default=70, ge=0, le=100)
    agents: list[Agent] = [
        Agent(id=k, name=v)
        for k, v in [
            ("codex", "Codex"),
            ("claude", "Claude Code"),
            ("chatgpt", "ChatGPT"),
            *GOOGLE_AGENTS.items(),
        ]
    ]

    @model_validator(mode="after")
    def unique(self):
        import re

        if any(
            not re.fullmatch(r"[a-zA-Z0-9_-]{0,24}", v) for v in self.accounts.values()
        ):
            raise ValueError("Invalid account alias")
        if len({a.id for a in self.agents}) != len(self.agents):
            raise ValueError("Duplicate agent ID")
        if self.meters[0] == self.meters[1]:
            raise ValueError("Duplicate usage shortcut")
        return self


class Event(BaseModel):
    statusline: bool = Field(default=False, exclude=True)
    id: str = Field(min_length=1, max_length=200)
    agent: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,48}$")
    title: str = Field(min_length=1, max_length=100)
    status: Status
    pid: int | None = Field(default=None, gt=0, le=4294967295)
    detail: str = Field(default="", max_length=160)
    url: str | None = Field(
        default=None,
        pattern=r"^https://[a-zA-Z0-9.-]+(:[0-9]+)?(/[^\s\\]*)?$",
        max_length=1024,
    )


def examples():
    return [
        {
            "id": f"demo-{i}",
            "agent": a,
            "title": t,
            "status": s,
            "detail": d,
            "updated": time.time() - i * 65,
        }
        for i, (a, t, s, d) in enumerate(
            [
                ("codex", "Agent Deck", "working", "Running tests"),
                ("claude", "API backend", "approval", "Permission requested"),
                ("chatgpt", "Research", "review", "Response ready"),
                ("codex", "Website", "working", "Editing files"),
                ("claude", "Terraform", "error", "Build failed"),
                ("chatgpt", "Roadmap", "input", "Waiting for input"),
            ]
        )
    ]


class Deck:
    def __init__(self, home: Path):
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = RLock()
        token = home / "token"
        if not token.exists():
            token.touch(mode=0o600, exist_ok=False)
            token.write_text(secrets.token_urlsafe(32))
        self.token = token.read_text().strip()
        if len(self.token) < 32:
            raise ValueError("Invalid Agent Deck token")
        self.config = home / "config.yaml"
        if self.config.exists():
            config = yaml.safe_load(self.config.read_text("utf8"))
            self.settings = Settings.model_validate(config)
            # Profiles created before 0.8.2 lack both Google adapters.
            if "meters" not in config:
                existing = {a.id for a in self.settings.agents}
                self.settings.agents.extend(
                    Agent(id=k, name=v)
                    for k, v in GOOGLE_AGENTS.items()
                    if k not in existing
                )
        else:
            self.save(Settings())
        self.db = sqlite3.connect(home / "deck.sqlite", check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, slot INTEGER, data TEXT);
        CREATE TABLE IF NOT EXISTS history(data TEXT);
        CREATE TABLE IF NOT EXISTS dismissed(id TEXT PRIMARY KEY, at REAL);
        """)
        self.page = 0
        self.filter = "all"
        self.demo = False
        self.hardware = None
        self.usage = Monitor(self)
        self.mesh = None
        self.samples = examples()
        self.slots = {
            slot: json.loads(data)
            for slot, data in self.db.execute("SELECT slot,data FROM sessions")
        }
        # Never claim an interrupted task is still running after a restart.
        for item in self.slots.values():
            if item["status"] in ("working", "approval", "input"):
                item.update(status="unknown", detail="Awaiting next event")
        self.history = [
            json.loads(r[0])
            for r in self.db.execute(
                "SELECT data FROM history ORDER BY rowid DESC LIMIT 100"
            )
        ]

    def save(self, settings):
        temp = self.config.with_suffix(".tmp")
        temp.write_text(
            yaml.safe_dump(settings.model_dump(), allow_unicode=True, sort_keys=False),
            "utf8",
        )
        temp.replace(self.config)
        self.settings = settings

    def configure(self, changes):
        with self.lock:
            demo = changes.pop("demo", self.demo)
            self.save(Settings.model_validate(self.settings.model_dump() | changes))
            if demo != self.demo:
                self.demo = demo
                self.samples = examples()
                self.page, self.filter = 0, "all"

    def event(self, e: Event, observed=None):
        with self.lock:
            agent = next((a for a in self.settings.agents if a.id == e.agent), None)
            if agent and not agent.enabled:
                return False
            if not agent:
                self.save(
                    Settings(
                        accounts=self.settings.accounts,
                        meters=self.settings.meters,
                        agents=self.settings.agents + [Agent(id=e.agent, name=e.agent)],
                        brightness=self.settings.brightness,
                    )
                )
            item = e.model_dump()
            item.update(
                id=f"{e.agent}:{e.id}",
                updated=time.time() if observed is None else observed,
            )
            if (
                observed is not None
                and self.db.execute(
                    "SELECT 1 FROM dismissed WHERE id=? AND at>=?",
                    (item["id"], observed),
                ).fetchone()
            ):
                return False
            slot = next(
                (i for i, v in self.slots.items() if v["id"] == item["id"]), None
            )
            if slot is None:
                slot = next(
                    i for i in range(len(self.slots) + 1) if i not in self.slots
                )
            old = self.slots.get(slot, {})
            # Antigravity can finish a status-line redraw after the Stop hook.
            # Only a new invocation may reopen the completed turn. The usage
            # sample is handled separately, even when this event is ignored.
            if (
                e.agent == "antigravity"
                and e.statusline
                and old.get("status") in ("review", "reviewed", "error", "idle")
            ):
                return True
            if old.get("status") == "reviewed":
                # Discovery replays the last completed turn on restart. Hooks can
                # also deliver duplicate Stop events without a turn timestamp.
                if observed is not None and observed <= old["updated"]:
                    return True
                if observed is None and e.status == "review":
                    return True
            if observed is not None:
                # Keep newer hook decisions (especially pending permission requests).
                if (
                    old.get("status") not in (None, "unknown")
                    and old.get("updated", 0) > observed
                    and old.get("detail") != "Codex Desktop"
                ):
                    return False
                if (
                    e.status == "unknown"
                    and old.get("detail") != "Codex Desktop"
                    and old.get("status") not in (None, "unknown")
                ):
                    return False
                if (
                    old.get("detail") == "Codex Desktop"
                    and old.get("updated") == observed
                    and old.get("status") == e.status
                ):
                    return True
            elif old.get("detail") == "Codex Desktop":
                item["title"] = old["title"]
            for k in ("url", "pid"):
                if not item[k]:
                    item[k] = old.get(k)
            record = {k: item[k] for k in ("agent", "title", "updated", "status")}
            changed = old.get("status") != e.status
            with self.db:
                self.db.execute("DELETE FROM dismissed WHERE id=?", (item["id"],))
                if (
                    slot >= 10
                    and e.status in ("working", "approval", "input")
                    and old.get("status") != e.status
                ):
                    candidates = [
                        i
                        for i in self.slots
                        if i < 10
                        and self.slots[i]["status"]
                        in ("unknown", "idle", "offline", "review", "reviewed")
                    ]
                    if candidates:
                        target = min(candidates, key=lambda i: self.slots[i]["updated"])
                        displaced = self.slots[target]
                        self.db.execute(
                            "UPDATE sessions SET slot=? WHERE id=?",
                            (slot, displaced["id"]),
                        )
                        self.slots[slot] = displaced
                        slot = target
                self.db.execute(
                    "INSERT OR REPLACE INTO sessions VALUES(?,?,?)",
                    (item["id"], slot, json.dumps(item)),
                )
                if changed:
                    self._write_history(record)
            if changed:
                self.history = ([record] + self.history)[:100]
            self.slots[slot] = item
            return True

    def _write_history(self, record):
        self.db.execute("INSERT INTO history VALUES(?)", (json.dumps(record),))
        self.db.execute(
            "DELETE FROM history WHERE rowid <= (SELECT max(rowid)-100 FROM history)"
        )

    def archive(self, identity):
        with self.lock:
            if any(x["id"] == identity for x in self.slots.values()):
                self._remove(identity)

    def _remove(self, identity):
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE id=?", (identity,))
        self.slots = {i: x for i, x in self.slots.items() if x["id"] != identity}

    def dismiss(self, identity):
        with self.lock:
            if self.demo:
                self.samples = [x for x in self.samples if x and x["id"] != identity]
                return
            if identity.startswith("@") and self.mesh:
                for item in self.slots.values():
                    if item["id"] == identity:
                        self.mesh.hidden[(item["peer"], item["ref"])] = item["updated"]
            if identity.startswith("codex:"):
                with self.db:
                    self.db.execute(
                        "INSERT OR REPLACE INTO dismissed VALUES(?,?)",
                        (identity, time.time()),
                    )
            self._remove(identity)

    def _layout(self, slots):
        """Map visible key positions to storage slots, including drag targets."""
        enabled = {a.id for a in self.settings.agents if a.enabled}
        configured = {a.id for a in self.settings.agents}
        enabled.update(
            x["agent"]
            for x in slots.values()
            if x.get("peer") and x["agent"] not in configured
        )
        items = [slots[i] for i in sorted(slots) if slots[i]["agent"] in enabled]
        visible = {
            i
            for i, item in slots.items()
            if item["agent"] in enabled and item["status"] in ON_DECK
        }
        capacity = max(1, (len(visible) + 9) // 10) * 10
        # Preserve intentional empty positions without creating extra pages.
        gaps = capacity - len(visible)
        positions = []
        for i in range(max(slots, default=-1) + 1):
            if i not in slots and gaps:
                positions.append(i)
                gaps -= 1
            elif i in visible:
                positions.append(i)
        start = max(slots, default=-1) + 1
        positions.extend(range(start, start + gaps))
        return items, positions

    def swap(self, a, b):
        with self.lock:
            if self.usage.view:
                raise ValueError("Leave Usage Monitor before rearranging")
            if self.filter != "all":
                raise ValueError("Clear filters before rearranging")
            if self.demo:
                slots = {i: x for i, x in enumerate(self.samples) if x}
            else:
                slots = self.slots.copy()
            _, positions = self._layout(slots)
            self.page = min(self.page, len(positions) // 10 - 1)
            a = positions[10 * self.page + a]
            b = positions[10 * self.page + b]
            left, right = slots.pop(a, None), slots.pop(b, None)
            if left:
                slots[b] = left
            if right:
                slots[a] = right
            if self.demo:
                self.samples = [slots.get(i) for i in range(max(slots, default=-1) + 1)]
            else:
                with self.db:
                    for i in (a, b):
                        if i in slots:
                            self.db.execute(
                                "UPDATE sessions SET slot=? WHERE id=?",
                                (i, slots[i]["id"]),
                            )
                self.slots = slots

    def snapshot(self):
        with self.lock:
            slots = (
                {i: x for i, x in enumerate(self.samples) if x}
                if self.demo
                else self.slots
            )
            network = (
                self.mesh.describe()
                if self.mesh
                else {"local": "", "status": "Local only", "peers": []}
            )
            if network["local"] and not self.demo:
                slots = {
                    i: x if x.get("peer") else x | {"device": network["local"]}
                    for i, x in slots.items()
                }
            slots = {i: dict(x) for i, x in slots.items()}
            items, positions = self._layout(slots)
            profiles = self.usage.snapshot(items, network)
            slots = {key: slots[i] for key, i in enumerate(positions) if i in slots}
            groups = {
                "attention": [x for x in items if x["status"] in ATTENTION],
                "review": [x for x in items if x["status"] == "review"],
            }
            if self.filter != "all":
                slots = dict(enumerate(groups[self.filter]))
            pages = max(slots, default=0) // 10 + 1
            self.page = min(self.page, pages - 1)
            empty = {
                "kind": "empty",
                "title": "",
                "agent": "",
                "status": "offline",
                "id": "",
            }
            keys = [
                empty | (dict(kind="session", **slots[i]) if i in slots else {})
                for i in range(self.page * 10, self.page * 10 + 10)
            ]
            for k in ("prev", "attention", "review", "settings", "next"):
                keys.append(
                    empty
                    | {
                        "kind": k,
                        "title": k.title(),
                        "detail": str(len(groups.get(k, []))),
                        "count": len(groups.get(k, [])),
                        "active": self.filter == k,
                    }
                )
            self.usage.layout(keys, items, profiles, pages)
            return self.settings.model_dump() | {
                "usage": profiles,
                "usageView": self.usage.view,
                "keys": keys,
                "sessions": items,
                "network": network,
                "page": self.page + 1,
                "pages": pages,
                "filter": self.filter,
                "demo": self.demo,
                "activity": items if self.demo else self.history,
                "hardware": self.hardware.status if self.hardware else "Simulator",
            }

    def _mark_reviewed(self, key, source=False):
        stamp = max(time.time(), key["updated"])
        if key.get("peer"):
            self.mesh.pending[(key["peer"], key["ref"])] = key["updated"]
            slot = next(i for i, v in self.slots.items() if v["id"] == key["id"])
            self.slots[slot] = self.slots[slot] | {"status": "reviewed"}
        elif self.demo and not source:
            for sample in self.samples:
                if sample and sample["id"] == key["id"]:
                    sample.update(status="reviewed", updated=stamp)
                    break
        else:
            slot = next(i for i, item in self.slots.items() if item["id"] == key["id"])
            item = self.slots[slot] | {"status": "reviewed", "updated": stamp}
            record = {k: item[k] for k in ("agent", "title", "updated", "status")}
            with self.db:
                self.db.execute(
                    "UPDATE sessions SET data=? WHERE id=?",
                    (json.dumps(item), item["id"]),
                )
                self._write_history(record)
            self.slots[slot] = item
            self.history = ([record] + self.history)[:100]
        if self.filter == "review" and not self.snapshot()["keys"][12]["count"]:
            self.filter, self.page = "all", 0
        return "Marked as reviewed"

    def press(self, index, long=False, expected=None):
        from .focus import activate

        with self.lock:
            state = self.snapshot()
            key = state["keys"][index]
            if expected is not None and any(
                key.get(k) != expected.get(k) for k in ("id", "status", "updated")
            ):
                return "Key changed, try again"
            kind = key["kind"]
            if kind == "meter":
                if key["action"] == "panel":
                    import webbrowser

                    webbrowser.open("http://127.0.0.1:8765/#usage")
                    return "Usage panel"
                if key["action"] == "setup":
                    import webbrowser

                    webbrowser.open("http://127.0.0.1:8765/#settings")
                    return "Opened settings"
                return self.usage.press(key["action"])
            if kind == "settings" and long:
                return self.usage.press("codex")
            if kind in ("prev", "next"):
                self.page = (self.page + (1 if kind == "next" else -1)) % state["pages"]
                return f"Page {self.page + 1}"
            if kind in ("attention", "review"):
                self.filter = "all" if self.filter == kind else kind
                self.page = 0
                return self.filter.title()
            if kind == "empty":
                return "Free key"
            if long and kind == "session" and key["status"] == "review":
                return self._mark_reviewed(key)
            if self.demo and kind == "session" and not long:
                return "Demo session"
        return activate(key, long or bool(key.get("peer")))

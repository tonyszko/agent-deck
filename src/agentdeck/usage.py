"""Provider telemetry. Never collect prompts, credentials or provider account IDs."""

import hashlib
import json
import math
import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Provider = Literal["codex", "claude", "antigravity", "gemini-web"]
PROVIDERS = ("codex", "claude", "antigravity", "gemini-web")
LABELS = dict(zip(PROVIDERS, ("Codex", "Claude", "AGY", "Gemini")))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Window(Strict):
    minutes: Literal[300, 10080]
    used: FiniteFloat = Field(ge=0, le=100)
    reset: int = Field(gt=0, lt=253402300800)


class Sample(Strict):
    agent: Provider
    ref: str = Field(pattern="^[0-9a-f]{64}$")
    at: FiniteFloat = Field(gt=0, lt=253402300800)
    context: FiniteFloat | None = Field(default=None, ge=0, le=100)
    size: int | None = Field(default=None, gt=0, le=1000000000)
    windows: list[Window] = Field(default_factory=list, max_length=2)
    account: str = Field(default="", pattern="^[a-zA-Z0-9_-]{0,24}$")


def digest(identity):
    return hashlib.sha256(identity.encode()).hexdigest()


def extract(agent, session, data, at):
    codex = agent == "codex"
    rates = data.get("rate_limits") or {}
    windows = []
    if codex and rates.get("limit_id") not in (None, "codex"):
        rates = {}
    for name, length in (
        (("primary", 300), ("secondary", 10080))
        if codex
        else (("five_hour", 300), ("seven_day", 10080))
    ):
        w = rates.get(name) or {}
        try:
            windows.append(
                Window(
                    minutes=w.get("window_minutes", length),
                    used=w["used_percent" if codex else "used_percentage"],
                    reset=w["resets_at"],
                )
            )
        except (KeyError, ValueError, TypeError):
            pass
    if codex:
        info = data.get("info") or {}
        size = info.get("model_context_window")
        tokens = (info.get("last_token_usage") or {}).get("total_tokens")
        context = (
            round(min(100, 100 * tokens / size), 2)
            if size and tokens is not None
            else None
        )
    else:
        info = data.get("context_window") or {}
        size = info.get("context_window_size")
        context = info.get("used_percentage")
    return Sample(
        agent=agent,
        ref=digest(agent + ":" + session),
        at=at,
        context=context,
        size=size,
        windows=windows,
    )


def read_codex(path, tid, offset):
    # Seek backwards to the most recent complete metric in the appended portion.
    with path.open("rb") as f:
        end = f.seek(0, 2)
        if offset > end:
            offset = 0
        pos = end
        tail = b""
        boundary = None
        samples = []
        has_context = False
        has_windows = False
        while pos > offset:
            start = max(offset, pos - 65536)
            f.seek(start)
            buf = f.read(pos - start)
            if boundary is None:
                cut = buf.rfind(b"\n")
                if cut < 0:
                    pos = start
                    continue
                boundary = start + cut + 1
                buf = buf[: cut + 1]
            lines = (buf + tail).split(b"\n")
            tail = lines[0][:65536]
            for line in reversed(lines[1:] if start > offset else lines):
                if b'"token_count"' not in line[:200]:
                    continue
                try:
                    e = json.loads(line)
                    if (
                        e["type"] != "event_msg"
                        or e["payload"]["type"] != "token_count"
                    ):
                        continue
                    current = extract(
                        "codex",
                        tid,
                        e["payload"],
                        datetime.fromisoformat(e["timestamp"]).timestamp(),
                    )
                    if current.context is None and not current.windows:
                        continue
                    if not has_context or current.windows:
                        samples.append(current)
                    has_context |= current.context is not None
                    has_windows |= bool(current.windows)
                    if (
                        has_context
                        and has_windows
                        and (len(samples) >= 100 or end - start >= 2**21)
                    ):
                        return boundary, samples[::-1]
                except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                    continue
            pos = start
        return boundary or offset, samples[::-1]


def tone(remaining):
    if remaining is None:
        return "muted"
    return (
        "critical"
        if remaining <= 5
        else "danger"
        if remaining <= 10
        else "warn"
        if remaining <= 25
        else "good"
    )


def countdown(reset, now):
    minutes = max(0, math.ceil((reset - now) / 60))
    return (
        f"{minutes // 1440}d {minutes % 1440 // 60}h"
        if minutes >= 1440
        else f"{minutes // 60}h {minutes % 60:02}m"
        if minutes >= 60
        else f"{minutes}m"
    )


class Monitor:
    def __init__(self, deck):
        self.deck = deck
        self.view = None
        self.page = 0
        self.account = None
        self.remote = {}
        self.rescan = False
        self.contexts = {}
        self.latest = {}
        self.history = []
        db = deck.db
        db.execute(
            "CREATE TABLE IF NOT EXISTS telemetry(ref TEXT PRIMARY KEY,data TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS quota(agent TEXT,account TEXT,minutes INTEGER,at REAL,data TEXT,PRIMARY KEY(agent,account,minutes,at))"
        )
        for (raw,) in db.execute("SELECT data FROM telemetry"):
            s = Sample.model_validate_json(raw)
            self.contexts[s.ref] = s
        for (data,) in db.execute("SELECT data FROM quota ORDER BY at DESC LIMIT 1000"):
            row = json.loads(data)
            self.latest.setdefault((row["agent"], row["account"], row["minutes"]), row)
            self.history.append(row)

    def record(self, s):
        with self.deck.lock:
            if s.at > time.time() + 300 or not any(
                a.id == s.agent and a.enabled for a in self.deck.settings.agents
            ):
                return
            account = self.deck.settings.accounts.get(s.agent, "")
            db = self.deck.db
            with db:
                if s.context is not None and (
                    s.ref not in self.contexts or self.contexts[s.ref].at < s.at
                ):
                    ctx = s.model_copy(update={"windows": [], "account": account})
                    self.contexts[s.ref] = ctx
                    db.execute(
                        "INSERT OR REPLACE INTO telemetry VALUES(?,?)",
                        (s.ref, ctx.model_dump_json()),
                    )
                for w in s.windows:
                    key = (s.agent, account, w.minutes)
                    old = self.latest.get(key)
                    if old and old["at"] >= s.at:
                        continue
                    row = w.model_dump() | {
                        "agent": s.agent,
                        "account": account,
                        "at": s.at,
                        "ref": s.ref,
                    }
                    if (
                        old
                        and (old["used"], old["reset"]) == (w.used, w.reset)
                        and s.at - old["at"] < 60
                    ):
                        continue
                    self.latest[key] = row
                    db.execute(
                        "INSERT OR REPLACE INTO quota VALUES(?,?,?,?,?)",
                        (*key, s.at, json.dumps(row)),
                    )
                    db.execute(
                        "DELETE FROM quota WHERE rowid IN (SELECT rowid FROM quota WHERE agent=? AND account=? AND minutes=? ORDER BY at DESC LIMIT -1 OFFSET 250)",
                        key,
                    )
                    self.history = sorted([row, *self.history], key=lambda x: -x["at"])[
                        :1000
                    ]

    def export(self, refs):
        samples = [s.model_dump() for ref, s in self.contexts.items() if ref in refs]
        enabled = {a.id for a in self.deck.settings.agents if a.enabled}
        for (agent, account, _), r in self.latest.items():
            if (
                agent in enabled
                and account == self.deck.settings.accounts.get(agent, "")
                and r["reset"] > time.time()
            ):
                samples.append(
                    Sample(
                        agent=agent,
                        account=account,
                        ref=r["ref"],
                        at=r["at"],
                        windows=[
                            Window(**{k: r[k] for k in ("minutes", "used", "reset")})
                        ],
                    ).model_dump()
                )
        return samples

    def snapshot(self, items, network):
        now = time.time()
        local = network["local"] or "Local"
        profiles = {}
        enabled = {a.id for a in self.deck.settings.agents if a.enabled}

        def add(agent, account, device, w, at):
            if agent not in enabled or at > now + 300:
                return
            name = account or device
            profile = profiles.setdefault(
                (agent, account or "@" + device),
                {"agent": agent, "name": name, "windows": {}},
            )
            length = w["minutes"]
            old = profile["windows"].get(length)
            if old and old["at"] >= at:
                return
            left = round(100 - w["used"], 2) if w["reset"] > now else None
            profile["windows"][length] = {
                **w,
                "at": at,
                "device": device,
                "remaining": left,
                "tone": tone(left),
                "eta": countdown(w["reset"], now) if left is not None else "Expired",
            }

        for (agent, account, _), row in self.latest.items():
            if account == self.deck.settings.accounts.get(agent, ""):
                add(
                    agent,
                    account,
                    local,
                    {k: row[k] for k in ("minutes", "used", "reset")},
                    row["at"],
                )
        contexts = {(None, k): s for k, s in self.contexts.items()}
        for node, (device, samples) in self.remote.items():
            for sample in samples:
                if sample.context is not None:
                    contexts[node, sample.ref] = sample
                for win in sample.windows:
                    add(
                        sample.agent,
                        sample.account,
                        device,
                        win.model_dump(),
                        sample.at,
                    )
        for item in items:
            ctx = contexts.get(
                (item.get("peer"), item.get("ref") or digest(item["id"]))
            )
            if ctx and ctx.agent == item["agent"]:
                item["context"] = {
                    "used": ctx.context,
                    "size": ctx.size,
                    "at": ctx.at,
                    "tone": tone(100 - ctx.context),
                }
        result = list(profiles.values())
        for p in result:
            p["windows"] = sorted(p["windows"].values(), key=lambda x: x["minutes"])
        return result

    def layout(self, keys, items, profiles, pages):
        now = time.time()

        def tile(label, value="", note="", bar=None, action="", color=None):
            return {
                "kind": "meter",
                "title": label,
                "value": value,
                "note": note,
                "bar": bar,
                "action": action,
                "tone": color or tone(bar),
                "id": "meter:" + action,
            }

        def percent(n):
            return "—" if n is None else f"{n:g}%"

        def window(agent, w, action="", summary=False):
            label = "5h" if w["minutes"] == 300 else "7d"
            left = w["remaining"]
            reset = datetime.fromtimestamp(w["reset"]).strftime(
                "%H:%M" if w["reset"] - now < 86400 else "%d %b"
            )
            return tile(
                LABELS[agent] if summary else label + " left",
                percent(left),
                label + " " + reset if summary and left is not None else w["eta"],
                left,
                action,
            )

        if not self.view:
            if pages == 1:
                for idx, agent in zip((10, 14), self.deck.settings.meters):
                    choices = [
                        w
                        for p in profiles
                        if p["agent"] == agent
                        for w in p["windows"]
                        if w["remaining"] is not None
                    ]
                    if choices:
                        w = min(choices, key=lambda w: w["remaining"])
                        keys[idx] = window(agent, w, agent, True)
                    else:
                        keys[idx] = tile(LABELS[agent], "—", "No data", action=agent)
            return
        agent = self.view
        choices = [p for p in profiles if p["agent"] == agent]
        if self.account is None:
            self.account = min(
                range(len(choices)),
                key=lambda i: min(
                    (
                        w["remaining"]
                        for w in choices[i]["windows"]
                        if w["remaining"] is not None
                    ),
                    default=101,
                ),
                default=0,
            )
        self.account %= max(1, len(choices))
        profile = (
            choices[self.account] if choices else {"name": "No data", "windows": []}
        )
        windows = {w["minutes"]: w for w in profile["windows"]}
        for i, length in enumerate((300, 10080)):
            w = windows.get(length)
            keys[i] = window(agent, w) if w else tile(("5h", "7d")[i], "—", "No data")
            keys[i + 2] = (
                tile(
                    ("5h reset", "7d reset")[i],
                    datetime.fromtimestamp(w["reset"]).strftime("%H:%M"),
                    datetime.fromtimestamp(w["reset"]).strftime("%d %b"),
                )
                if w and w["remaining"] is not None
                else tile("Reset", "—")
            )
        keys[4] = tile(
            LABELS[agent],
            profile["name"],
            f"{self.account + 1}/{len(choices)}" if choices else "Account",
            action="account",
        )
        ctxs = sorted(
            [x for x in items if x["agent"] == agent and x.get("context")],
            key=lambda x: -x["context"]["at"],
        )
        n = max(1, (len(ctxs) + 4) // 5)
        self.page %= n
        for i in range(5):
            pos = self.page * 5 + i
            if pos < len(ctxs):
                s = ctxs[pos]
                used = s["context"]["used"]
                keys[5 + i] = tile(
                    s["title"].split(" · ")[-1] if " · " in s["title"] else s["title"],
                    percent(round(used, 1)),
                    "Ctx used",
                    used,
                    color=tone(100 - used),
                )
            else:
                keys[5 + i] = tile("Context", "—", "No data") if i == 0 else tile("")
        other = PROVIDERS[(PROVIDERS.index(agent) + 1) % len(PROVIDERS)]
        keys[10:] = [
            tile("Back", "<", "Sessions", action="back"),
            tile("Context", f"{self.page + 1}/{n}", "Next", action="more"),
            tile("Switch", LABELS[other], action=other),
            tile("Usage", "Panel", action="panel"),
            tile("Refresh", "Read", "Local", action="refresh")
            if agent == "codex"
            else tile("Settings", "Open", "Panel", action="setup"),
        ]

    def press(self, action):
        if action in PROVIDERS:
            self.view = action
            self.page = 0
            self.account = None
        elif action == "back":
            self.view = None
        elif action == "more":
            self.page += 1
        elif action == "account":
            self.account = (self.account or 0) + 1
        elif action == "refresh":
            self.rescan = True
            return "Rescanning local Codex logs"
        return "Usage Monitor" if self.view else "Sessions"

"""Symmetric, one-hop Agent Deck exchange over a pinned Tailscale connection."""

import hashlib
import http.client
import ipaddress
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from .core import Status
from .usage import Sample

PORT = 8766
LIMIT = 4 * 1024 * 1024


def tailscale(*args):
    binary = shutil.which("tailscale")
    if not binary and os.name == "nt":
        binary = str(Path(os.environ["ProgramFiles"]) / "Tailscale" / "tailscale.exe")
    if not binary:
        raise OSError("Install Tailscale")
    return json.loads(
        subprocess.check_output(
            [binary, *args],
            stderr=subprocess.DEVNULL,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    )


def inventory():
    data = tailscale("status", "--json")
    if data["BackendState"] != "Running":
        raise OSError("Tailscale is not connected")
    me = data["Self"]

    def node(item):
        addr = next((x for x in item["TailscaleIPs"] if ":" not in x), None)
        if not addr or ipaddress.ip_address(addr) not in ipaddress.ip_network(
            "100.64.0.0/10"
        ):
            raise ValueError("Missing Tailscale IPv4")
        return {"id": item["ID"], "name": item["HostName"], "ip": addr}

    peers = {}
    for item in (data.get("Peer") or {}).values():
        if not me.get("UserID") or item.get("UserID") != me["UserID"]:
            continue
        try:
            peers[item["ID"]] = node(item)
        except (ValueError, KeyError):
            continue
    return node(me), peers


def pins(home):
    path = home / "peers.json"
    if not path.exists():
        return {}
    known = json.loads(path.read_text("utf8"))
    if not isinstance(known, dict) or not all(
        isinstance(v, str) for v in known.values()
    ):
        raise ValueError("Invalid peers.json")
    return known


def configure(home, cmd, name):
    known = pins(home)
    if cmd == "unpair":
        known = {
            k: v for k, v in known.items() if v.lower() != name.lower() and k != name
        }
    else:
        me, peers = inventory()
        if cmd == "devices":
            print("Local", me["name"])
            for key, peer in peers.items():
                print(peer["name"], "paired" if key in known else "available")
            return
        matches = [
            p
            for p in peers.values()
            if p["name"].lower() == name.lower() or p["id"] == name
        ]
        if len(matches) != 1:
            raise ValueError(
                "Expected one Tailscale peer with the same owner. Run agentdeck devices."
            )
        peer = matches[0]
        known[peer["id"]] = peer["name"]
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = home / "peers.tmp"
    temp.write_text(json.dumps(known, indent=2), "utf8")
    temp.replace(home / "peers.json")
    print("Paired:", ", ".join(known.values()) or "none")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Reference(Strict):
    ref: str = Field(pattern="^[0-9a-f]{64}$")
    updated: FiniteFloat = Field(ge=0, lt=253402300800)


class Tile(Reference):
    agent: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,48}$")
    title: str = Field(min_length=1, max_length=100)
    status: Status | Literal["reviewed"]


class Packet(Strict):
    google: bool = False
    usage: list[Sample] | None = Field(default=None, max_length=11000)
    version: Literal[1]
    sender: str = Field(min_length=1, max_length=100)
    sent: int
    sessions: list[Tile] = Field(max_length=10000)
    reviewed: list[Reference] = Field(max_length=10000)


def reference(item):
    return hashlib.sha256(item["id"].encode()).hexdigest()


class ExchangeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(4)
        self.authorized = None

    def log_message(self, *args):
        pass

    def do_POST(self):
        mesh = self.server.mesh
        peer = mesh.by_ip(self.client_address[0])
        if (
            not peer
            or self.path not in ("/v1/hello", "/v1/sync")
            or self.headers.get("Origin") is not None
            or self.headers.get("Content-Type") != "application/json"
            or "Transfer-Encoding" in self.headers
            or self.headers.get("Host")
            != f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"] or 0)
            if self.path == "/v1/hello":
                if n != 0 or not mesh.verify(peer, self.client_address):
                    return self.send_error(403)
                self.authorized = peer["id"]
                self.send_response(204)
                self.send_header("Agent-Deck-Node", mesh.me["id"])
                self.send_header("Agent-Deck-Usage", "1")
                self.send_header("Agent-Deck-Google", "1")
                self.end_headers()
                return
            if not 0 < n <= LIMIT:
                return self.send_error(413)
            if self.authorized != peer["id"]:
                return self.send_error(403)
            self.authorized = None
            raw = self.rfile.read(n)
            if len(raw) != n:
                return self.send_error(400)
            mesh.accept(peer, raw)
            response = mesh.packet(
                peer["id"],
                usage=self.headers.get("Agent-Deck-Usage") == "1",
                google=self.headers.get("Agent-Deck-Google") == "1",
            )
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            return self.send_error(400)
        self.send_response(200)
        self.send_header("Connection", "close")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


class Mesh:
    def __init__(self, home, deck, port=PORT):
        self.home, self.deck, self.port = home, deck, port
        self.me = {}
        self.peers = {}
        self.last = {}
        self.order = {}
        self.pending = {}
        self.hidden = {}
        self.supports_usage = set()
        self.supports_google = set()
        self.server = None
        self.status = "Local only"
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="tailscale")
        deck.mesh = self

    def by_ip(self, ip):
        return next((p for p in self.peers.values() if p["ip"] == ip), None)

    def verify(self, peer, addr):
        info = tailscale("whois", "--json", f"{addr[0]}:{addr[1]}")
        return info["Node"]["StableID"] == peer["id"]

    def describe(self):
        return {
            "local": self.me.get("name", ""),
            "status": self.status,
            "peers": [
                {
                    "name": p["name"],
                    "usage": k in self.supports_usage,
                    "googleUsage": k in self.supports_google,
                    "online": time.monotonic() - self.last.get(k, -100) < 15,
                }
                for k, p in self.peers.items()
            ],
        }

    def local(self):
        enabled = {a.id for a in self.deck.settings.agents if a.enabled}
        return {
            reference(v): v
            for v in self.deck.slots.values()
            if not v.get("peer") and v["agent"] in enabled
        }

    def packet(self, peer_id, usage=False, google=False):
        with self.deck.lock:
            if peer_id not in self.peers:
                raise ValueError("Unpaired")
            local = self.local()
            extra = {}
            if usage:
                samples = self.deck.usage.export(local)
                # Older nodes reject the entire packet on unknown sample types.
                if google:
                    extra["google"] = True
                else:
                    samples = [s for s in samples if s["agent"] in ("claude", "codex")]
                extra["usage"] = samples
            return json.dumps(
                {
                    "version": 1,
                    "sender": self.me["id"],
                    **extra,
                    "sent": time.time_ns(),
                    "sessions": [
                        {
                            "ref": ref,
                            **{
                                k: x[k] for k in ("agent", "title", "updated", "status")
                            },
                        }
                        for ref, x in local.items()
                    ],
                    "reviewed": [
                        {"ref": ref, "updated": ts}
                        for (node, ref), ts in self.pending.items()
                        if node == peer_id
                    ],
                },
                ensure_ascii=False,
            ).encode()

    def accept(self, peer, raw):
        packet = Packet.model_validate_json(raw)
        node = peer["id"]
        if packet.sender != node:
            raise ValueError("Unexpected device")
        with self.deck.lock:
            if self.peers.get(node) != peer:
                raise ValueError("Unpaired")
            now = time.monotonic()
            if now - self.last.get(node, -100) < 15 and packet.sent <= self.order.get(
                node, 0
            ):
                return
            self.last[node] = now
            self.order[node] = packet.sent
            if packet.google and packet.usage is not None:
                self.supports_google.add(node)
            else:
                self.supports_google.discard(node)
            if packet.usage is not None:
                self.supports_usage.add(node)
                self.deck.usage.remote[node] = (peer["name"], packet.usage)
            else:
                self.supports_usage.discard(node)
                self.deck.usage.remote.pop(node, None)
            local = self.local()
            for ack in packet.reviewed:
                item = local.get(ack.ref)
                if (
                    item
                    and item["status"] == "review"
                    and item["updated"] == ack.updated
                ):
                    self.deck._mark_reviewed(item, source=True)
            slots = self.deck.slots
            previous = {v["ref"]: i for i, v in slots.items() if v.get("peer") == node}
            incoming = {s.ref: s for s in packet.sessions}
            for ref in previous.keys() - incoming.keys():
                del slots[previous[ref]]
                self.pending.pop((node, ref), None)
                self.hidden.pop((node, ref), None)
            free = iter(
                i for i in range(len(slots) + len(incoming) + 1) if i not in slots
            )
            for ref, tile in incoming.items():
                key = (node, ref)
                if self.hidden.get(key) == tile.updated:
                    continue
                self.hidden.pop(key, None)
                data = tile.model_dump()
                if self.pending.get(key) == tile.updated and tile.status == "review":
                    data["status"] = "reviewed"
                else:
                    self.pending.pop(key, None)
                data.update(
                    id=f"@{node}/{ref}",
                    peer=node,
                    device=peer["name"],
                    detail="Remote session · " + peer["name"],
                )
                slot = previous[ref] if ref in previous else next(free)
                slots[slot] = data

    def expire(self):
        with self.deck.lock:
            for node in list(self.deck.usage.remote):
                if (
                    node not in self.peers
                    or time.monotonic() - self.last.get(node, -100) >= 15
                ):
                    self.deck.usage.remote.pop(node, None)
                    self.supports_usage.discard(node)
                    self.supports_google.discard(node)
            for i, item in list(self.deck.slots.items()):
                node = item.get("peer")
                if not node:
                    continue
                if node not in self.peers:
                    del self.deck.slots[i]
                elif time.monotonic() - self.last.get(node, -100) >= 15:
                    self.deck.slots[i] = item | {"status": "offline"}

    def exchange(self, peer):
        conn = http.client.HTTPConnection(
            peer["ip"], self.port, timeout=2, source_address=(self.me["ip"], 0)
        )
        try:
            # Never send metadata to an unpaired listener. Require the reciprocal
            # node check on this same TCP connection before publishing a snapshot.
            conn.request("POST", "/v1/hello", b"", {"Content-Type": "application/json"})
            hello = conn.getresponse()
            if hello.status != 204 or hello.getheader("Agent-Deck-Node") != peer["id"]:
                return
            hello.read()
            if conn.sock is None:
                return
            conn.request(
                "POST",
                "/v1/sync",
                self.packet(
                    peer["id"],
                    usage=hello.getheader("Agent-Deck-Usage") == "1",
                    google=hello.getheader("Agent-Deck-Google") == "1",
                ),
                {
                    "Content-Type": "application/json",
                    "Agent-Deck-Usage": "1",
                    "Agent-Deck-Google": "1",
                },
            )
            resp = conn.getresponse()
            if resp.status != 200:
                return
            raw = resp.read(LIMIT + 1)
            if len(raw) <= LIMIT:
                self.accept(peer, raw)
        finally:
            conn.close()

    def listen(self, addr):
        if self.server and self.server.server_address[0] != addr:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if addr and not self.server:
            server = ThreadingHTTPServer((addr, self.port), ExchangeHandler)
            server.mesh = self
            self.server = server
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def refresh(self):
        known = pins(self.home)
        me, available = inventory() if known else ({}, {})
        with self.deck.lock:
            if self.me.get("id") != me.get("id"):
                self.last.clear()
                self.order.clear()
                self.pending.clear()
            self.me = me
            self.peers = {k: v for k, v in available.items() if k in known}
            self.status = (
                "Local only"
                if not known
                else (
                    "Tailscale"
                    if len(self.peers) == len(known)
                    else "Paired device unavailable"
                )
            )
        self.listen(me["ip"] if self.peers else None)

    def run(self):
        try:
            while not self.stop_event.is_set():
                try:
                    self.refresh()
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    subprocess.SubprocessError,
                ):
                    self.status = "Check Tailscale or port 8766"
                    self.peers = {}
                    self.listen(None)
                for peer in self.peers.values():
                    if self.stop_event.is_set():
                        break
                    try:
                        self.exchange(peer)
                    except (OSError, http.client.HTTPException, ValueError, KeyError):
                        pass
                self.expire()
                self.stop_event.wait(3)
        finally:
            self.listen(None)

    def stop(self):
        self.stop_event.set()
        self.thread.join()

import asyncio
import secrets
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .core import Agent, Deck, Event
from .discovery import Discovery
from .mesh import Mesh
from .usage import Sample


class Change(BaseModel):
    accounts: dict[str, str] | None = None
    meters: list[str] | None = None
    agents: list[Agent] | None = None
    demo: bool | None = None
    brightness: int | None = Field(default=None, ge=0, le=100)


class Press(BaseModel):
    index: int = Field(ge=0, lt=15)
    long: bool = False
    expected: dict | None = None


Position = Annotated[int, Field(ge=0, lt=10)]


class Swap(BaseModel):
    a: Position
    b: Position


class Dismiss(BaseModel):
    id: str


HOSTS = {"127.0.0.1:8765", "localhost:8765"}
ORIGINS = {"http://" + host for host in HOSTS}


def create_app(home: Path, usb=True, discover=True):
    deck = Deck(home)

    @asynccontextmanager
    async def lifespan(app):
        watcher = Discovery(deck) if discover else None
        if usb:
            from .hardware import Hardware

            deck.hardware = Hardware(deck.snapshot, deck.press)
            deck.hardware.start()
        if watcher:
            watcher.start()
        mesh = Mesh(home, deck)
        mesh.thread.start()
        try:
            yield
        finally:
            mesh.stop()
            if watcher:
                watcher.stop()
            if deck.hardware:
                deck.hardware.stop()
            deck.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.deck = deck

    @app.middleware("http")
    async def guard(req: Request, call_next):
        h = req.headers
        origin = h.get("origin", "")
        if h.get("host") not in HOSTS:
            return JSONResponse({}, 403)
        if req.url.path == "/api/bootstrap":
            if h.get("sec-fetch-site") != "same-origin" or (
                origin and origin not in ORIGINS
            ):
                return JSONResponse({}, 403)
        elif req.url.path.startswith("/api/") and not secrets.compare_digest(
            h.get("authorization", "").encode(), ("Bearer " + deck.token).encode()
        ):
            return JSONResponse({}, 401)
        response = await call_next(req)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/api/bootstrap")
    def bootstrap():
        return {"token": deck.token}

    @app.get("/api/state")
    def state():
        return deck.snapshot()

    @app.get("/api/usage/history")
    def usage_history():
        with deck.lock:
            return deck.usage.history

    @app.post("/api/usage")
    def usage(sample: Sample):
        deck.usage.record(sample)
        return {"accepted": True}

    @app.post("/api/events")
    def event(data: Event):
        return {"accepted": deck.event(data)}

    @app.post("/api/press")
    def press(data: Press):
        return {"message": deck.press(data.index, data.long, data.expected)}

    @app.post("/api/settings")
    def settings(data: Change):
        try:
            deck.configure(data.model_dump(exclude_none=True))
        except ValueError:
            return JSONResponse({"detail": "Check agent IDs"}, 422)
        return deck.snapshot()

    @app.post("/api/swap")
    def swap(data: Swap):
        try:
            deck.swap(data.a, data.b)
        except ValueError as ex:
            return JSONResponse({"detail": str(ex)}, 409)
        return deck.snapshot()

    @app.post("/api/dismiss")
    def dismiss(data: Dismiss):
        deck.dismiss(data.id)
        return deck.snapshot()

    @app.websocket("/api/live")
    async def live(ws: WebSocket):
        if (
            ws.headers.get("host") not in HOSTS
            or ws.headers.get("origin") not in ORIGINS
        ):
            return await ws.close()
        await ws.accept()
        try:
            if not secrets.compare_digest(
                (await asyncio.wait_for(ws.receive_text(), 4)).encode(),
                deck.token.encode(),
            ):
                return await ws.close(code=1008)
            prev = None
            while True:
                state = deck.snapshot()
                if state != prev:
                    await ws.send_json(state)
                    prev = state
                try:
                    await asyncio.wait_for(ws.receive_text(), 0.4)
                except TimeoutError:
                    pass
        except (WebSocketDisconnect, TimeoutError):
            pass

    root = (
        Path(sys._MEIPASS)
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[2]
    )
    ui = root / "dashboard" / "dist"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True))
    return app

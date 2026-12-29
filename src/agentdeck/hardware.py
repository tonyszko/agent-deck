"""Render and drive the 15-key Elgato Stream Deck Original V2."""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from StreamDeck.Devices.StreamDeckOriginalV2 import StreamDeckOriginalV2
from StreamDeck.ImageHelpers import PILHelper
from StreamDeck.Transport.LibUSBHIDAPI import LibUSBHIDAPI
from StreamDeck.Transport.Transport import TransportError

LOG = logging.getLogger(__name__)
USB_VENDOR = 0x0FD9
USB_PRODUCT = 0x006D
KEY_COUNT = 15
KEY_SIZE = 72
LONG_PRESS_SECONDS = 0.65
RECONNECT_SECONDS = 2.0
REFRESH_SECONDS = 0.10

BACKGROUND = (8, 11, 17)
FOREGROUND = (243, 247, 252)
MUTED = (171, 186, 205)

STATUSES = {
    "working": ("WORKING", (90, 211, 255)),
    "approval": ("APPROVAL", (255, 199, 98)),
    "input": ("INPUT", (255, 152, 108)),
    "review": ("REVIEW", (193, 159, 255)),
    "error": ("ERROR", (255, 115, 131)),
    "idle": ("IDLE", (112, 221, 175)),
    "unknown": ("UNKNOWN", (156, 169, 191)),
    "offline": ("OFFLINE", (136, 150, 169)),
}
ANIMATED = frozenset({"working", "approval", "input"})
CONTROLS = {
    "prev": ("PREV", (173, 194, 221)),
    "attention": ("ATTENTION", (255, 199, 98)),
    "review": ("REVIEW", (193, 159, 255)),
    "settings": ("SETTINGS", (126, 223, 201)),
    "next": ("NEXT", (173, 194, 221)),
}

# Draw at twice the device resolution for smoother text, curves and diagonals.
SCALE = 2
Tile = Mapping[str, object]


@lru_cache(maxsize=16)
def _font(size: int, bold: bool) -> ImageFont.FreeTypeFont:
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    segoe = windows_fonts / ("segoeuib.ttf" if bold else "segoeui.ttf")
    dejavu = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for candidate in (str(segoe), dejavu):
        with suppress(OSError):
            return ImageFont.truetype(candidate, size * SCALE)
    return ImageFont.load_default(size=size * SCALE)


def _text(value: object, default: str = "") -> str:
    return " ".join(str(value).split())[:240] if value else default


def _blend(
    first: tuple[int, ...], second: tuple[int, ...], weight: float
) -> tuple[int, ...]:
    return tuple(round(a + (b - a) * weight) for a, b in zip(first, second))


def _fit(text: str, font: ImageFont.FreeTypeFont, width: int) -> str:
    if font.getlength(text) <= width * SCALE:
        return text
    while text and font.getlength(text + "…") > width * SCALE:
        text = text[:-1]
    return text.rstrip() + "…"


def _title_lines(
    title: str, font: ImageFont.FreeTypeFont, width: int
) -> tuple[str, ...]:
    if font.getlength(title) <= width * SCALE:
        return (title,)
    words = title.split()
    line = words.pop(0)
    while words and font.getlength(f"{line} {words[0]}") <= width * SCALE:
        line = f"{line} {words.pop(0)}"
    if font.getlength(line) > width * SCALE:
        split = next(
            (
                i
                for i in range(len(line), 0, -1)
                if font.getlength(line[:i]) <= width * SCALE
            ),
            1,
        )
        words.insert(0, line[split:])
        line = line[:split]
    return (line, _fit(" ".join(words), font, width))


def _points(*coords: int) -> tuple[int, ...]:
    return tuple(coord * SCALE for coord in coords)


@lru_cache(maxsize=32)
def _surface(accent: tuple[int, int, int], control: bool) -> Image.Image:
    pixels = KEY_SIZE * SCALE
    image = Image.new("RGB", (pixels, pixels), BACKGROUND)
    wash = Image.new("RGB", (pixels, pixels))
    draw = ImageDraw.Draw(wash)
    top = _blend((14, 21, 33), accent, 0.15 if control else 0.11)
    for y in range(pixels):
        draw.line((0, y, pixels, y), fill=_blend(top, BACKGROUND, y / pixels))
    mask = Image.new("L", (pixels, pixels))
    ImageDraw.Draw(mask).rounded_rectangle(
        _points(1, 1, 70, 70), radius=9 * SCALE, fill=255
    )
    image.paste(wash, (0, 0), mask)
    ImageDraw.Draw(image).rounded_rectangle(
        _points(1, 1, 70, 70),
        radius=9 * SCALE,
        outline=_blend(BACKGROUND, accent, 0.32),
    )
    return image


def _control_icon(draw: ImageDraw.ImageDraw, kind: str, color: tuple[int, ...]) -> None:
    width = 2 * SCALE
    if kind == "prev":
        draw.line(
            _points(40, 23, 30, 33, 40, 43), fill=color, width=width, joint="curve"
        )
    elif kind == "next":
        draw.line(
            _points(32, 23, 42, 33, 32, 43), fill=color, width=width, joint="curve"
        )
    elif kind == "attention":
        draw.ellipse(_points(25, 22, 47, 44), outline=color, width=width)
        draw.rounded_rectangle(_points(35, 27, 37, 34), radius=SCALE, fill=color)
        draw.ellipse(_points(35, 37, 37, 39), fill=color)
    elif kind == "review":
        draw.rounded_rectangle(
            _points(26, 22, 46, 44), radius=3 * SCALE, outline=color, width=width
        )
        draw.line(
            _points(31, 33, 35, 37, 42, 29), fill=color, width=width, joint="curve"
        )
    elif kind == "settings":
        for x, knob in ((28, 29), (36, 37), (44, 31)):
            draw.line(_points(x, 23, x, 43), fill=color, width=width)
            draw.ellipse(_points(x - 3, knob - 3, x + 3, knob + 3), fill=color)


def render_key(key: Tile, frame: int = 0) -> Image.Image:
    """Render a snapshot tile in upright orientation for display or preview."""
    kind = key.get("kind")
    if kind == "meter":
        accent = {
            "good": (132, 232, 158),
            "warn": (255, 209, 94),
            "danger": (255, 145, 72),
            "critical": (255, 93, 106),
        }.get(key.get("tone"), (157, 188, 234))
        if key.get("tone") == "critical" and frame % 2:
            accent = _blend(accent, FOREGROUND, 0.38)
        image = _surface(accent, False).copy()
        draw = ImageDraw.Draw(image)
        for field, y, size, color in [
            ("title", 12, 10, MUTED),
            ("value", 32, 18, accent),
            ("note", 60, 10, FOREGROUND),
        ]:
            value = str(key.get(field, ""))
            font = _font(12 if field == "value" and len(value) > 5 else size, True)
            draw.text(
                _points(36, y),
                _fit(value, font, 64),
                font=font,
                fill=color,
                anchor="mm",
            )
        if key.get("bar") is not None:
            draw.rounded_rectangle(
                _points(6, 46, 66, 50), radius=2 * SCALE, fill=(56, 65, 75)
            )
            if key["bar"] > 0:
                draw.rounded_rectangle(
                    _points(6, 46, 6 + max(1, round(0.6 * key["bar"])), 50),
                    radius=2 * SCALE,
                    fill=accent,
                )
    elif kind in CONTROLS:
        label, accent = CONTROLS[kind]
        if key.get("enabled") is False:
            accent = _blend(BACKGROUND, accent, 0.52)
        image = _surface(accent, True).copy()
        draw = ImageDraw.Draw(image)
        _control_icon(draw, kind, accent)
        draw.text(_points(36, 57), label, font=_font(9, True), fill=accent, anchor="mm")
        count = key.get("count")
        if kind in {"attention", "review"} and isinstance(count, int) and count > 0:
            badge = "99+" if count > 99 else str(count)
            draw.rounded_rectangle(
                _points(49, 8, 63, 20), radius=4 * SCALE, fill=accent
            )
            draw.text(
                _points(56, 14),
                badge,
                font=_font(7, True),
                fill=BACKGROUND,
                anchor="mm",
            )
        if key.get("active"):
            draw.rounded_rectangle(
                _points(2, 2, 69, 69), radius=8 * SCALE, outline=accent, width=SCALE
            )
    elif kind == "session":
        state = key.get("status", "unknown")
        status, accent = STATUSES.get(state, STATUSES["unknown"])
        image = _surface(accent, False).copy()
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(_points(7, 9, 9, 17), radius=SCALE, fill=accent)
        name = _text(key.get("agent"), "Agent")
        name = {"antigravity": "AGY", "gemini-web": "Gemini"}.get(name, name)
        agent = _fit(name.upper(), _font(9, True), 51)
        if key.get("device"):
            agent = _fit(_text(key["device"]).upper(), _font(9, True), 51)
        draw.text(_points(13, 13), agent, font=_font(9, True), fill=MUTED, anchor="lm")
        title_font = _font(12, True)
        title = _text(key.get("title"), "Untitled")
        if key.get("device") and not title.lower().startswith(name.lower()):
            title = name + " " + title
        lines = _title_lines(title, title_font, 57)
        for index, line in enumerate(lines):
            y = 35 if len(lines) == 1 else 28 + index * 14
            draw.text(
                _points(7, y), line, font=title_font, fill=FOREGROUND, anchor="lm"
            )
        draw.line(
            _points(7, 51, 64, 51), fill=_blend(BACKGROUND, accent, 0.24), width=SCALE
        )
        pulse = (0.50, 0.64, 0.82, 1.0, 0.82, 0.64) if state in ANIMATED else (0.80,)
        dot = _blend(BACKGROUND, accent, pulse[frame % len(pulse)])
        draw.ellipse(_points(8, 58, 12, 62), fill=dot)
        draw.text(
            _points(16, 60), status, font=_font(8, True), fill=accent, anchor="lm"
        )
        if state == "working":
            x = 56 + 2 * (frame % 5)
            draw.rounded_rectangle(_points(x, 57, x + 1, 62), radius=SCALE, fill=dot)
    else:
        image = _surface((94, 108, 132), False).copy()
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(_points(29, 34, 43, 36), radius=SCALE, fill=(48, 57, 72))
    return image.resize((KEY_SIZE, KEY_SIZE), Image.Resampling.LANCZOS)


class _PythonHidDevice:
    """Adapt the packaged HIDAPI binding to the Stream Deck driver's transport."""

    def __init__(self, hid, path: bytes):
        self._hid = hid
        self._path = path
        self._handle = None
        self._lock = threading.Lock()

    def open(self) -> None:
        with self._lock:
            handle = self._hid.device()
            try:
                handle.open_path(self._path)
                handle.set_nonblocking(1)
            except OSError as exc:
                handle.close()
                raise TransportError(str(exc)) from exc
            self._handle = handle

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
            if handle is not None:
                handle.close()

    def is_open(self) -> bool:
        with self._lock:
            return self._handle is not None

    def connected(self) -> bool:
        return any(
            device["path"] == self._path
            for device in self._hid.enumerate(USB_VENDOR, USB_PRODUCT)
        )

    def vendor_id(self) -> int:
        return USB_VENDOR

    def product_id(self) -> int:
        return USB_PRODUCT

    def path(self) -> str:
        return os.fsdecode(self._path)

    def _call(self, method: str, *args):
        with self._lock:
            if self._handle is None:
                raise TransportError("Stream Deck HID connection is closed")
            try:
                result = getattr(self._handle, method)(*args)
            except OSError as exc:
                raise TransportError(str(exc)) from exc
            if isinstance(result, int) and result < 0:
                raise TransportError(f"Stream Deck HID {method} failed ({result})")
            return result

    def read(self, length: int) -> bytes | None:
        data = self._call("read", length)
        return bytes(data) if data else None

    def write(self, payload: bytes) -> int:
        return self._call("write", bytes(payload))

    def read_feature(self, report_id: int, length: int) -> bytes:
        return bytes(self._call("get_feature_report", report_id, length))

    def write_feature(self, payload: bytes) -> int:
        return self._call("send_feature_report", bytes(payload))


@lru_cache(maxsize=1)
def _native_library(explicit_path: str) -> LibUSBHIDAPI.Library:
    if not explicit_path:
        return LibUSBHIDAPI.Library()
    path = Path(explicit_path).expanduser().resolve(strict=True)

    class ConfiguredLibrary(LibUSBHIDAPI.Library):
        HIDAPI_INSTANCE = None

        def _load_hidapi_library(self, library_search_list):
            return super()._load_hidapi_library([str(path)])

    return ConfiguredLibrary()


def _find_decks() -> list[StreamDeckOriginalV2]:
    # The hidapi wheel bundles the native library on Windows and Linux.
    explicit_path = os.environ.get("AGENT_DECK_HIDAPI_DLL", "")
    if not explicit_path:
        try:
            if os.name == "nt":
                import hid
            else:
                import hidraw as hid
        except ImportError:
            pass
        else:
            return [
                StreamDeckOriginalV2(_PythonHidDevice(hid, device["path"]))
                for device in hid.enumerate(USB_VENDOR, USB_PRODUCT)
            ]
    library = _native_library(explicit_path)
    return [
        StreamDeckOriginalV2(LibUSBHIDAPI.Device(library, device))
        for device in library.enumerate(vendor_id=USB_VENDOR, product_id=USB_PRODUCT)
    ]


class _Presses:
    """Decide the action on release, using a fresh tracker for each connection."""

    def __init__(self):
        self._down: dict[int, float] = {}
        self.targets: dict[int, Tile | None] = {}

    def transition(self, index: int, down: bool, timestamp: float) -> bool | None:
        if down:
            self._down.setdefault(index, timestamp)
            return None
        started = self._down.pop(index, None)
        return None if started is None else timestamp - started >= LONG_PRESS_SECONDS


class Hardware:
    """Drive the display and dispatch button releases from a worker."""

    def __init__(self, snapshot: Callable[[], Mapping], press: Callable[..., object]):
        self._snapshot = snapshot
        self._press = press
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lifecycle = threading.Lock()
        self.status = "Stopped"

    def start(self) -> None:
        with self._lifecycle:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self.status = "Looking for Stream Deck"
            self._thread = threading.Thread(
                target=self._run, name="agentdeck-hardware", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lifecycle:
            self._stop.set()
            thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=3)

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                self._connect()
                self._stop.wait(RECONNECT_SECONDS)
        finally:
            self.status = "Stopped"

    def _connect(self) -> None:
        deck = None
        try:
            decks = _find_decks()
            if not decks:
                self.status = "Waiting for Stream Deck (0FD9:006D)"
                return
            deck = decks[0]
            self._serve(deck)
        except (OSError, TransportError) as exc:
            self.status = f"Stream Deck unavailable ({exc})"
            LOG.debug("Stream Deck connection failed", exc_info=True)
        except Exception as exc:
            self.status = f"Stream Deck error ({exc})"
            LOG.exception("Stream Deck hardware worker failed")
        finally:
            if deck is not None:
                with suppress(OSError, TransportError):
                    deck.close()

    def _serve(self, deck: StreamDeckOriginalV2) -> None:
        pending: queue.SimpleQueue = queue.SimpleQueue()
        displayed = [None] * KEY_COUNT
        deck.set_key_callback(
            lambda _, index, down: (
                pending.put((index, down, time.monotonic(), displayed[index]))
                if 0 <= index < KEY_COUNT
                else None
            )
        )
        deck.open()
        self.status = "Connected to Stream Deck"
        presses = _Presses()
        rendered: dict[int, tuple] = {}
        brightness = None
        next_check = time.monotonic() + RECONNECT_SECONDS
        while not self._stop.is_set():
            if not deck.is_open():
                raise TransportError("disconnected")
            now = time.monotonic()
            if now >= next_check:
                if not deck.connected():
                    raise TransportError("disconnected")
                next_check = now + RECONNECT_SECONDS
            self._dispatch(pending, presses)
            snapshot = self._snapshot()
            expected = max(0, min(100, snapshot["brightness"]))
            if expected != brightness:
                deck.set_brightness(expected)
                brightness = expected
            frame = int(now / 0.23) % 30
            self._paint(deck, snapshot["keys"], frame, rendered)
            displayed[:] = snapshot["keys"]
            self._stop.wait(REFRESH_SECONDS)

    def _dispatch(self, pending: queue.SimpleQueue, presses: _Presses) -> None:
        while not self._stop.is_set():
            try:
                index, down, timestamp, tile = pending.get_nowait()
            except queue.Empty:
                return
            if down:
                presses.targets.setdefault(index, tile)
            long_press = presses.transition(index, down, timestamp)
            if long_press is not None and 0 <= index < KEY_COUNT:
                try:
                    target = presses.targets.pop(index, None)
                    if long_press and target is not None:
                        self._press(index, True, target)
                    elif not long_press:
                        self._press(index, False)
                except Exception:
                    LOG.exception("Stream Deck key %d action failed", index)

    @staticmethod
    def _paint(
        deck: StreamDeckOriginalV2, keys: list[Tile], frame: int, rendered: dict
    ) -> None:
        for index, key in enumerate(keys[:KEY_COUNT]):
            status = key.get("status")
            phase = 0
            if key.get("kind") == "meter" and key.get("tone") == "critical":
                phase = (frame // 3) % 2
            if key.get("kind") == "session" and status in ANIMATED:
                phase = frame if status == "working" else frame % 6
            signature = (
                key.get("kind"),
                key.get("agent"),
                key.get("device"),
                key.get("title"),
                key.get("value"),
                key.get("note"),
                key.get("bar"),
                key.get("tone"),
                status,
                key.get("enabled"),
                key.get("count"),
                key.get("active"),
                phase,
            )
            if rendered.get(index) == signature:
                continue
            image = render_key(key, phase)
            deck.set_key_image(index, PILHelper.to_native_key_format(deck, image))
            rendered[index] = signature

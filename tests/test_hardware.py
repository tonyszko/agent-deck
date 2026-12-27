import io
import threading
from unittest.mock import Mock

import pytest
from PIL import Image, ImageChops
from StreamDeck.Devices.StreamDeckOriginalV2 import StreamDeckOriginalV2
from StreamDeck.Transport.Transport import TransportError

from agentdeck import hardware


def test_short_and_long_press_dispatch_once():
    presses = hardware._Presses()

    assert presses.transition(4, False, 10.0) is None
    assert presses.transition(4, True, 10.0) is None
    assert presses.transition(9, True, 10.1) is None
    assert presses.transition(4, False, 10.2) is False
    assert presses.transition(9, True, 10.7) is None
    assert presses.transition(9, False, 10.8) is True
    assert presses.transition(9, False, 10.9) is None


def test_session_and_control_tiles_show_changes():
    session = {
        "kind": "session",
        "title": "A complex integration issue",
        "agent": "codex",
    }
    working = session | {"status": "working"}
    idle = session | {"status": "idle"}
    attention = {"kind": "attention"}

    image = hardware.render_key(working)
    assert image.size == (72, 72)
    assert image.mode == "RGB"
    assert ImageChops.difference(image, hardware.render_key(working, 3)).getbbox()
    assert ImageChops.difference(image, hardware.render_key(idle)).getbbox()
    assert ImageChops.difference(
        hardware.render_key(attention),
        hardware.render_key(attention | {"count": 3, "active": True}),
    ).getbbox()


def test_python_hid_adapter_uses_nonblocking_reports_and_translates_failures():
    hid = Mock()
    handle = hid.device.return_value
    device = hardware._PythonHidDevice(hid, b"stream-deck-path")
    handle.read.side_effect = [[], [1, 0, 1], OSError("disconnected")]

    device.open()
    handle.open_path.assert_called_once_with(b"stream-deck-path")
    handle.set_nonblocking.assert_called_once_with(1)
    assert device.read(19) is None
    assert device.read(19) == b"\x01\x00\x01"
    with pytest.raises(TransportError, match="disconnected"):
        device.read(19)

    handle.write.return_value = 3
    assert device.write(bytearray([1, 2, 3])) == 3
    handle.write.assert_called_once_with(b"\x01\x02\x03")
    device.close()
    assert not device.is_open()
    handle.close.assert_called_once()


def test_hardware_reconnects_renders_and_dispatches(monkeypatch):
    class FakeDeck:
        def __init__(self):
            self.closed = threading.Event()
            self.rendered = threading.Event()
            self.disconnected = threading.Event()
            self.images = {}
            self.brightness = []
            self.callback = None

        def set_key_callback(self, callback):
            self.callback = callback

        def open(self):
            pass

        def close(self):
            self.closed.set()

        def is_open(self):
            return not self.disconnected.is_set()

        def connected(self):
            return self.is_open()

        def key_image_format(self):
            return StreamDeckOriginalV2.key_image_format(self)

        KEY_PIXEL_WIDTH, KEY_PIXEL_HEIGHT = 72, 72
        KEY_IMAGE_FORMAT = "JPEG"
        KEY_FLIP = (True, True)
        KEY_ROTATION = 0

        def set_brightness(self, percent):
            self.brightness.append(percent)

        def set_key_image(self, index, image):
            self.images[index] = image
            if len(self.images) == 15:
                self.rendered.set()

    first, second = FakeDeck(), FakeDeck()
    discoveries = iter(([first], [second]))
    monkeypatch.setattr(hardware, "_find_decks", lambda: next(discoveries, []))
    monkeypatch.setattr(hardware, "REFRESH_SECONDS", 0.01)
    monkeypatch.setattr(hardware, "RECONNECT_SECONDS", 0.01)
    pressed = threading.Event()
    actions = []

    def press(index, long_press):
        actions.append((index, long_press))
        pressed.set()

    snapshot = {"keys": [{"kind": "empty"}] * 14 + [{"kind": "next"}], "brightness": 63}
    service = hardware.Hardware(lambda: snapshot, press)
    try:
        service.start()
        assert first.rendered.wait(2)
        first.callback(first, 7, True)
        first.callback(first, 7, False)
        assert pressed.wait(2)
        assert actions == [(7, False)]
        first.disconnected.set()
        assert second.rendered.wait(2)
        assert first.closed.is_set()
        assert first.brightness == second.brightness == [63]
        assert service.status == "Connected to Stream Deck"
        with Image.open(io.BytesIO(second.images[14])) as tile:
            assert tile.format == "JPEG"
            assert tile.size == (72, 72)
    finally:
        service.stop()
    assert second.closed.is_set()
    assert service.status == "Stopped"

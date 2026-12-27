import queue
import time

from agentdeck import focus
from agentdeck.core import Deck, Event
from agentdeck.hardware import Hardware, _Presses


def test_hold_review_filter_restart_and_new_turn(tmp_path, monkeypatch):
    deck = Deck(tmp_path)
    event = Event(
        id="alpha", agent="codex", title="Test", status="review", detail="Codex Desktop"
    )
    stamp = time.time() - 5
    deck.event(event, observed=stamp)
    deck.event(event.model_copy(update={"id": "beta", "status": "working"}))
    monkeypatch.setattr(focus, "activate", lambda key, long: (key["id"], long))
    assert deck.press(0) == ("codex:alpha", False)
    assert deck.press(1, True) == ("codex:beta", True)
    deck.press(12)
    hw = Hardware(deck.snapshot, deck.press)
    pending = queue.SimpleQueue()
    key = deck.snapshot()["keys"][0]
    pending.put((0, True, 0.0, key))
    pending.put((0, False, 0.65, key))
    hw._dispatch(pending, _Presses())
    state = deck.snapshot()
    assert state["filter"] == "all"
    assert state["keys"][12]["count"] == 0
    assert state["keys"][0]["id"] == "codex:beta"
    assert state["sessions"][0]["status"] == "reviewed"
    assert state["activity"][0]["status"] == "reviewed"
    deck.db.close()
    deck = Deck(tmp_path)
    deck.event(event, observed=stamp)
    deck.event(event)
    assert deck.snapshot()["sessions"][0]["status"] == "reviewed"
    assert deck.snapshot()["keys"][12]["count"] == 0
    deck.event(event.model_copy(update={"status": "working"}))
    assert deck.snapshot()["keys"][0]["status"] == "working"
    deck.event(event)
    assert deck.snapshot()["keys"][12]["count"] == 1
    deck.db.close()


def test_hold_does_not_acknowledge_replacement(tmp_path):
    deck = Deck(tmp_path)
    for name in ("alpha", "beta"):
        deck.event(Event(id=name, agent="custom", status="review", title=name))
    press_target = deck.snapshot()["keys"][0]
    deck.swap(0, 1)
    assert deck.press(0, True, press_target) == "Key changed, try again"
    assert deck.snapshot()["keys"][12]["count"] == 2
    deck.press(12)
    deck.press(0, True)
    assert deck.snapshot()["filter"] == "review"
    assert deck.snapshot()["keys"][12]["count"] == 1
    deck.configure({"demo": True})
    deck.press(12)
    deck.press(0, True)
    assert deck.snapshot()["keys"][12]["count"] == 0
    deck.configure({"demo": False})
    assert deck.snapshot()["keys"][12]["count"] == 1
    deck.db.close()

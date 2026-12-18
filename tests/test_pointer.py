"""Modo puntero: la mano mueve el ratón como un láser."""

import json
from pathlib import Path

import numpy as np
import pytest

from actions.base_action import ActionContext
from app.settings import load_gesture_config
from engine.action_router import MODE_ACTIVE, ActionRouter, default_registry
from engine.event_manager import GestureEvent
from engine.gesture_engine import GestureEngine
from engine.profile_manager import ProfileManager
from perception.landmark_processor import HandLandmarks
from recognition.pointer import PointerParams, PointerTracker
from tests.hand_factory import pose

ROOT = Path(__file__).resolve().parent.parent
NO_USER = Path("/no/existe")
SIZE = (640, 480)


def touch(hand: HandLandmarks, finger_tip: int) -> HandLandmarks:
    """Lleva la punta del pulgar a la punta de otro dedo."""
    pts = hand.points.copy()
    pts[4] = pts[finger_tip] + (pts[3] - pts[finger_tip]) * 0.05
    return HandLandmarks(points=pts, handedness=hand.handedness,
                         handedness_score=hand.handedness_score, world_points=hand.world_points)


def palm(x=0.5, y=0.5):
    return pose("open_palm", center=(x, y))


# ---------------------------------------------------------------- tracker
def test_position_follows_hand_and_is_clamped():
    tr = PointerTracker(PointerParams(min_cutoff=50, beta=0, deadzone=0))
    xs = [tr.update(palm(x, 0.5), i * 33.0).x for i, x in enumerate((0.4, 0.5, 0.6))]
    assert xs[0] < xs[1] < xs[2]
    tr.reset()
    far = tr.update(palm(0.98, 0.98), 0.0)
    assert 0.0 <= far.x <= 1.0 and 0.0 <= far.y <= 1.0


def test_unmirrored_camera_inverts_x():
    a = PointerTracker(mirrored=True).raw_position(palm(0.6))
    b = PointerTracker(mirrored=False).raw_position(palm(0.6))
    assert a[0] > 0.5 > b[0]


def test_left_pinch_down_and_up_with_hysteresis():
    tr = PointerTracker()
    assert tr.update(palm(), 0).events == []
    f = tr.update(touch(palm(), 8), 33)
    assert f.events == ["left_down"] and f.left
    assert tr.update(touch(palm(), 8), 66).events == []        # sostenido = arrastrar
    f = tr.update(palm(), 99)
    assert f.events == ["left_up"] and not f.left


def test_middle_pinch_is_right_click():
    tr = PointerTracker()
    tr.update(palm(), 0)
    f = tr.update(touch(palm(), 12), 33)
    assert f.events == ["right_click"] and not f.left
    assert tr.update(touch(palm(), 12), 66).events == []       # un solo clic


def test_cursor_freezes_briefly_when_clicking():
    tr = PointerTracker(PointerParams(min_cutoff=50, beta=0, deadzone=0, freeze_ms=200))
    start = tr.update(palm(0.5), 0)
    f = tr.update(touch(palm(0.55), 8), 33)                     # clic con un leve movimiento
    assert f.x == pytest.approx(start.x)
    later = tr.update(touch(palm(0.55), 8), 300)
    assert later.x > start.x


@pytest.mark.parametrize("name", ["fist", "index_pointing", "thumb_up", "open_palm", "two_fingers"])
def test_other_hand_shapes_never_click(name):
    tr = PointerTracker()
    for i in range(5):
        assert tr.update(pose(name), i * 33.0).events == []


def test_fist_held_exits():
    tr = PointerTracker(PointerParams(exit_hold_ms=500))
    assert not tr.update(pose("fist"), 0, is_fist=True).exit
    assert not tr.update(pose("fist"), 300, is_fist=True).exit
    assert tr.update(pose("fist"), 600, is_fist=True).exit


# ----------------------------------------------------------------- engine
def make_engine():
    return GestureEngine(load_gesture_config(user_path=NO_USER), wall_clock=lambda: 0)


def test_engine_pointer_mode_replaces_gestures():
    eng = make_engine()
    eng.request_pointer_mode(True)
    out = []
    for i in range(20):
        out += eng.update([touch(palm(), 8) if 5 <= i < 10 else palm()], SIZE, i * 33.0)
    assert {e.gesture_id for e in out} == {"pointer"}            # ni pellizco ni palma
    events = [n for e in out for n in e.data["events"]]
    assert events == ["left_down", "left_up"]


def test_engine_exits_pointer_when_hand_gone():
    eng = make_engine()
    eng.set_pointer_mode(True)
    eng.update([palm()], SIZE, 0)
    out = []
    t = 33.0
    while t < 6000:
        out += eng.update([], SIZE, t)
        t += 100
    assert any(e.data.get("exit") for e in out)


# ----------------------------------------------------------------- router
class FakeMouse:
    def __init__(self):
        self.calls = []

    def hotkey(self, *k): self.calls.append(("hotkey", k))
    def press(self, k): self.calls.append(("press", k))
    def click(self, clicks=1): self.calls.append(("click", clicks))
    def scroll(self, a): self.calls.append(("scroll", a))
    def move_to(self, x, y): self.calls.append(("move", round(x, 2), round(y, 2)))
    def mouse_down(self, b="left"): self.calls.append(("down", b))
    def mouse_up(self, b="left"): self.calls.append(("up", b))
    def click_button(self, b="left"): self.calls.append(("button", b))


@pytest.fixture
def router(tmp_path):
    mouse = FakeMouse()
    pm = ProfileManager(ROOT / "profiles", tmp_path / "profiles", tmp_path / "settings.json")
    r = ActionRouter(default_registry(), pm, lambda: ActionContext(mouse), threaded=False)
    return r, mouse


def ev(gid, kind="static", **data):
    return GestureEvent(gid, 0.9, "right", 200, kind, 0.0, data=data)


def test_index_pointing_enters_pointer_only_when_active_and_armed(router):
    r, mouse = router
    r.on_event(ev("index_pointing"))
    assert not r.pointer_active                                 # modo observación
    r.set_mode(MODE_ACTIVE)
    r.on_event(ev("index_pointing"))
    assert not r.pointer_active                                 # sin armar
    r.on_event(ev("open_palm"))
    r.on_event(ev("index_pointing"))
    assert r.pointer_active


def test_pointer_moves_and_clicks(router):
    r, mouse = router
    r.set_mode(MODE_ACTIVE)
    r.on_event(ev("pointer", "pointer", x=0.2, y=0.3, events=[]))
    assert mouse.calls == []                                    # puntero apagado: nada
    r.set_pointer(True)
    r.on_event(ev("pointer", "pointer", x=0.2, y=0.3, events=["left_down"]))
    r.on_event(ev("pointer", "pointer", x=0.4, y=0.3, events=[]))
    r.on_event(ev("pointer", "pointer", x=0.4, y=0.3, events=["left_up"]))
    r.on_event(ev("pointer", "pointer", x=0.4, y=0.3, events=["right_click"]))
    assert mouse.calls == [("move", 0.2, 0.3), ("down", "left"), ("move", 0.4, 0.3),
                           ("move", 0.4, 0.3), ("up", "left"), ("move", 0.4, 0.3),
                           ("button", "right")]
    assert [h.action_id for h in r.history][-2:] == ["left_click", "right_click"]


def test_emergency_stop_releases_held_button(router):
    r, mouse = router
    r.set_mode(MODE_ACTIVE)
    r.set_pointer(True)
    r.on_event(ev("pointer", "pointer", x=0.5, y=0.5, events=["left_down"]))
    r.emergency_stop("prueba")
    assert not r.pointer_active and mouse.calls[-1] == ("up", "left")


def test_exit_flag_leaves_pointer(router):
    r, _ = router
    seen = []
    r.add_pointer_listener(seen.append)
    r.set_mode(MODE_ACTIVE)
    r.set_pointer(True)
    r.on_event(ev("pointer", "pointer", x=0.5, y=0.5, events=[], exit=True))
    assert not r.pointer_active and seen == [True, False]


def test_profiles_map_index_pointing_to_pointer():
    for path in (ROOT / "profiles").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["mappings"]["index_pointing"]["action"] == "pointer_toggle", path.name

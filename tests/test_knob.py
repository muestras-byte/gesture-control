import math

import pytest

from app.settings import load_gesture_config
from engine.gesture_engine import GestureEngine
from pathlib import Path
from recognition.dynamic_gestures import KnobTracker, wrap_deg
from tests.hand_factory import pose

NO_USER = Path("/no/existe")


def engine(*disable):
    cfg = load_gesture_config(user_path=NO_USER)
    for g in disable:
        cfg.gestures[g].enabled = False
    return GestureEngine(cfg, wall_clock=lambda: 0)


def run(eng, fn, ms, t0=0.0, step=33):
    events, t = [], t0
    while t < t0 + ms:
        h = fn(t - t0)
        events += eng.update([h] if h is not None else [], (640, 480), t)
        t += step
    return events, t


def test_wrap():
    assert wrap_deg(190) == -170 and wrap_deg(-190) == 170 and wrap_deg(180) == 180


def test_tracker_deadband_and_ticks():
    k = KnobTracker()
    assert not k.update(0.9, 1.0, 0.0, 0).active
    assert not k.update(0.9, 1.0, 10.0, 33).active        # dentro de la zona muerta
    u = k.update(0.9, 1.0, 20.0, 66)
    assert u.active and u.started and u.ticks == 0
    assert k.update(0.9, 1.0, 37.0, 99).ticks == 2       # 17° / 8° = 2 pasos
    assert k.update(0.9, 1.0, 20.0, 132).ticks == -2


def test_tracker_crosses_180_without_jump():
    k = KnobTracker()
    k.update(0.9, 1.0, 170.0, 0)
    k.update(0.9, 1.0, -170.0, 33)  # +20° realmente
    assert k.active


def test_tracker_release_needs_time():
    k = KnobTracker()
    k.update(0.9, 1.0, 0.0, 0)
    k.update(0.1, 1.0, 0.0, 33)
    assert k.pinching            # un fotograma suelto no lo suelta
    k.update(0.1, 1.0, 0.0, 250)
    assert not k.pinching


def test_rotate_right_raises_left_lowers():
    eng = engine()
    # Pellizco quieto, luego giro hacia la derecha del usuario (+60°).
    right, t = run(eng, lambda t: pose("pinch", rotation_deg=min(60.0, max(0.0, (t - 200) * 0.12))), 1200)
    steps = [e.value for e in right if e.gesture_id == "knob_rotate"]
    assert steps and all(v > 0 for v in steps)
    assert sum(steps) == pytest.approx((60 - 15) // eng.knob.p.tick_deg, abs=1)
    assert "pinch" not in [e.gesture_id for e in right]   # no hubo clic

    run(eng, lambda t: None, 300, t)
    eng2 = engine()
    left, _ = run(eng2, lambda t: pose("pinch", rotation_deg=-min(60.0, max(0.0, (t - 200) * 0.12))), 1200)
    steps = [e.value for e in left if e.gesture_id == "knob_rotate"]
    assert steps and all(v < 0 for v in steps)


def test_pinch_without_rotation_still_clicks_after_release():
    eng = engine("index_pointing")
    events, _ = run(eng, lambda t: pose("pinch") if t < 300 else pose("index_pointing"), 1500)
    assert [e.gesture_id for e in events] == ["pinch"]


def test_click_waits_for_release_then_knob_cancels_it():
    eng = engine()
    # Pellizco sostenido 1 s sin girar (más que la ventana de doble pellizco), luego gira.
    fn = lambda t: pose("pinch", rotation_deg=0.0 if t < 1000 else min(40.0, (t - 1000) * 0.1))
    events, _ = run(eng, fn, 1600)
    ids = [e.gesture_id for e in events]
    assert "pinch" not in ids and "knob_rotate" in ids


def test_unmirrored_camera_inverts_direction():
    cfg = load_gesture_config(user_path=NO_USER)
    eng = GestureEngine(cfg, mirrored=False, wall_clock=lambda: 0)
    events, _ = run(eng, lambda t: pose("pinch", rotation_deg=min(60.0, max(0.0, (t - 200) * 0.12))), 1200)
    steps = [e.value for e in events if e.gesture_id == "knob_rotate"]
    assert steps and all(v < 0 for v in steps)


def test_knob_disabled_means_plain_pinch():
    eng = engine("knob_rotate", "index_pointing")
    events, _ = run(eng, lambda t: pose("pinch", rotation_deg=min(60.0, t * 0.12)) if t < 600 else pose("index_pointing"), 1600)
    assert "knob_rotate" not in [e.gesture_id for e in events]


def test_rotating_ok_sign_is_not_a_knob():
    eng = engine()
    events, _ = run(eng, lambda t: pose("ok_sign", rotation_deg=min(60.0, max(0.0, (t - 200) * 0.12))), 1200)
    assert "knob_rotate" not in [e.gesture_id for e in events]

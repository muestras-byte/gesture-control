import math

import pytest

from recognition.dynamic_gestures import DynamicGestureRecognizer
from recognition.motion_detector import MotionHistory, palm_center
from tests.hand_factory import pose


def trajectory(fn, duration_ms, step=33):
    m = MotionHistory(1500)
    t = 0.0
    while t <= duration_ms:
        x, y = fn(t / duration_ms)
        m.add(t, x, y)
        t += step
    return m


rec = DynamicGestureRecognizer()


@pytest.mark.parametrize("dx,expected", [(0.4, "swipe_right"), (-0.4, "swipe_left")])
def test_horizontal_swipes(dx, expected):
    m = trajectory(lambda p: (0.6 + dx * p, 0.5 + 0.01 * p), 350)
    d = rec.recognize(m)
    assert d is not None and d.gesture_id == expected
    assert d.confidence >= 0.6


@pytest.mark.parametrize("dy,expected", [(-0.3, "move_up"), (0.3, "move_down")])
def test_vertical_moves(dy, expected):
    m = trajectory(lambda p: (0.6, 0.5 + dy * p), 300)
    d = rec.recognize(m)
    assert d is not None and d.gesture_id == expected


def test_slow_drift_is_not_a_swipe():
    m = trajectory(lambda p: (0.4 + 0.4 * p, 0.5), 3000)  # demasiado lento
    assert rec.recognize(m) is None


def test_short_movement_is_not_a_swipe():
    m = trajectory(lambda p: (0.5 + 0.1 * p, 0.5), 200)
    assert rec.recognize(m) is None


def test_diagonal_movement_is_rejected():
    m = trajectory(lambda p: (0.4 + 0.3 * p, 0.3 + 0.3 * p), 300)
    assert rec.recognize(m) is None


def test_small_circle_never_triggers_a_swipe_frame_by_frame():
    # Se evalúa en cada fotograma, como en tiempo real.
    m = MotionHistory(1500)
    for i in range(60):
        a = 2 * math.pi * i / 30
        m.add(i * 33.0, 0.6 + 0.1 * math.cos(a), 0.5 + 0.1 * math.sin(a))
        d = rec.recognize(m, openness=0.2)
        assert d is None, d


def test_wave_with_open_hand():
    m = trajectory(lambda p: (0.6 + 0.08 * math.sin(2 * math.pi * 3 * p), 0.5), 1200)
    d = rec.recognize(m, openness=0.95)
    assert d is not None and d.gesture_id == "wave"


def test_wave_requires_open_hand():
    m = trajectory(lambda p: (0.6 + 0.08 * math.sin(2 * math.pi * 3 * p), 0.5), 1200)
    d = rec.recognize(m, openness=0.1)
    assert d is None or d.gesture_id != "wave"


def test_single_back_and_forth_is_not_a_wave():
    m = trajectory(lambda p: (0.6 + 0.08 * math.sin(2 * math.pi * 1 * p), 0.5), 1000)
    d = rec.recognize(m, openness=1.0)
    assert d is None or d.gesture_id != "wave"


def test_hand_still_produces_nothing():
    m = trajectory(lambda p: (0.6, 0.5), 1000)
    assert rec.recognize(m, openness=1.0) is None


def test_disabled_dynamic_gesture():
    r = DynamicGestureRecognizer(enabled=("swipe_left",))
    m = trajectory(lambda p: (0.4 + 0.4 * p, 0.5), 300)
    assert r.recognize(m) is None


def test_palm_center_direction_follows_user_not_image():
    h = pose("open_palm", center=(0.3, 0.5))
    x_mirrored, _ = palm_center(h, 1.0, mirrored=True)
    x_raw, _ = palm_center(h, 1.0, mirrored=False)
    assert x_mirrored == pytest.approx(1.0 - x_raw, abs=1e-6)


def test_motion_history_speed_and_window():
    m = MotionHistory(window_ms=500)
    for i in range(30):
        m.add(i * 33.0, 0.5 + i * 0.033, 0.5)  # 1 alto/s
    assert m.speed() == pytest.approx(1.0, rel=0.05)
    assert m.samples[-1].t_ms - m.samples[0].t_ms <= 500

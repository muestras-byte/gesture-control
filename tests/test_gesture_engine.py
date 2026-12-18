import json
import math
from pathlib import Path

import pytest

from app.settings import load_gesture_config, parse_gesture_config
from engine.cooldown_manager import CooldownManager
from engine.event_manager import EventLogWriter, EventManager, GestureEvent
from engine.gesture_engine import GestureEngine
from recognition.gesture_states import GestureState, GestureStateMachine
from tests.hand_factory import pose

NO_USER = Path("/no/existe/gesture_definitions.json")
SIZE = (640, 480)
STEP = 33


def config(**overrides):
    cfg = load_gesture_config(user_path=NO_USER)
    for gid, values in overrides.items():
        for k, v in values.items():
            setattr(cfg.gestures[gid], k, v)
    return cfg


class Sim:
    """Alimenta el motor a ~30 FPS con una función tiempo -> mano."""

    def __init__(self, cfg=None):
        self.engine = GestureEngine(cfg or config(), wall_clock=lambda: 1234.5)
        self.t = 0.0

    def run(self, hand_fn, ms):
        events = []
        start = self.t
        while self.t < start + ms:
            h = hand_fn(self.t - start)
            events += self.engine.update([h] if h is not None else [], SIZE, self.t)
            self.t += STEP
        return events

    def hold(self, gesture, ms, **kw):
        return self.run(lambda _: pose(gesture, **kw), ms)

    def gap(self, ms=100):
        return self.run(lambda _: None, ms)


def ids(events):
    return [e.gesture_id for e in events]


# ------------------------------------------------------------ estáticos
def test_held_gesture_fires_exactly_once():
    sim = Sim()
    events = sim.hold("fist", 3000)
    assert ids(events) == ["fist"]
    e = events[0]
    assert e.kind == "static" and e.hand == "right"
    assert 190 <= e.duration_ms <= 300   # stability_ms = 200
    assert e.confidence >= 0.6


def test_gesture_shorter_than_stability_is_rejected():
    sim = Sim()
    events = sim.hold("thumb_up", 150)  # < 300 ms
    events += sim.gap(200)
    assert events == []
    assert sim.engine.rejections()["tracking_lost"] == 1


def test_flicker_between_gestures_is_rejected():
    sim = Sim()
    events = sim.run(lambda t: pose("two_fingers") if int(t // 100) % 2 else pose("index_pointing"), 1000)
    assert events == []
    assert sim.engine.rejections()["changed"] >= 3


def test_release_and_repeat_fires_again_after_cooldown():
    sim = Sim()
    events = sim.hold("thumb_up", 500)
    events += sim.hold("open_palm", 200)  # suelta (no llega a confirmarse por cooldown)
    events += sim.hold("thumb_up", 800)
    assert ids(events) == ["thumb_up", "thumb_up"]


def test_cooldown_blocks_immediate_new_gesture():
    sim = Sim(config(fist={"cooldown_ms": 0}))
    sim.engine.cooldown.global_ms = 1000
    events = sim.hold("fist", 400)
    events += sim.hold("two_fingers", 500)    # en cooldown global
    assert ids(events) == ["fist"]
    assert sim.engine.machine.state is GestureState.COOLDOWN
    events += sim.hold("two_fingers", 900)    # cooldown terminado
    assert ids(events) == ["fist", "two_fingers"]


def test_disabled_gesture_is_never_emitted():
    sim = Sim(config(fist={"enabled": False}))
    assert sim.hold("fist", 2000) == []


def test_min_confidence_threshold_rejects():
    sim = Sim(config(fist={"min_confidence": 0.99}))
    assert sim.hold("fist", 1500) == []
    assert sim.engine.rejections()["low_confidence"] == 1  # por episodio, no por fotograma


def test_tracking_loss_resets_and_gesture_can_fire_again():
    sim = Sim()
    events = sim.hold("index_pointing", 500)
    events += sim.gap(1200)
    assert sim.engine.machine.state is GestureState.IDLE
    events += sim.hold("index_pointing", 500)
    assert ids(events) == ["index_pointing", "index_pointing"]


def test_moving_hand_does_not_produce_static_gestures():
    sim = Sim(config(swipe_left={"enabled": False}, swipe_right={"enabled": False},
                     wave={"enabled": False}))
    # Puño desplazándose lento pero por encima del umbral de quietud.
    events = sim.run(lambda t: pose("fist", center=(0.3 + 0.0008 * t, 0.55)), 600)
    assert events == []


# ------------------------------------------------------------- pellizco
def pinch_pattern(*windows):
    def fn(t):
        return pose("pinch") if any(a <= t < b for a, b in windows) else pose("index_pointing", center=(0.5, 0.55))
    return fn


def test_single_pinch_is_delayed_until_double_window_expires():
    sim = Sim(config(index_pointing={"enabled": False}))
    events = sim.run(pinch_pattern((0, 250)), 1500)
    assert ids(events) == ["pinch"]


def test_double_pinch():
    sim = Sim(config(index_pointing={"enabled": False}))
    events = sim.run(pinch_pattern((0, 200), (380, 560)), 1500)
    assert ids(events) == ["double_pinch"]
    assert events[0].kind == "dynamic"


def test_double_pinch_survives_fist_shape_between_pinches():
    """Con manos reales, entre dos pellizcos la mano pasa por forma de puño."""
    def fn(t):
        if 0 <= t < 200 or 420 <= t < 600:
            return pose("pinch")
        return pose("fist")
    sim = Sim(config(index_pointing={"enabled": False}))
    events = sim.run(fn, 1000)
    assert ids(events) == ["double_pinch"]


def test_pinch_is_immediate_when_double_pinch_disabled():
    sim = Sim(config(double_pinch={"enabled": False}, index_pointing={"enabled": False}))
    events = sim.run(pinch_pattern((0, 250)), 300)
    assert ids(events) == ["pinch"]


def test_pending_pinch_flushes_before_other_gesture():
    sim = Sim()
    events = sim.run(pinch_pattern((0, 200)), 1200)
    assert ids(events) == ["pinch", "index_pointing"]


# ------------------------------------------------------------- dinámicos
def moving(gesture, x0, x1, dur, y=0.55):
    return lambda t: pose(gesture, center=(x0 + (x1 - x0) * min(1.0, t / dur), y))


def test_swipe_right_then_no_static_after():
    sim = Sim()
    sim.hold("open_palm", 400)  # palma abierta (dispara una vez)
    events = sim.run(moving("open_palm", 0.5, 0.85, 300), 1500)
    assert ids(events) == ["swipe_right"]
    assert events[0].kind == "dynamic"


def test_swipe_left():
    sim = Sim(config(open_palm={"enabled": False}))
    sim.hold("open_palm", 300)
    assert ids(sim.run(moving("open_palm", 0.6, 0.25, 300), 800)) == ["swipe_left"]


def test_vertical_move():
    sim = Sim(config(open_palm={"enabled": False}))
    sim.hold("open_palm", 300)
    events = sim.run(lambda t: pose("open_palm", center=(0.5, 0.75 - 0.3 * min(1, t / 300))), 800)
    assert ids(events) == ["move_up"]


def test_wave():
    sim = Sim(config(open_palm={"enabled": False}))
    sim.hold("open_palm", 300)
    events = sim.run(lambda t: pose("open_palm", center=(0.5 + 0.07 * math.sin(2 * math.pi * 2.5 * t / 1000), 0.55)), 1500)
    assert ids(events) == ["wave"]


def test_wide_wave_is_not_split_into_swipes():
    """Registros de Juan: al saludar con amplitud grande salían desplazamientos."""
    sim = Sim(config(open_palm={"enabled": False}))
    sim.hold("open_palm", 300)
    events = sim.run(lambda t: pose("open_palm", center=(0.5 + 0.2 * math.sin(2 * math.pi * 1.5 * t / 1000), 0.55)), 1800)
    assert ids(events) == ["wave"]


def test_open_hand_swipe_waits_briefly_then_fires():
    sim = Sim(config(open_palm={"enabled": False}))
    sim.hold("open_palm", 300, center=(0.3, 0.55))
    events = sim.run(moving("open_palm", 0.3, 0.75, 250), 1000)
    assert ids(events) == ["swipe_right"]


def test_unmirrored_camera_flips_swipe_direction():
    cfg = config(open_palm={"enabled": False})
    sim = Sim(cfg)
    sim.engine = GestureEngine(cfg, mirrored=False, wall_clock=lambda: 0)
    sim.hold("open_palm", 300)
    assert ids(sim.run(moving("open_palm", 0.5, 0.85, 300), 800)) == ["swipe_left"]


# ------------------------------------------------- eventos y configuración
def test_event_format_matches_spec():
    sim = Sim()
    event = sim.hold("fist", 600)[0]
    d = event.to_dict()
    assert d["event"] == "gesture_detected"
    assert d["gesture_id"] == "fist"
    assert d["hand"] == "right"
    assert isinstance(d["duration_ms"], int)
    assert 0 <= d["confidence"] <= 1
    json.dumps(d)


def test_event_manager_isolates_failing_subscriber():
    em = EventManager()
    got = []
    em.subscribe(lambda e: 1 / 0)
    em.subscribe(got.append)
    ev = GestureEvent("fist", 0.9, "right", 300, "static", 0.0)
    em.publish(ev)
    assert got == [ev] and list(em.history) == [ev]


def test_event_log_writer_appends_json_lines(tmp_path):
    path = tmp_path / "logs" / "gesture_events.jsonl"
    w = EventLogWriter(path)
    w(GestureEvent("fist", 0.9, "right", 300, "static", 1.0))
    w(GestureEvent("wave", 0.8, "left", 900, "dynamic", 2.0))
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["gesture_id"] for line in lines] == ["fist", "wave"]


def test_snapshot_reports_state_and_counters():
    sim = Sim()
    sim.hold("fist", 150)
    snap = sim.engine.snapshot()
    assert snap.state is GestureState.CANDIDATE
    assert snap.candidate == "fist" and 0 < snap.candidate_progress < 1
    sim.hold("fist", 400)
    snap = sim.engine.snapshot()
    assert snap.recognized == 1 and snap.last_event.gesture_id == "fist"


def test_default_config_defines_full_catalog():
    cfg = load_gesture_config(user_path=NO_USER)
    expected = {"open_palm", "fist", "pinch", "double_pinch", "two_fingers", "thumb_up",
                "thumb_down", "index_pointing", "swipe_left", "swipe_right", "move_up",
                "move_down", "wave", "knob_rotate", "ok_sign"}
    assert set(cfg.gestures) == expected


def test_user_config_overrides_defaults(tmp_path):
    user = tmp_path / "gesture_definitions.json"
    user.write_text(json.dumps({"gestures": {"fist": {"enabled": False, "cooldown_ms": 50}}}))
    cfg = load_gesture_config(user_path=user)
    assert cfg.gestures["fist"].enabled is False
    assert cfg.gestures["fist"].cooldown_ms == 50
    assert cfg.gestures["fist"].min_confidence == 0.6   # resto intacto
    assert cfg.gestures["pinch"].enabled is True


def test_invalid_user_config_falls_back_to_defaults(tmp_path):
    user = tmp_path / "gesture_definitions.json"
    user.write_text("{esto no es json")
    assert load_gesture_config(user_path=user).gestures["fist"].enabled is True


def test_invalid_values_are_rejected():
    with pytest.raises(ValueError):
        parse_gesture_config({"gestures": {"x": {"min_confidence": 1.5}}})
    with pytest.raises(ValueError):
        parse_gesture_config({"gestures": {"x": {"cooldown_ms": -1}}})


# ----------------------------------------------- piezas sueltas del motor
def test_cooldown_manager():
    cd = CooldownManager(global_ms=100)
    cd.start("fist", 0, 500)
    assert cd.active(50) and not cd.active(150)
    assert cd.active(150, "fist") and not cd.active(150, "pinch")
    assert cd.remaining_ms(150, "fist") == 350


def test_state_machine_grace_tolerates_single_dropped_frame():
    sm = GestureStateMachine(stability_ms=lambda g: 300, grace_ms=120)
    fired = []
    for i, seen in enumerate(["fist"] * 4 + [None] + ["fist"] * 8):
        r = sm.update(seen, 0.9, i * 33.0, cooling_down=False)
        if r:
            fired.append(r)
    assert len(fired) == 1 and sum(sm.rejections.values()) == 0


def test_session_report_summary(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "session_report", Path(__file__).resolve().parent.parent / "scripts" / "session_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = tmp_path / "ev.jsonl"
    rows = [{"gesture_id": "fist", "confidence": 0.9, "duration_ms": 300, "timestamp": 10},
            {"gesture_id": "fist", "confidence": 0.8, "duration_ms": 320, "timestamp": 20},
            {"gesture_id": "wave", "confidence": 0.7, "duration_ms": 900, "timestamp": 30}]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\nbasura\n", encoding="utf-8")
    events = mod.load_events(path, since=15)
    assert [e["gesture_id"] for e in events] == ["fist", "wave"]
    report = mod.summarize(mod.load_events(path, None), {"fist": 4})
    assert "50%" in report and "no esperados" in report


def test_score_logger_writes_numbers_only(tmp_path):
    from app.diagnostics import ScoreLogger

    sim = Sim()
    sim.hold("fist", 100)
    path = tmp_path / "d" / "scores.jsonl"
    logger = ScoreLogger(path)
    logger.log([pose("fist")], 4 / 3, sim.engine)
    logger.log([], 4 / 3, sim.engine)
    logger.close()
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["hand"] is True and rows[0]["scores"]["fist"] > 0.6
    assert "ext" in rows[0] and rows[1]["hand"] is False

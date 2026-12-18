import json
import math
from pathlib import Path

import pytest

from actions.base_action import ActionContext, ActionError, CustomHotkeyAction, validate_keys
from app.settings import load_gesture_config
from engine.action_router import (
    MODE_ACTIVE,
    MODE_OBSERVE,
    ActionRouter,
    default_registry,
)
from engine.event_manager import EventManager, GestureEvent
from engine.gesture_engine import GestureEngine
from engine.profile_manager import ProfileManager
from tests.hand_factory import pose

ROOT = Path(__file__).resolve().parent.parent
PROFILES = ROOT / "profiles"


class FakeInput:
    def __init__(self):
        self.calls = []

    def hotkey(self, *keys):
        self.calls.append(("hotkey", keys))

    def press(self, key):
        self.calls.append(("press", key))

    def click(self, clicks=1):
        self.calls.append(("click", clicks))

    def scroll(self, amount):
        self.calls.append(("scroll", amount))


class FakeVolume:
    def __init__(self, level=0.5, mute=False):
        self.level, self.mute = level, mute

    def get_level(self):
        return self.level

    def set_level(self, v):
        self.level = v

    def get_mute(self):
        return self.mute

    def set_mute(self, m):
        self.mute = m


class FakeBrightness:
    def __init__(self, level=50.0):
        self.level = level

    def get_level(self):
        return self.level

    def set_level(self, v):
        self.level = v


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def ev(gid, kind="static", value=0.0):
    return GestureEvent(gid, 0.9, "right", 300, kind, 0.0, value=value)


@pytest.fixture
def setup(tmp_path):
    inp, vol, br = FakeInput(), FakeVolume(), FakeBrightness()
    clock = FakeClock()
    profiles = ProfileManager(PROFILES, tmp_path / "profiles", tmp_path / "settings.json")
    router = ActionRouter(
        default_registry(), profiles,
        lambda: ActionContext(inp, vol, br),
        log_path=tmp_path / "actions.jsonl",
        threaded=False, clock=clock,
    )
    return router, inp, vol, br, clock, tmp_path


def statuses(router):
    return [r.status for r in router.history]


# ------------------------------------------------------------ seguridad
def test_starts_in_observation_and_executes_nothing(setup):
    router, inp, vol, *_ = setup
    router.on_event(ev("open_palm"))
    router.on_event(ev("pinch"))
    router.on_event(ev("thumb_up"))
    assert inp.calls == [] and vol.level == 0.5
    assert statuses(router) == ["control", "observed", "observed"]


def test_actions_require_arming(setup):
    router, inp, *_ = setup
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("pinch"))
    assert inp.calls == [] and router.history[-1].status == "locked"
    router.on_event(ev("open_palm"))        # armar
    router.on_event(ev("pinch"))
    assert inp.calls == [("click", 1)]


def test_ok_sign_disarms_and_fist_does_nothing(setup):
    router, inp, *_ = setup
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    router.on_event(ev("fist"))
    assert router.armed and router.history[-1].status == "unmapped"
    router.on_event(ev("ok_sign"))
    router.on_event(ev("pinch"))
    assert inp.calls == [] and not router.armed


def test_arming_expires_after_inactivity(setup):
    router, inp, _, _, clock, _ = setup
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    clock.t += router.arm_timeout_s + 1
    router.on_event(ev("pinch"))
    assert inp.calls == [] and router.history[-1].status == "locked"


def test_rate_limit(setup):
    router, inp, _, _, clock, _ = setup
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    for _ in range(6):
        router.on_event(ev("two_fingers"))
    assert len(inp.calls) == 4
    assert statuses(router).count("rate_limited") == 2
    clock.t += 1.1
    router.on_event(ev("two_fingers"))
    assert len(inp.calls) == 5


def test_emergency_stop(setup):
    router, inp, *_ = setup
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    router.emergency_stop()
    router.on_event(ev("pinch"))
    assert router.mode == MODE_OBSERVE and not router.armed and inp.calls == []


def test_failsafe_exception_triggers_emergency_stop(setup):
    router, inp, *_ = setup

    class FailSafeException(Exception):
        pass

    def boom(clicks=1):
        raise FailSafeException("esquina")

    inp.click = boom
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    router.on_event(ev("pinch"))
    assert router.mode == MODE_OBSERVE
    assert router.history[-1].status == "failed" and "failsafe" in router.history[-1].message


def test_backend_error_is_reported_not_raised(setup):
    router, *_ = setup
    router._ctx = ActionContext(None, None, None)
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))
    router.on_event(ev("thumb_up"))
    assert router.history[-1].status == "failed"
    assert "volumen no disponible" in router.history[-1].message


# ------------------------------------------------------------- acciones
def armed(router):
    router.set_mode(MODE_ACTIVE)
    router.on_event(ev("open_palm"))


@pytest.mark.parametrize("gesture,expected", [
    ("two_fingers", ("hotkey", ("ctrl", "tab"))),
    ("swipe_right", ("hotkey", ("ctrl", "tab"))),
    ("swipe_left", ("hotkey", ("ctrl", "shift", "tab"))),
    ("wave", ("hotkey", ("alt", "tab"))),
    ("pinch", ("click", 1)),
    ("double_pinch", ("click", 2)),
    ("move_up", ("scroll", 600)),
    ("move_down", ("scroll", -600)),
])
def test_default_profile_actions(setup, gesture, expected):
    router, inp, *_ = setup
    armed(router)
    router.on_event(ev(gesture))
    assert inp.calls == [expected]


def test_volume_up_down_and_unmute(setup):
    router, _, vol, *_ = setup
    vol.mute = True
    armed(router)
    router.on_event(ev("thumb_up"))
    assert vol.level == pytest.approx(0.55) and vol.mute is False
    router.on_event(ev("thumb_down"))
    router.on_event(ev("thumb_down"))
    assert vol.level == pytest.approx(0.45)


def test_volume_is_clamped(setup):
    router, _, vol, *_ = setup
    vol.level = 0.98
    armed(router)
    router.on_event(ev("thumb_up"))
    assert vol.level == 1.0


def test_mute_toggle_in_multimedia_profile(setup):
    router, _, vol, *_ = setup
    router.profiles.set_active("multimedia")
    armed(router)
    router.on_event(ev("two_fingers"))
    assert vol.mute is True
    router.on_event(ev("two_fingers"))
    assert vol.mute is False


def test_presentation_profile(setup):
    router, inp, *_ = setup
    router.profiles.set_active("presentation")
    armed(router)
    router.on_event(ev("swipe_left"))
    router.on_event(ev("two_fingers"))
    assert inp.calls == [("press", "right"), ("press", "f5")]


def test_volume_knob_continuous_steps_bypass_rate_limit(setup):
    router, _, vol, *_ = setup
    armed(router)
    for _ in range(10):
        router.on_event(ev("knob_rotate", "continuous", +1))
    assert vol.level == pytest.approx(0.70)
    router.on_event(ev("knob_rotate", "continuous", -3))
    assert vol.level == pytest.approx(0.64)


def test_brightness_knob_in_productivity(setup):
    router, _, _, br, *_ = setup
    router.profiles.set_active("productivity")
    armed(router)
    router.on_event(ev("knob_rotate", "continuous", +2))
    assert br.level == pytest.approx(56)


def test_scroll_knob(setup):
    router, inp, *_ = setup
    router.profiles.set_mapping("knob_rotate", "scroll_knob", {"amount": 3})
    armed(router)
    router.on_event(ev("knob_rotate", "continuous", +2))   # derecha: baja la página
    router.on_event(ev("knob_rotate", "continuous", -1))
    assert inp.calls == [("scroll", -720), ("scroll", 360)]


def test_knob_and_discrete_actions_are_not_mixed(setup):
    router, inp, vol, *_ = setup
    router.profiles.set_mapping("knob_rotate", "next_tab")
    router.profiles.set_mapping("thumb_up", "volume_knob")
    armed(router)
    router.on_event(ev("knob_rotate", "continuous", +1))
    router.on_event(ev("thumb_up"))
    assert inp.calls == [] and vol.level == 0.5
    assert statuses(router)[-2:] == ["failed", "failed"]


def test_every_shipped_mapping_matches_gesture_kind():
    reg = default_registry()
    cfg = load_gesture_config(user_path=Path("/no/existe"))
    for path in PROFILES.glob("*.json"):
        for gesture, m in json.loads(path.read_text(encoding="utf-8"))["mappings"].items():
            action = reg.get(m["action"])
            if m["action"] != "none":
                assert action.continuous == (cfg.gestures[gesture].type == "continuous"), (path.name, gesture)


def test_hotkey_validation_blocks_unsafe_keys():
    assert validate_keys(["CTRL", "c"]) == ("ctrl", "c")
    for bad in (["ctrl", "powershell"], [], ["a"] * 5, "ctrl+c"):
        with pytest.raises(ActionError):
            validate_keys(bad)
    inp = FakeInput()
    r = CustomHotkeyAction().run(ActionContext(inp), {"keys": ["win", "r", "cmd"]})
    assert not r.ok and inp.calls == []


# -------------------------------------------------------------- perfiles
def test_all_shipped_profiles_are_valid():
    reg = default_registry()
    gestures = set(load_gesture_config(user_path=Path("/no/existe")).gestures)
    ids = set()
    for path in PROFILES.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        ids.add(data["id"])
        for gesture, m in data["mappings"].items():
            assert gesture in gestures, (path.name, gesture)
            assert m["action"] in reg, (path.name, m["action"])
    assert ids == {"default", "multimedia", "productivity", "presentation"}


def test_change_mapping_without_code_and_persist(setup):
    router, inp, _, _, _, tmp = setup
    router.profiles.set_mapping("two_fingers", "hotkey", {"keys": ["ctrl", "c"]})
    armed(router)
    router.on_event(ev("two_fingers"))
    assert inp.calls == [("hotkey", ("ctrl", "c"))]
    # Otra instancia lee la copia del usuario.
    pm = ProfileManager(PROFILES, tmp / "profiles", tmp / "settings.json")
    assert pm.mapping_for("two_fingers").params == {"keys": ["ctrl", "c"]}
    pm.reset_profile("default")
    assert pm.mapping_for("two_fingers").action == "next_tab"


def test_disable_gesture_mapping(setup):
    router, inp, *_ = setup
    router.profiles.set_enabled("pinch", False)
    armed(router)
    router.on_event(ev("pinch"))
    assert inp.calls == [] and router.history[-1].status == "disabled"


def test_active_profile_persists(setup):
    router, *_, tmp = setup
    router.profiles.set_active("presentation")
    pm = ProfileManager(PROFILES, tmp / "profiles", tmp / "settings.json")
    assert pm.active_id == "presentation"


def test_corrupt_user_profile_is_ignored(tmp_path):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "default.json").write_text("{roto", encoding="utf-8")
    pm = ProfileManager(PROFILES, tmp_path / "profiles", tmp_path / "settings.json")
    assert pm.mapping_for("pinch").action == "left_click"


def test_execution_log_written(setup):
    router, *_, tmp = setup
    armed(router)
    router.on_event(ev("pinch"))
    rows = [json.loads(x) for x in (tmp / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["action_id"] == "left_click" and rows[-1]["status"] == "executed"
    assert {"timestamp", "gesture_id", "profile", "mode", "message"} <= set(rows[-1])


def test_threaded_router_executes_off_thread(tmp_path):
    import threading
    import time

    seen = []

    class ThreadInput(FakeInput):
        def click(self, clicks=1):
            seen.append(threading.current_thread().name)

    profiles = ProfileManager(PROFILES, tmp_path / "p", tmp_path / "s.json")
    router = ActionRouter(default_registry(), profiles, lambda: ActionContext(ThreadInput()))
    try:
        router.set_mode(MODE_ACTIVE)
        router.on_event(ev("open_palm"))
        router.on_event(ev("pinch"))
        end = time.time() + 2
        while not seen and time.time() < end:
            time.sleep(0.01)
        assert seen == ["action-router"]
    finally:
        router.close()


# ------------------------------------------- separación reconocimiento/acción
def test_engine_and_router_are_decoupled_through_events(setup):
    router, inp, *_ = setup
    em = EventManager()
    em.subscribe(router.on_event)
    engine = GestureEngine(load_gesture_config(user_path=Path("/no/existe")), em)
    armed(router)
    t = 0.0
    while t < 600:
        engine.update([pose("two_fingers")], (640, 480), t)
        t += 33
    assert inp.calls == [("hotkey", ("ctrl", "tab"))]

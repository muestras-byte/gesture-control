"""Persistencia de ajustes y de la configuración de gestos (Sprint 4)."""

import json
from dataclasses import replace

from app.settings import (
    GESTURE_DEFINITIONS_PATH,
    Settings,
    load_gesture_config,
    load_settings,
    reset_gesture_config,
    save_gesture_config,
    save_settings,
)


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings()
    s.camera.index = 2
    s.camera.width, s.camera.height = 1280, 720
    s.tracking.filter_beta = 12.0
    s.tracking.mirror = False
    s.app.require_arming = False
    s.app.arm_timeout_s = 40.0
    save_settings(s, path)
    loaded = load_settings(path)
    assert loaded.camera.index == 2
    assert (loaded.camera.width, loaded.camera.height) == (1280, 720)
    assert loaded.tracking.filter_beta == 12.0
    assert loaded.tracking.mirror is False
    assert loaded.app.require_arming is False
    assert loaded.app.arm_timeout_s == 40.0


def test_save_keeps_active_profile(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"active_profile": "multimedia"}), encoding="utf-8")
    save_settings(Settings(), path)
    assert json.loads(path.read_text(encoding="utf-8"))["active_profile"] == "multimedia"


def test_invalid_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"camera": {"index": "abc", "width": 800},
                                "tracking": "nada"}), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.camera.index == Settings().camera.index
    assert loaded.camera.width == 800
    assert loaded.tracking.filter_beta == Settings().tracking.filter_beta


def test_missing_or_corrupt_file(tmp_path):
    assert load_settings(tmp_path / "no.json").camera.index == 0
    bad = tmp_path / "bad.json"
    bad.write_text("{no es json", encoding="utf-8")
    assert load_settings(bad).camera.index == 0


def test_gesture_config_save_and_reset(tmp_path):
    user = tmp_path / "gesture_definitions.json"
    cfg = load_gesture_config(GESTURE_DEFINITIONS_PATH, user)
    g = cfg.gestures["fist"]
    cfg.gestures["fist"] = replace(g, enabled=False, min_confidence=0.8, cooldown_ms=1500.0)
    save_gesture_config(cfg, user)
    again = load_gesture_config(GESTURE_DEFINITIONS_PATH, user)
    assert again.gestures["fist"].enabled is False
    assert again.gestures["fist"].min_confidence == 0.8
    assert again.gestures["fist"].cooldown_ms == 1500.0
    assert again.gestures["open_palm"].enabled is True
    restored = reset_gesture_config(user)
    assert not user.exists()
    assert restored.gestures["fist"].enabled is True

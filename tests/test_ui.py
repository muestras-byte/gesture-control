"""Pruebas de humo de la interfaz (Sprint 4), sin cámara y sin pantalla real."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from app.controller import AppController
    from app.settings import load_settings
    from ui.main_window import MainWindow

    ctrl = AppController(load_settings())
    win = MainWindow(ctrl, use_tray=False)
    yield app, ctrl, win, tmp_path
    win.quit_app()


def test_all_pages_build(app_env):
    app, ctrl, win, _ = app_env
    win.show()
    for i in range(win.nav.count()):
        win.nav.setCurrentRow(i)
        app.processEvents()
    assert win.stack.count() == 6
    assert not ctrl.running            # la cámara nunca arranca sola
    assert win.mapping.table.rowCount() == len(ctrl.gesture_config.gestures)


def test_assign_action_from_ui_persists(app_env):
    _, ctrl, win, tmp = app_env
    page = win.mapping
    row = next(i for i, r in enumerate(page._rows) if r[0] == "index_pointing")
    _gid, _en, combo, _ed = page._rows[row]
    combo.setCurrentIndex(combo.findData("screenshot"))
    assert ctrl.router.profiles.mapping_for("index_pointing").action == "screenshot"
    assert (tmp / "GestureControl" / "profiles" / "default.json").is_file()


def test_custom_hotkey_validated_in_ui(app_env):
    _, ctrl, win, _ = app_env
    page = win.mapping
    row = next(i for i, r in enumerate(page._rows) if r[0] == "fist")
    _gid, _en, combo, editor = page._rows[row]
    combo.setCurrentIndex(combo.findData("hotkey"))
    edit = editor._widgets["keys"]
    edit.setText("ctrl+shift+t")
    page._save_row(row)
    assert ctrl.router.profiles.mapping_for("fist").params == {"keys": ["ctrl", "shift", "t"]}
    edit.setText("win+powershell")
    page._save_row(row)
    assert ctrl.router.profiles.mapping_for("fist").params == {"keys": ["ctrl", "shift", "t"]}
    assert "No guardado" in page.status.text()


def test_knob_only_offers_continuous_actions(app_env):
    _, ctrl, win, _ = app_env
    page = win.mapping
    row = next(i for i, r in enumerate(page._rows) if r[0] == "knob_rotate")
    combo = page._rows[row][2]
    ids = {combo.itemData(i) for i in range(combo.count())} - {None}
    assert ids == {"none", "volume_knob", "brightness_knob", "scroll_knob"}
    pinch_combo = next(r[2] for r in page._rows if r[0] == "pinch")
    pinch_ids = {pinch_combo.itemData(i) for i in range(pinch_combo.count())} - {None}
    assert "volume_knob" not in pinch_ids and len(pinch_ids) > 40


def test_gesture_library_save_applies_and_persists(app_env):
    _, ctrl, win, tmp = app_env
    lib = win.library
    row = next(r for r in lib._rows if r[0] == "index_pointing")
    row[1].setChecked(False)
    row[4].setValue(1200)
    lib._save()
    assert ctrl.gesture_config.gestures["index_pointing"].enabled is False
    assert ctrl.gesture_config.gestures["index_pointing"].cooldown_ms == 1200
    assert (tmp / "GestureControl" / "gesture_definitions.json").is_file()


def test_settings_page_saves(app_env):
    _, ctrl, win, tmp = app_env
    page = win.settings_page
    page.beta.setValue(12.0)
    page.require_arming.setChecked(False)
    page.save()
    from app.settings import load_settings

    s = load_settings()
    assert s.tracking.filter_beta == 12.0 and s.app.require_arming is False
    assert ctrl.router.require_arming is False


def test_tray_icon_draws():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from ui.tray_manager import make_icon

    assert not make_icon(True).isNull()


def test_controller_delivers_frames_and_hot_swaps_engine(app_env):
    """Simula el hilo de procesamiento: el panel recibe estado y puntuaciones."""
    import numpy as np

    from app.application import build_engine
    from perception.frame_processor import FrameResult
    from perception.landmark_processor import TrackingStatus
    from tests.hand_factory import pose

    app, ctrl, win, _ = app_env
    got = []
    ctrl.frame_updated.connect(got.append)
    ctrl.engine = build_engine(ctrl.settings, ctrl.gesture_config)
    img = np.zeros((480, 640, 3), np.uint8)
    for i in range(3):
        ctrl._on_result(FrameResult(img, i, [pose("open_palm")], TrackingStatus.TRACKING,
                                    30.0, 10.0, 20.0, 100.0, 0))
    app.processEvents()
    assert len(got) == 1                       # fotogramas acumulados se entregan juntos
    assert got[0].scores["open_palm"] > 0.8
    old = ctrl.engine
    ctrl.update_gesture_config(ctrl.gesture_config)
    assert ctrl.engine is not old              # nuevo motor sin apagar la cámara


def test_quit_from_tray_with_hidden_window_shuts_down(app_env):
    """Bug real: con la ventana oculta en la bandeja, Salir no apagaba la cámara."""
    _, ctrl, win, _ = app_env
    stopped = []
    ctrl.stop = lambda: stopped.append(True)   # simula la cámara encendida
    win.hide()
    win.quit_app()
    assert stopped and ctrl._shut_down

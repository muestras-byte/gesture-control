import time

import pytest

from perception.camera_manager import CameraError, CameraManager, CameraState, list_cameras
from tests.fakes import FakeCapture, FakeFactory


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_list_cameras_returns_only_working_devices_and_releases_all():
    good0, broken1, good2 = FakeCapture(), FakeCapture(frames=0), FakeCapture()
    factory = FakeFactory({0: good0, 1: broken1, 2: good2, 3: RuntimeError("driver")})
    assert list_cameras(5, factory) == [0, 2]
    assert all(dev.released for _, dev in factory.created)


def test_start_captures_frames_in_background_thread():
    cap = FakeCapture()
    cam = CameraManager(0, factory=FakeFactory({0: cap}))
    cam.start()
    try:
        assert cam.state is CameraState.RUNNING
        f1 = cam.get_latest(timeout=1.0)
        assert f1 is not None and f1.image.shape == (48, 64, 3)
        f2 = cam.get_latest(newer_than=f1.frame_id, timeout=1.0)
        assert f2 is not None and f2.frame_id > f1.frame_id
        assert cam._thread.name == "camera-0"
    finally:
        cam.stop()


def test_stop_releases_device_and_is_idempotent():
    cap = FakeCapture()
    cam = CameraManager(0, factory=FakeFactory({0: cap}))
    cam.start()
    cam.get_latest(timeout=1.0)
    cam.stop()
    assert cap.released
    assert cam.state is CameraState.STOPPED
    assert cam._thread is None
    cam.stop()  # segunda llamada no falla
    assert cam.get_latest(timeout=0.05) is None


def test_context_manager_releases_on_exit():
    cap = FakeCapture()
    with CameraManager(0, factory=FakeFactory({0: cap})) as cam:
        assert cam.get_latest(timeout=1.0) is not None
    assert cap.released


def test_open_failure_raises_and_releases():
    cap = FakeCapture(opened=False)
    cam = CameraManager(0, factory=FakeFactory({0: cap}))
    with pytest.raises(CameraError, match="No se pudo abrir"):
        cam.start()
    assert cap.released
    assert cam.state is CameraState.ERROR
    assert "cámara 0" in cam.error


def test_factory_exception_is_wrapped():
    cam = CameraManager(1, factory=FakeFactory({1: RuntimeError("sin driver")}))
    with pytest.raises(CameraError, match="sin driver"):
        cam.start()
    assert cam.state is CameraState.ERROR


def test_consecutive_read_failures_put_camera_in_error_and_release():
    cap = FakeCapture(fail_after=3)
    cam = CameraManager(0, max_consecutive_failures=5, factory=FakeFactory({0: cap}))
    cam.start()
    assert wait_for(lambda: cam.state is CameraState.ERROR)
    assert wait_for(lambda: cap.released)
    assert "dejó de entregar" in cam.error
    cam.stop()
    assert cam.state is CameraState.ERROR  # stop no oculta el error


def test_read_exception_is_handled():
    cap = FakeCapture(raise_on_read=True)
    cam = CameraManager(0, max_consecutive_failures=3, factory=FakeFactory({0: cap}))
    cam.start()
    assert wait_for(lambda: cam.state is CameraState.ERROR)
    assert "desconectado" in cam.error
    cam.stop()
    assert cap.released


def test_restart_after_error_clears_error():
    caps = {0: FakeCapture(opened=False)}
    factory = FakeFactory(caps)
    cam = CameraManager(0, factory=factory)
    with pytest.raises(CameraError):
        cam.start()
    caps[0] = FakeCapture()
    cam.start()
    assert cam.state is CameraState.RUNNING and cam.error is None
    cam.stop()


def test_select_switches_camera_while_running():
    cap0, cap1 = FakeCapture(), FakeCapture()
    cam = CameraManager(0, factory=FakeFactory({0: cap0, 1: cap1}))
    cam.start()
    cam.select(1)
    assert cap0.released
    assert cam.is_running and cam.index == 1
    assert cam.get_latest(timeout=1.0) is not None
    cam.stop()
    assert cap1.released


def test_resolution_and_buffer_are_configured():
    import cv2

    cap = FakeCapture()
    cam = CameraManager(0, width=1280, height=720, fps=30, factory=FakeFactory({0: cap}))
    cam.start()
    cam.stop()
    assert cap.props[cv2.CAP_PROP_FRAME_WIDTH] == 1280
    assert cap.props[cv2.CAP_PROP_FRAME_HEIGHT] == 720
    assert cap.props[cv2.CAP_PROP_BUFFERSIZE] == 1

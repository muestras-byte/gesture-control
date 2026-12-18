"""Pérdida de seguimiento y bucle de percepción (sin cámara ni modelo reales)."""

import threading

import numpy as np
import pytest

from perception.camera_manager import CameraError, CameraManager
from perception.frame_processor import FrameProcessor, PerformanceMeter
from perception.landmark_processor import TrackingMonitor, TrackingStatus
from tests.fakes import FakeCapture, FakeClock, FakeFactory, ScriptedTracker


# ---------------------------------------------------------------- monitor
def test_monitor_transitions_tracking_lost_no_hand():
    m = TrackingMonitor(lost_timeout_ms=500)
    assert m.update(False, 0) is TrackingStatus.NO_HAND
    assert m.update(True, 100) is TrackingStatus.TRACKING
    assert m.update(False, 200) is TrackingStatus.LOST
    assert m.update(False, 500) is TrackingStatus.LOST
    assert m.update(False, 600) is TrackingStatus.NO_HAND
    assert m.losses == 1


def test_monitor_counts_recovery_after_loss_but_not_first_detection():
    m = TrackingMonitor(lost_timeout_ms=300)
    m.update(True, 0)
    assert m.recoveries == 0
    m.update(False, 50)
    m.update(False, 1000)  # NO_HAND: la mano salió del encuadre
    assert m.update(True, 1100) is TrackingStatus.TRACKING
    assert m.recoveries == 1


def test_monitor_brief_occlusion_recovers_from_lost():
    m = TrackingMonitor(lost_timeout_ms=500)
    m.update(True, 0)
    m.update(False, 100)
    assert m.update(True, 150) is TrackingStatus.TRACKING
    assert m.recoveries == 1


def test_monitor_tracking_duration():
    m = TrackingMonitor()
    m.update(True, 1000)
    m.update(True, 1500)
    assert m.tracking_duration_ms(1800) == 800
    m.update(False, 1900)
    assert m.tracking_duration_ms(2000) == 0


# ------------------------------------------------------------ performance
def test_performance_meter_fps_and_avg():
    pm = PerformanceMeter(window=10)
    for i in range(11):
        pm.tick(i * 0.05, processing_ms=10 + i)
    assert pm.fps == pytest.approx(20.0)
    assert pm.avg_processing_ms == pytest.approx(sum(range(11, 21)) / 10)


# --------------------------------------------------------- process_frame
def make_processor(script, clock, mirror=True):
    cam = CameraManager(0, factory=FakeFactory({0: FakeCapture()}))
    return FrameProcessor(cam, ScriptedTracker(script), mirror=mirror,
                          lost_timeout_ms=500, clock=clock)


def test_process_frame_reports_loss_and_recovery():
    clock = FakeClock()
    proc = make_processor([True, True, False, False, False, True], clock)
    img = np.zeros((4, 6, 3), dtype=np.uint8)
    statuses = []
    for i in range(6):
        statuses.append(proc.process_frame(img, i, clock()).status)
        clock.advance(0.3)
    assert statuses == [
        TrackingStatus.TRACKING, TrackingStatus.TRACKING,
        TrackingStatus.LOST,      # 300 ms sin mano < timeout
        TrackingStatus.NO_HAND,   # 600 ms >= timeout
        TrackingStatus.NO_HAND,
        TrackingStatus.TRACKING,
    ]
    assert proc.monitor.recoveries == 1
    assert proc.stats.frames == 6 and proc.stats.frames_with_hand == 3


def test_process_frame_mirrors_image():
    clock = FakeClock()
    proc = make_processor([True], clock, mirror=True)
    img = np.zeros((2, 3, 3), dtype=np.uint8)
    img[:, 0] = 255
    out = proc.process_frame(img, 1, clock())
    assert out.image[0, 2, 0] == 255 and out.image[0, 0, 0] == 0
    assert out.hands and out.hands[0].points.shape == (21, 3)


def test_smoother_resets_after_hand_lost():
    clock = FakeClock()
    proc = make_processor([True, False], clock)
    img = np.zeros((2, 2, 3), dtype=np.uint8)
    proc.process_frame(img, 1, clock())
    assert proc.smoother._state is not None
    out = proc.process_frame(img, 2, clock())
    assert out.hands == [] and proc.smoother._state is None


# ------------------------------------------------------------ hilo real
def test_processor_thread_delivers_results_and_releases_everything():
    cap = FakeCapture()
    cam = CameraManager(0, factory=FakeFactory({0: cap}))
    tracker = ScriptedTracker(default=True)
    got = threading.Event()
    results = []

    def on_result(r):
        results.append(r)
        if len(results) >= 5:
            got.set()

    proc = FrameProcessor(cam, tracker, on_result=on_result)
    proc.start()
    assert got.wait(2.0)
    proc.stop()
    assert cap.released and tracker.closed and not proc.is_running
    assert all(r.status is TrackingStatus.TRACKING for r in results)
    ids = [r.frame_id for r in results]
    assert ids == sorted(set(ids))  # nunca se procesa el mismo fotograma dos veces


def test_processor_start_fails_cleanly_when_camera_unavailable():
    cam = CameraManager(0, factory=FakeFactory({0: FakeCapture(opened=False)}))
    tracker = ScriptedTracker()
    proc = FrameProcessor(cam, tracker)
    with pytest.raises(CameraError):
        proc.start()
    assert tracker.closed and not proc.is_running


def test_processor_reports_camera_failure_via_callback():
    cap = FakeCapture(fail_after=3)
    cam = CameraManager(0, max_consecutive_failures=3, factory=FakeFactory({0: cap}))
    errors = []
    done = threading.Event()
    proc = FrameProcessor(cam, ScriptedTracker(),
                          on_error=lambda m: (errors.append(m), done.set()))
    proc.start()
    assert done.wait(3.0)
    proc.stop()
    assert "dejó de entregar" in errors[0]
    assert cap.released

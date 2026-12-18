"""Bucle de percepción: cámara -> MediaPipe -> landmarks procesados.

Corre en su propio hilo, separado del hilo de captura y del hilo de la
interfaz. Entrega un FrameResult por fotograma procesado mediante un callback.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

import numpy as np

from perception.camera_manager import CameraManager
from perception.landmark_processor import (
    HandLandmarks,
    OneEuroSmoother,
    TrackingMonitor,
    TrackingStatus,
)

log = logging.getLogger(__name__)
perf_log = logging.getLogger("gesture_control.performance")


class Tracker(Protocol):
    def open(self) -> None: ...
    def close(self) -> None: ...
    def process(self, frame_bgr: np.ndarray, timestamp_ms: int) -> list[HandLandmarks]: ...


@dataclass(frozen=True)
class FrameResult:
    image: np.ndarray            # fotograma BGR (espejado si mirror=True)
    frame_id: int
    hands: list[HandLandmarks]   # suavizados
    status: TrackingStatus
    fps: float                   # fotogramas procesados por segundo
    processing_ms: float         # tiempo de inferencia + procesamiento de este fotograma
    latency_ms: float            # desde la captura hasta tener el resultado
    tracking_duration_ms: float
    recoveries: int


class PerformanceMeter:
    """FPS y tiempo de procesamiento sobre una ventana deslizante."""

    def __init__(self, window: int = 30) -> None:
        self._times: deque[float] = deque(maxlen=window)
        self._proc: deque[float] = deque(maxlen=window)

    def tick(self, now: float, processing_ms: float) -> None:
        self._times.append(now)
        self._proc.append(processing_ms)

    @property
    def fps(self) -> float:
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else 0.0

    @property
    def avg_processing_ms(self) -> float:
        return sum(self._proc) / len(self._proc) if self._proc else 0.0

    def reset(self) -> None:
        self._times.clear()
        self._proc.clear()


@dataclass
class SessionStats:
    frames: int = 0
    frames_with_hand: int = 0
    started_at: float = field(default_factory=time.monotonic)

    @property
    def detection_rate(self) -> float:
        return self.frames_with_hand / self.frames if self.frames else 0.0


class FrameProcessor:
    def __init__(
        self,
        camera: CameraManager,
        tracker: Tracker,
        on_result: Optional[Callable[[FrameResult], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        mirror: bool = True,
        filter_min_cutoff: float = 1.5,
        filter_beta: float = 8.0,
        lost_timeout_ms: int = 500,
        perf_log_interval_s: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.camera = camera
        self.tracker = tracker
        self.on_result = on_result
        self.on_error = on_error
        self.mirror = mirror
        self.smoother = OneEuroSmoother(filter_min_cutoff, filter_beta)
        self.monitor = TrackingMonitor(lost_timeout_ms=lost_timeout_ms)
        self.meter = PerformanceMeter()
        self.stats = SessionStats()
        self.perf_log_interval_s = perf_log_interval_s
        self._clock = clock
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_perf_log = 0.0

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Abre el modelo y la cámara y lanza el hilo de procesamiento.

        Lanza ModelNotFoundError o CameraError si algo falla, sin dejar la
        cámara abierta.
        """
        if self.is_running:
            return
        self.tracker.open()
        try:
            self.camera.start()
        except Exception:
            self.tracker.close()
            raise
        self.smoother.reset()
        self.monitor.reset()
        self.meter.reset()
        self.stats = SessionStats()
        self._last_perf_log = self._clock()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="frame-processor", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """Detiene el procesamiento y libera cámara y modelo. Idempotente."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        self._thread = None
        self.camera.stop()
        self.tracker.close()
        self._log_summary()

    def process_frame(self, image: np.ndarray, frame_id: int, captured_at: float) -> FrameResult:
        """Procesa un fotograma. Separado del bucle para poder probarlo."""
        t0 = self._clock()
        if self.mirror:
            image = np.ascontiguousarray(image[:, ::-1])
        now_ms = t0 * 1000.0
        hands = self.tracker.process(image, int(now_ms))
        smoothed = [self.smoother.update(hands[0], t0)] + hands[1:] if hands else []
        if not hands:
            self.smoother.reset()
        status = self.monitor.update(bool(hands), now_ms)
        t1 = self._clock()
        processing_ms = (t1 - t0) * 1000.0
        self.meter.tick(t1, processing_ms)
        self.stats.frames += 1
        if hands:
            self.stats.frames_with_hand += 1
        return FrameResult(
            image=image,
            frame_id=frame_id,
            hands=smoothed,
            status=status,
            fps=self.meter.fps,
            processing_ms=processing_ms,
            latency_ms=(t1 - captured_at) * 1000.0,
            tracking_duration_ms=self.monitor.tracking_duration_ms(t1 * 1000.0),
            recoveries=self.monitor.recoveries,
        )

    # -------------------------------------------------------------- internos
    def _run(self) -> None:
        last_id = -1
        while not self._stop_event.is_set():
            frame = self.camera.get_latest(newer_than=last_id, timeout=0.5)
            if frame is None:
                if not self.camera.is_running:
                    self._report_error(self.camera.error or "La cámara se detuvo")
                    break
                continue
            last_id = frame.frame_id
            try:
                result = self.process_frame(frame.image, frame.frame_id, frame.timestamp)
            except Exception as exc:
                log.exception("Error procesando el fotograma %d", frame.frame_id)
                self._report_error(f"Error de procesamiento: {exc}")
                break
            if self.on_result is not None:
                self.on_result(result)
            self._maybe_log_perf()

    def _report_error(self, message: str) -> None:
        log.error(message)
        if self.on_error is not None:
            self.on_error(message)

    def _maybe_log_perf(self) -> None:
        now = self._clock()
        if now - self._last_perf_log >= self.perf_log_interval_s:
            self._last_perf_log = now
            perf_log.info(
                "fps=%.1f proc_ms=%.1f estado=%s deteccion=%.0f%% recuperaciones=%d",
                self.meter.fps,
                self.meter.avg_processing_ms,
                self.monitor.status.value,
                self.stats.detection_rate * 100,
                self.monitor.recoveries,
            )

    def _log_summary(self) -> None:
        if self.stats.frames:
            perf_log.info(
                "resumen sesión: fotogramas=%d con_mano=%d (%.0f%%) pérdidas=%d recuperaciones=%d",
                self.stats.frames,
                self.stats.frames_with_hand,
                self.stats.detection_rate * 100,
                self.monitor.losses,
                self.monitor.recoveries,
            )

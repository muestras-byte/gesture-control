"""Captura de cámara en un hilo independiente.

CameraManager abre la webcam con OpenCV, lee fotogramas en un hilo propio y
conserva solo el más reciente (los consumidores lentos nunca acumulan retraso).
La fuente de captura es inyectable para poder probar sin hardware.
"""

from __future__ import annotations

import enum
import logging
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

import numpy as np

log = logging.getLogger(__name__)


class CaptureDevice(Protocol):
    """Subconjunto de cv2.VideoCapture que utiliza CameraManager."""

    def isOpened(self) -> bool: ...
    def read(self) -> tuple[bool, Optional[np.ndarray]]: ...
    def release(self) -> None: ...
    def set(self, prop_id: int, value: float) -> bool: ...


CaptureFactory = Callable[[int], CaptureDevice]


class CameraError(RuntimeError):
    """Error al abrir o leer la cámara."""


class CameraState(enum.Enum):
    STOPPED = "stopped"
    RUNNING = "running"
    ERROR = "error"


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR, uint8
    frame_id: int
    timestamp: float  # time.monotonic() al capturar


def default_backend() -> int:
    import cv2

    # DirectShow abre la webcam mucho más rápido que MSMF en la mayoría de equipos Windows.
    return cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY


def opencv_capture_factory(backend: Optional[int] = None) -> CaptureFactory:
    import cv2

    chosen = default_backend() if backend is None else backend

    def factory(index: int) -> CaptureDevice:
        return cv2.VideoCapture(index, chosen)

    return factory


def list_cameras(
    max_index: int = 5, factory: Optional[CaptureFactory] = None
) -> list[int]:
    """Devuelve los índices de cámara que abren y entregan al menos un fotograma."""
    factory = factory or opencv_capture_factory()
    found: list[int] = []
    for index in range(max_index):
        cap = None
        try:
            cap = factory(index)
            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None:
                    found.append(index)
        except Exception:  # un índice problemático no debe abortar la búsqueda
            log.debug("Fallo al sondear la cámara %d", index, exc_info=True)
        finally:
            if cap is not None:
                cap.release()
    return found


class CameraManager:
    def __init__(
        self,
        index: int = 0,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        max_consecutive_failures: int = 30,
        factory: Optional[CaptureFactory] = None,
        fourcc: str = "",
    ) -> None:
        self.fourcc = fourcc
        self.index = index
        self.width = width
        self.height = height
        self.fps = fps
        self.max_consecutive_failures = max_consecutive_failures
        self._factory = factory or opencv_capture_factory()

        self._cap: Optional[CaptureDevice] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._cond = threading.Condition()
        self._latest: Optional[Frame] = None
        self._frame_counter = 0
        self._state = CameraState.STOPPED
        self._error: Optional[str] = None

    # ------------------------------------------------------------------ estado
    @property
    def state(self) -> CameraState:
        return self._state

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def is_running(self) -> bool:
        return self._state is CameraState.RUNNING

    # ------------------------------------------------------------- ciclo vida
    def select(self, index: int) -> None:
        """Cambia la cámara. Si estaba capturando, reinicia con la nueva."""
        was_running = self.is_running
        if was_running:
            self.stop()
        self.index = index
        if was_running:
            self.start()

    def start(self) -> None:
        if self.is_running:
            return
        self._error = None
        try:
            cap = self._factory(self.index)
        except Exception as exc:
            self._fail(f"No se pudo crear la captura para la cámara {self.index}: {exc}")
            raise CameraError(self._error) from exc

        if not cap.isOpened():
            cap.release()
            self._fail(
                f"No se pudo abrir la cámara {self.index}. Verifica que esté conectada, "
                "que ninguna otra aplicación la esté usando y que Windows permita el "
                "acceso a la cámara para aplicaciones de escritorio."
            )
            raise CameraError(self._error)

        self._configure(cap)
        self._cap = cap
        self._stop_event.clear()
        with self._cond:
            self._latest = None
        self._state = CameraState.RUNNING
        self._thread = threading.Thread(
            target=self._run, name=f"camera-{self.index}", daemon=True
        )
        self._thread.start()
        log.info("Cámara %d iniciada", self.index)

    def stop(self, timeout: float = 2.0) -> None:
        """Detiene el hilo y libera el dispositivo. Seguro de llamar varias veces."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
            if thread.is_alive():
                log.warning("El hilo de captura no terminó en %.1fs", timeout)
        self._thread = None
        self._release()
        if self._state is not CameraState.ERROR:
            self._state = CameraState.STOPPED
        with self._cond:
            self._latest = None
            self._cond.notify_all()

    def __enter__(self) -> "CameraManager":
        self.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.stop()

    # ---------------------------------------------------------------- lectura
    def get_latest(
        self, newer_than: int = -1, timeout: Optional[float] = None
    ) -> Optional[Frame]:
        """Devuelve el último fotograma con frame_id > newer_than.

        Espera hasta `timeout` segundos; devuelve None si no llega ninguno o si
        la cámara se detiene.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while True:
                frame = self._latest
                if frame is not None and frame.frame_id > newer_than:
                    return frame
                if not self.is_running:
                    return None
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return None
                self._cond.wait(remaining)

    # -------------------------------------------------------------- internos
    def _configure(self, cap: CaptureDevice) -> None:
        import cv2

        if self.fourcc and len(self.fourcc) == 4:
            # Debe ir antes de la resolución para que DirectShow lo respete.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*self.fourcc))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        # Búfer mínimo: preferimos el fotograma más nuevo a uno encolado.
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def _run(self) -> None:
        failures = 0
        cap = self._cap
        while not self._stop_event.is_set() and cap is not None:
            try:
                ok, image = cap.read()
            except Exception as exc:  # p. ej. dispositivo desconectado
                log.exception("Error leyendo la cámara")
                ok, image = False, None
                last_exc: Optional[Exception] = exc
            else:
                last_exc = None

            if not ok or image is None:
                failures += 1
                if failures >= self.max_consecutive_failures:
                    detail = f": {last_exc}" if last_exc else ""
                    self._fail(
                        f"La cámara {self.index} dejó de entregar imágenes{detail}"
                    )
                    break
                time.sleep(0.01)
                continue

            failures = 0
            self._frame_counter += 1
            frame = Frame(image=image, frame_id=self._frame_counter, timestamp=time.monotonic())
            with self._cond:
                self._latest = frame
                self._cond.notify_all()

        self._release()
        with self._cond:
            self._cond.notify_all()

    def _release(self) -> None:
        cap, self._cap = self._cap, None
        if cap is not None:
            try:
                cap.release()
                log.info("Cámara %d liberada", self.index)
            except Exception:
                log.exception("Error liberando la cámara")

    def _fail(self, message: str) -> None:
        self._error = message
        self._state = CameraState.ERROR
        log.error(message)

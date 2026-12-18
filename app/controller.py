"""Controlador de la aplicación: une cámara, motor de gestos y acciones.

La interfaz solo habla con este objeto mediante señales Qt; el procesamiento
de cámara y gestos corre en hilos propios y nunca bloquea la ventana.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal, Slot

from app.application import build_engine, build_processor, build_router
from app.settings import GestureConfig, Settings, load_gesture_config, save_settings
from engine.action_router import MODE_ACTIVE, MODE_OBSERVE, ExecutionRecord
from engine.event_manager import GestureEvent
from engine.gesture_engine import EngineSnapshot, GestureEngine
from perception.camera_manager import CameraError
from perception.frame_processor import FrameProcessor, FrameResult
from perception.hand_tracker import ModelNotFoundError

log = logging.getLogger(__name__)


@dataclass
class Stats:
    recognized: int = 0
    executed: int = 0
    rejected: int = 0
    failed: int = 0
    avg_processing_ms: float = 0.0
    fps: float = 0.0


@dataclass(frozen=True)
class FrameUpdate:
    result: FrameResult
    snapshot: EngineSnapshot
    events: list[GestureEvent] = field(default_factory=list)
    scores: dict = field(default_factory=dict)   # puntuación de cada postura (diagnóstico)


class AppController(QObject):
    frame_updated = Signal(object)      # FrameUpdate (último disponible)
    running_changed = Signal(bool)
    mode_changed = Signal(str)
    pointer_changed = Signal(bool)
    action_recorded = Signal(object)    # ExecutionRecord
    error = Signal(str)

    def __init__(self, settings: Settings, gesture_config: Optional[GestureConfig] = None) -> None:
        super().__init__()
        self.settings = settings
        self.gesture_config = gesture_config or load_gesture_config()
        self.router = build_router(settings)
        self.router.add_listener(self._on_record)
        self.stats = Stats()
        self.engine: Optional[GestureEngine] = None
        self._processor: Optional[FrameProcessor] = None
        self._latest: Optional[FrameUpdate] = None
        self._latest_lock = threading.Lock()
        self.score_logger = None
        self._internal_update.connect(self._deliver, Qt.QueuedConnection)
        self._internal_error.connect(self._on_processing_error, Qt.QueuedConnection)
        self._internal_record.connect(self.action_recorded.emit, Qt.QueuedConnection)
        self.action_recorded.connect(self.count_record)
        self._internal_pointer.connect(self.pointer_changed.emit, Qt.QueuedConnection)
        self.router.add_pointer_listener(self._on_pointer_mode)

    # Señales internas para cruzar de los hilos de trabajo al hilo de la interfaz.
    _internal_update = Signal()
    _internal_error = Signal(str)
    _internal_record = Signal(object)
    _internal_pointer = Signal(bool)

    # ------------------------------------------------------------- estado
    @property
    def running(self) -> bool:
        return self._processor is not None and self._processor.is_running

    @property
    def mode(self) -> str:
        return self.router.mode

    @property
    def armed(self) -> bool:
        return self.router.armed

    @property
    def pointer_active(self) -> bool:
        return self.router.pointer_active

    def set_pointer(self, active: bool) -> None:
        """Botón de la interfaz. Entrar exige acciones activas y la cámara encendida."""
        if active and (not self.running or self.router.mode != MODE_ACTIVE):
            return
        self.router.set_pointer(active, "botón de la interfaz")

    def _on_pointer_mode(self, active: bool) -> None:
        engine = self.engine
        if engine is not None:
            engine.request_pointer_mode(active)
        self._internal_pointer.emit(active)

    # ------------------------------------------------------------ control
    def start(self) -> bool:
        """Enciende la cámara y el reconocimiento. Devuelve False si falla."""
        if self.running:
            return True
        self.engine = build_engine(self.settings, self.gesture_config)
        self.engine.events.subscribe(self.router.on_event)
        self._processor = build_processor(
            self.settings, on_result=self._on_result, on_error=self._internal_error.emit
        )
        try:
            self._processor.start()
        except (ModelNotFoundError, CameraError) as exc:
            self._processor = None
            self.engine = None
            self.error.emit(str(exc))
            self.running_changed.emit(False)
            return False
        self.running_changed.emit(True)
        return True

    def stop(self) -> None:
        """Apaga la cámara de inmediato (también sirve como pausa)."""
        self.router.set_pointer(False, "cámara apagada")
        proc, self._processor = self._processor, None
        if proc is not None:
            proc.stop()
        self.engine = None
        with self._latest_lock:
            self._latest = None
        self.running_changed.emit(False)

    def set_mode(self, mode: str) -> None:
        self.router.set_mode(mode)
        self.mode_changed.emit(mode)

    def toggle_mode(self) -> None:
        self.set_mode(MODE_OBSERVE if self.router.mode == MODE_ACTIVE else MODE_ACTIVE)

    def emergency_stop(self) -> None:
        self.router.emergency_stop("botón de la interfaz")
        self.mode_changed.emit(self.router.mode)

    def update_gesture_config(self, config: GestureConfig) -> None:
        """Aplica una nueva configuración de gestos; si la cámara está activa,
        reemplaza el motor sin apagarla."""
        self.gesture_config = config
        if self.engine is not None:
            engine = build_engine(self.settings, config)
            engine.events.subscribe(self.router.on_event)
            engine.set_pointer_mode(self.router.pointer_active)
            self.engine = engine

    def apply_settings(self) -> None:
        """Guarda los ajustes. Los de cámara se aplican al volver a iniciar."""
        save_settings(self.settings)
        self.router.require_arming = self.settings.app.require_arming
        self.router.arm_timeout_s = self.settings.app.arm_timeout_s

    def shutdown(self) -> None:
        """Apaga todo. Se puede llamar varias veces."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        self.stop()
        self.router.emergency_stop("cierre de la aplicación")
        self.router.close()
        if self.score_logger is not None:
            self.score_logger.close()
            self.score_logger = None

    # --------------------------------------------- hilo de procesamiento
    def _on_result(self, result: FrameResult) -> None:
        engine = self.engine
        if engine is None:
            return
        h, w = result.image.shape[:2]
        events = engine.update(result.hands, (w, h), time.monotonic() * 1000.0)
        snapshot = engine.snapshot()
        cls = engine.last_classification
        scores = dict(cls.static.scores) if cls is not None else {}
        if self.score_logger is not None:
            self.score_logger.log(result.hands, w / h, engine)
        with self._latest_lock:
            pending = self._latest is not None
            if pending:
                events = self._latest.events + events  # no perder eventos de fotogramas saltados
            self._latest = FrameUpdate(result, snapshot, events, scores)
        if not pending:
            self._internal_update.emit()

    def _on_record(self, rec: ExecutionRecord) -> None:
        self._internal_record.emit(rec)

    # ------------------------------------------------- hilo de la interfaz
    @Slot()
    def _deliver(self) -> None:
        with self._latest_lock:
            update, self._latest = self._latest, None
        if update is None:
            return
        s = update.snapshot
        self.stats.recognized = s.recognized
        self.stats.rejected = s.rejected
        self.stats.fps = update.result.fps
        if self._processor is not None:
            self.stats.avg_processing_ms = self._processor.meter.avg_processing_ms
        self.frame_updated.emit(update)

    @Slot(str)
    def _on_processing_error(self, message: str) -> None:
        self.stop()
        self.error.emit(message)

    def count_record(self, rec: ExecutionRecord) -> None:
        if rec.status == "executed":
            self.stats.executed += 1
        elif rec.status == "failed":
            self.stats.failed += 1

"""Visor de desarrollo del Sprint 1.

Muestra la imagen de la cámara con los landmarks, el estado de detección, FPS e
información de la mano. Es solo una herramienta para validar el seguimiento;
la versión final podrá funcionar sin mostrar la cámara.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Optional

import cv2
from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.application import build_engine, build_processor, build_router
from app.settings import Settings, load_gesture_config
from perception.camera_manager import CameraError, list_cameras
from perception.frame_processor import FrameProcessor, FrameResult
from perception.hand_tracker import ModelNotFoundError
from engine.action_router import MODE_ACTIVE, MODE_OBSERVE, ActionRouter, ExecutionRecord
from engine.event_manager import GestureEvent
from engine.gesture_engine import EngineSnapshot, GestureEngine
from perception.landmark_processor import NUM_LANDMARKS, TrackingStatus
from recognition.gesture_states import GestureState
from ui.overlay import draw_hand

_STATE_TEXT = {
    GestureState.IDLE: ("IDLE · sin mano", "#5f6368"),
    GestureState.TRACKING: ("TRACKING", "#1a73e8"),
    GestureState.CANDIDATE: ("CANDIDATE", "#e37400"),
    GestureState.CONFIRMED: ("CONFIRMED", "#1e8e3e"),
    GestureState.COOLDOWN: ("COOLDOWN", "#9334e6"),
}

log = logging.getLogger(__name__)

_STATUS_TEXT = {
    TrackingStatus.TRACKING: ("Mano detectada", "#1e8e3e"),
    TrackingStatus.LOST: ("Seguimiento perdido", "#e37400"),
    TrackingStatus.NO_HAND: ("Sin mano", "#5f6368"),
}

_STYLE = """
QWidget { font-family: 'Segoe UI', sans-serif; font-size: 10pt; }
QGroupBox { font-weight: 600; border: 1px solid #dadce0; border-radius: 6px;
            margin-top: 10px; padding: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
QLabel#video { background: #202124; color: #bdc1c6; border-radius: 6px; }
QPushButton { padding: 6px 14px; }
"""


class _Bridge(QObject):
    """Lleva eventos del hilo de procesamiento al hilo de la interfaz."""

    result_ready = Signal()
    error = Signal(str)
    cameras_found = Signal(list)
    action_record = Signal(object)


class DebugViewer(QMainWindow):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Gesture Control · Visor de desarrollo (Sprint 3)")
        self.resize(1150, 760)
        self.setStyleSheet(_STYLE)

        self._bridge = _Bridge()
        self._bridge.result_ready.connect(self._render_latest, Qt.QueuedConnection)
        self._bridge.error.connect(self._on_error, Qt.QueuedConnection)
        self._bridge.cameras_found.connect(self._on_cameras_found, Qt.QueuedConnection)
        self._bridge.action_record.connect(self._on_action_record, Qt.QueuedConnection)

        self._latest: Optional[tuple[FrameResult, EngineSnapshot, list[GestureEvent]]] = None
        self._gesture_config = load_gesture_config()
        self._engine: Optional[GestureEngine] = None
        self._score_logger = None
        self.router: ActionRouter = build_router(settings)
        self.router.add_listener(self._bridge.action_record.emit)
        if settings.diagnostics_path is not None:
            from app.diagnostics import ScoreLogger

            self._score_logger = ScoreLogger(settings.diagnostics_path)
        self._latest_lock = threading.Lock()
        self._processor: Optional[FrameProcessor] = None

        self._build_ui()
        self._set_running(False)
        self._scan_cameras()

    # -------------------------------------------------------------- interfaz
    def _build_ui(self) -> None:
        self.video = QLabel("Cámara detenida")
        self.video.setObjectName("video")
        self.video.setAlignment(Qt.AlignCenter)
        self.video.setMinimumSize(640, 480)
        self.video.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.camera_combo = QComboBox()
        self.scan_btn = QPushButton("Buscar")
        self.scan_btn.clicked.connect(self._scan_cameras)
        self.start_btn = QPushButton("Iniciar")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("Detener cámara")
        self.stop_btn.clicked.connect(self.stop)

        cam_row = QHBoxLayout()
        cam_row.addWidget(self.camera_combo, 1)
        cam_row.addWidget(self.scan_btn)
        controls = QGroupBox("Cámara")
        cl = QVBoxLayout(controls)
        cl.addLayout(cam_row)
        btns = QHBoxLayout()
        btns.addWidget(self.start_btn)
        btns.addWidget(self.stop_btn)
        cl.addLayout(btns)

        self.lbl_camera = QLabel("-")
        self.lbl_status = QLabel("-")
        self.lbl_fps = QLabel("-")
        self.lbl_proc = QLabel("-")
        self.lbl_latency = QLabel("-")
        status_box = QGroupBox("Estado")
        sf = QFormLayout(status_box)
        sf.addRow("Cámara:", self.lbl_camera)
        sf.addRow("Detección:", self.lbl_status)
        sf.addRow("FPS:", self.lbl_fps)
        sf.addRow("Procesamiento:", self.lbl_proc)
        sf.addRow("Latencia:", self.lbl_latency)

        self.lbl_hand = QLabel("-")
        self.lbl_landmarks = QLabel("-")
        self.lbl_wrist = QLabel("-")
        self.lbl_duration = QLabel("-")
        self.lbl_recoveries = QLabel("-")
        hand_box = QGroupBox("Mano")
        hf = QFormLayout(hand_box)
        hf.addRow("Lateralidad:", self.lbl_hand)
        hf.addRow("Landmarks:", self.lbl_landmarks)
        hf.addRow("Muñeca (x, y):", self.lbl_wrist)
        hf.addRow("Seguimiento:", self.lbl_duration)
        hf.addRow("Recuperaciones:", self.lbl_recoveries)

        self.lbl_gstate = QLabel("-")
        self.lbl_candidate = QLabel("-")
        self.lbl_pose = QLabel("-")
        self.lbl_motion = QLabel("-")
        self.lbl_last = QLabel("-")
        self.lbl_counts = QLabel("-")
        gesture_box = QGroupBox("Gestos")
        gf = QFormLayout(gesture_box)
        gf.addRow("Estado:", self.lbl_gstate)
        gf.addRow("Candidato:", self.lbl_candidate)
        gf.addRow("Pose actual:", self.lbl_pose)
        gf.addRow("Movimiento:", self.lbl_motion)
        gf.addRow("Último gesto:", self.lbl_last)
        gf.addRow("Reconocidos / rechazados:", self.lbl_counts)

        self.profile_combo = QComboBox()
        for p in self.router.profiles.list():
            self.profile_combo.addItem(p.name, p.profile_id)
        self.profile_combo.setCurrentIndex(
            max(self.profile_combo.findData(self.router.profiles.active_id), 0)
        )
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        self.mode_btn = QPushButton()
        self.mode_btn.setCheckable(True)
        self.mode_btn.toggled.connect(self._on_mode_toggled)
        self.stop_all_btn = QPushButton("Detener acciones")
        self.stop_all_btn.clicked.connect(lambda: self.router.emergency_stop("botón de la interfaz"))
        self.lbl_control = QLabel("-")
        self.lbl_action = QLabel("-")
        self.lbl_action.setWordWrap(True)
        actions_box = QGroupBox("Acciones")
        af = QFormLayout(actions_box)
        af.addRow("Perfil:", self.profile_combo)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode_btn, 1)
        mode_row.addWidget(self.stop_all_btn)
        af.addRow(mode_row)
        af.addRow("Control:", self.lbl_control)
        af.addRow("Última acción:", self.lbl_action)
        self._sync_mode_button()

        self.activity = QListWidget()
        self.activity.setMaximumHeight(120)
        activity_box = QGroupBox("Actividad reciente")
        QVBoxLayout(activity_box).addWidget(self.activity)

        side = QVBoxLayout()
        side.addWidget(controls)
        side.addWidget(status_box)
        side.addWidget(hand_box)
        side.addWidget(gesture_box)
        side.addWidget(actions_box)
        side.addWidget(activity_box)
        side.addStretch(1)
        side_widget = QWidget()
        side_widget.setLayout(side)
        side_scroll = QScrollArea()
        side_scroll.setWidget(side_widget)
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QScrollArea.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_scroll.setFixedWidth(410)

        root = QHBoxLayout()
        root.addWidget(self.video, 1)
        root.addWidget(side_scroll)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

    def _set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.camera_combo.setEnabled(not running)
        self.scan_btn.setEnabled(not running)
        self.lbl_camera.setText(
            "<b style='color:#d93025'>● Activa</b>" if running else "Detenida"
        )
        if not running:
            self.video.setPixmap(QPixmap())
            self.video.setText("Cámara detenida")
            for lbl in (self.lbl_status, self.lbl_fps, self.lbl_proc, self.lbl_latency,
                        self.lbl_hand, self.lbl_landmarks, self.lbl_wrist,
                        self.lbl_duration, self.lbl_gstate, self.lbl_candidate,
                        self.lbl_pose, self.lbl_motion):
                lbl.setText("-")

    # ------------------------------------------------------------- cámaras
    def _scan_cameras(self) -> None:
        self.camera_combo.clear()
        self.camera_combo.addItem("Buscando cámaras...")
        self.camera_combo.setEnabled(False)
        self.scan_btn.setEnabled(False)
        self.start_btn.setEnabled(False)
        max_index = self.settings.camera.max_probe_index

        def work() -> None:
            try:
                found = list_cameras(max_index)
            except Exception:
                log.exception("Error buscando cámaras")
                found = []
            self._bridge.cameras_found.emit(found)

        threading.Thread(target=work, name="camera-scan", daemon=True).start()

    @Slot(list)
    def _on_cameras_found(self, found: list) -> None:
        self.camera_combo.clear()
        for index in found:
            self.camera_combo.addItem(f"Cámara {index}", index)
        if not found:
            self.camera_combo.addItem("No se encontraron cámaras")
        else:
            preferred = self.camera_combo.findData(self.settings.camera.index)
            self.camera_combo.setCurrentIndex(max(preferred, 0))
        running = self._processor is not None and self._processor.is_running
        self.camera_combo.setEnabled(bool(found) and not running)
        self.scan_btn.setEnabled(not running)
        self.start_btn.setEnabled(bool(found) and not running)

    # ------------------------------------------------------------ control
    @Slot()
    def start(self) -> None:
        index = self.camera_combo.currentData()
        if index is None:
            return
        self.settings.camera.index = int(index)
        self._engine = build_engine(self.settings, self._gesture_config)
        self._engine.events.subscribe(self.router.on_event)
        self._processor = build_processor(
            self.settings, on_result=self._on_result, on_error=self._bridge.error.emit
        )
        try:
            self._processor.start()
        except (ModelNotFoundError, CameraError) as exc:
            self._processor = None
            QMessageBox.critical(self, "No se pudo iniciar", str(exc))
            return
        self._set_running(True)

    @Slot()
    def stop(self) -> None:
        if self._processor is not None:
            self._processor.stop()
            self._processor = None
        self._engine = None
        with self._latest_lock:
            self._latest = None
        self._set_running(False)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop()
        self.router.emergency_stop("cierre de la aplicación")
        self.router.close()
        if self._score_logger is not None:
            self._score_logger.close()
            self._score_logger = None
        event.accept()

    # --------------------------------------------------------- resultados
    def _on_result(self, result: FrameResult) -> None:
        # Hilo de procesamiento: el motor de gestos corre aquí, fuera de la interfaz.
        engine = self._engine
        if engine is None:
            return
        h, w = result.image.shape[:2]
        events = engine.update(result.hands, (w, h), time.monotonic() * 1000.0)
        snapshot = engine.snapshot()
        if self._score_logger is not None:
            self._score_logger.log(result.hands, w / h, engine)
        with self._latest_lock:
            pending = self._latest is not None
            if pending:
                events = self._latest[2] + events  # no perder eventos de fotogramas saltados
            self._latest = (result, snapshot, events)
        if not pending:
            self._bridge.result_ready.emit()

    @Slot()
    def _render_latest(self) -> None:
        with self._latest_lock:
            latest, self._latest = self._latest, None
        if latest is None or self._processor is None:
            return
        result, snap, events = latest

        image = result.image.copy()
        for hand in result.hands:
            draw_hand(image, hand)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        pix = QPixmap.fromImage(qimg).scaled(
            self.video.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.video.setPixmap(pix)

        text, color = _STATUS_TEXT[result.status]
        self.lbl_status.setText(f"<b style='color:{color}'>{text}</b>")
        self.lbl_fps.setText(f"{result.fps:.1f}")
        self.lbl_proc.setText(f"{result.processing_ms:.1f} ms")
        self.lbl_latency.setText(f"{result.latency_ms:.1f} ms")
        self.lbl_recoveries.setText(str(result.recoveries))
        if result.hands:
            hand = result.hands[0]
            self.lbl_hand.setText(f"{hand.handedness} ({hand.handedness_score:.2f})")
            self.lbl_landmarks.setText(f"{len(hand.points)} / {NUM_LANDMARKS}")
            wx, wy = hand.points[0, 0], hand.points[0, 1]
            self.lbl_wrist.setText(f"{wx:.3f}, {wy:.3f}")
            self.lbl_duration.setText(f"{result.tracking_duration_ms / 1000:.1f} s")
        else:
            for lbl in (self.lbl_hand, self.lbl_landmarks, self.lbl_wrist, self.lbl_duration):
                lbl.setText("-")
        self._render_gestures(snap, events)
        self._render_control()

    def _gesture_name(self, gesture_id: Optional[str]) -> str:
        if gesture_id is None:
            return "-"
        g = self._gesture_config.get(gesture_id)
        return g.name if g else gesture_id

    def _render_gestures(self, snap: EngineSnapshot, events: list[GestureEvent]) -> None:
        text, color = _STATE_TEXT[snap.state]
        if snap.state is GestureState.COOLDOWN and snap.cooldown_ms > 0:
            text += f" ({snap.cooldown_ms:.0f} ms)"
        self.lbl_gstate.setText(f"<b style='color:{color}'>{text}</b>")
        if snap.candidate:
            self.lbl_candidate.setText(
                f"{self._gesture_name(snap.candidate)} {snap.candidate_progress * 100:.0f}%"
            )
        else:
            self.lbl_candidate.setText("-")
        if snap.static_gesture:
            self.lbl_pose.setText(
                f"{self._gesture_name(snap.static_gesture)} ({snap.static_confidence:.2f})"
            )
        else:
            self.lbl_pose.setText("-")
        self.lbl_motion.setText(
            f"{'en movimiento' if snap.moving else 'quieta'} · {snap.speed:.2f} alt/s"
        )
        self.lbl_counts.setText(f"{snap.recognized} / {snap.rejected} · motor {snap.avg_ms:.1f} ms")
        for e in events:
            stamp = datetime.fromtimestamp(e.timestamp).strftime("%H:%M:%S")
            self.lbl_last.setText(
                f"<b>{self._gesture_name(e.gesture_id)}</b> ({e.confidence:.2f})"
            )
            self.activity.insertItem(
                0,
                f"{stamp}  {self._gesture_name(e.gesture_id)}  conf {e.confidence:.2f}  "
                f"{e.duration_ms:.0f} ms",
            )
            while self.activity.count() > 30:
                self.activity.takeItem(self.activity.count() - 1)

    # ------------------------------------------------------------ acciones
    def _sync_mode_button(self) -> None:
        active = self.router.mode == MODE_ACTIVE
        self.mode_btn.blockSignals(True)
        self.mode_btn.setChecked(active)
        self.mode_btn.blockSignals(False)
        self.mode_btn.setText("Acciones ACTIVAS" if active else "Activar acciones")
        self.mode_btn.setToolTip("Clic para volver a modo observación" if active
                                 else "En observación no se ejecuta nada")
        self.mode_btn.setStyleSheet(
            "background:#fce8e6; color:#c5221f; font-weight:600;" if active else ""
        )
        self._render_control()

    def _render_control(self) -> None:
        if self.router.mode != MODE_ACTIVE:
            self.lbl_control.setText("<span style='color:#5f6368'>Observación: no se ejecuta nada</span>")
        elif self.router.armed:
            self.lbl_control.setText("<b style='color:#c5221f'>● ARMADO</b> · puño para desarmar")
        else:
            self.lbl_control.setText("<b style='color:#1a73e8'>Desarmado</b> · palma abierta para armar")

    @Slot(bool)
    def _on_mode_toggled(self, checked: bool) -> None:
        self.router.set_mode(MODE_ACTIVE if checked else MODE_OBSERVE)
        self._sync_mode_button()

    @Slot(int)
    def _on_profile_changed(self, index: int) -> None:
        pid = self.profile_combo.itemData(index)
        if pid:
            self.router.profiles.set_active(pid)

    @Slot(object)
    def _on_action_record(self, rec: ExecutionRecord) -> None:
        action = self.router.registry.get(rec.action_id)
        name = action.name if action else rec.action_id
        status = {
            "executed": "ejecutada", "failed": "falló", "observed": "observación",
            "locked": "bloqueada", "rate_limited": "limitada", "unmapped": "sin acción",
            "disabled": "desactivada", "control": "control",
        }.get(rec.status, rec.status)
        self.lbl_action.setText(f"<b>{name}</b> · {status} · {rec.message}")
        stamp = datetime.fromtimestamp(rec.timestamp).strftime("%H:%M:%S")
        self.activity.insertItem(0, f"{stamp}    → {name}: {status}")
        self._sync_mode_button()

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self.stop()
        QMessageBox.warning(self, "Cámara", message)


def run_viewer(settings: Settings) -> int:
    app = QApplication.instance() or QApplication([])
    viewer = DebugViewer(settings)
    viewer.show()
    return app.exec()

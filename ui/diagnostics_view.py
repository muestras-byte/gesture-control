"""Diagnóstico: vista de cámara con landmarks, rendimiento y puntuación de cada postura.

La imagen solo se dibuja mientras esta página está visible; nunca se guarda.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

import cv2
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from app.controller import AppController, FrameUpdate
from engine.action_router import ExecutionRecord
from perception.landmark_processor import TrackingStatus
from recognition.static_gestures import STATIC_GESTURES
from ui.dashboard import STATE_NAMES
from ui.overlay import draw_hand
from ui.style import DANGER, MUTED, OK, WARN
from ui.widgets import page_header

STATUS_TEXT = {
    TrackingStatus.TRACKING: ("Mano detectada", OK),
    TrackingStatus.LOST: ("Seguimiento perdido", WARN),
    TrackingStatus.NO_HAND: ("Sin mano", MUTED),
}


class DiagnosticsPage(QWidget):
    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(page_header(
            "Diagnóstico",
            "Vista de la cámara solo en esta página (no se graba nada). Útil para comprobar la "
            "luz, el encuadre y qué postura está viendo el reconocimiento.",
        ))
        body = QHBoxLayout()
        self.video = QLabel("Inicia el reconocimiento desde el Panel para ver la cámara.")
        self.video.setObjectName("video")
        self.video.setAlignment(Qt.AlignCenter)
        self.video.setMinimumSize(480, 360)
        body.addWidget(self.video, 3)

        side = QVBoxLayout()
        perf = QGroupBox("Rendimiento")
        f = QFormLayout(perf)
        self.l_status, self.l_fps, self.l_proc, self.l_lat = QLabel("-"), QLabel("-"), QLabel("-"), QLabel("-")
        self.l_state, self.l_pose, self.l_motion, self.l_rec = QLabel("-"), QLabel("-"), QLabel("-"), QLabel("-")
        for name, lbl in (("Seguimiento", self.l_status), ("FPS", self.l_fps),
                          ("Procesamiento", self.l_proc), ("Latencia total", self.l_lat),
                          ("Estado del gesto", self.l_state), ("Postura vista", self.l_pose),
                          ("Movimiento", self.l_motion), ("Reconocidos / rechazados", self.l_rec)):
            f.addRow(name + ":", lbl)
        side.addWidget(perf)

        sc = QGroupBox("Puntuación de posturas (0 a 1)")
        sl = QFormLayout(sc)
        self.bars: dict[str, QProgressBar] = {}
        for gid in STATIC_GESTURES:
            g = ctrl.gesture_config.get(gid)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(True)
            bar.setFormat("%v")
            bar.setMaximumHeight(14)
            self.bars[gid] = bar
            sl.addRow((g.name if g else gid) + ":", bar)
        side.addWidget(sc)

        errs = QGroupBox("Errores y fallos de acciones")
        el = QVBoxLayout(errs)
        self.errors = QListWidget()
        self.errors.setMaximumHeight(120)
        el.addWidget(self.errors)
        side.addWidget(errs)
        side.addStretch(1)
        body.addLayout(side, 2)
        lay.addLayout(body, 1)

        self.failures = Counter()
        ctrl.frame_updated.connect(self._on_frame)
        ctrl.running_changed.connect(self._on_running)
        ctrl.error.connect(lambda msg: self._add_error(msg))
        ctrl.action_recorded.connect(self._on_record)

    # ------------------------------------------------------------ slots
    @Slot(bool)
    def _on_running(self, running: bool) -> None:
        if not running:
            self.video.clear()
            self.video.setText("Cámara apagada.")
            for bar in self.bars.values():
                bar.setValue(0)

    def _add_error(self, text: str) -> None:
        self.errors.insertItem(0, f"{datetime.now():%H:%M:%S}  {text}")
        while self.errors.count() > 50:
            self.errors.takeItem(self.errors.count() - 1)

    @Slot(object)
    def _on_record(self, rec: ExecutionRecord) -> None:
        if rec.status == "failed":
            self._add_error(f"{rec.action_id}: {rec.message}")

    @Slot(object)
    def _on_frame(self, upd: FrameUpdate) -> None:
        if not self.isVisible():
            return  # no gastar CPU dibujando si nadie mira
        r, s = upd.result, upd.snapshot
        image = r.image.copy()
        for hand in r.hands:
            draw_hand(image, hand)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.video.setPixmap(QPixmap.fromImage(qimg).scaled(
            self.video.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

        text, color = STATUS_TEXT[r.status]
        self.l_status.setText(f"<b style='color:{color}'>{text}</b>")
        self.l_fps.setText(f"{r.fps:.1f}")
        self.l_proc.setText(f"{r.processing_ms:.1f} ms")
        lat_color = OK if r.latency_ms < 120 else (WARN if r.latency_ms < 200 else DANGER)
        self.l_lat.setText(f"<span style='color:{lat_color}'>{r.latency_ms:.0f} ms</span>")
        self.l_state.setText(STATE_NAMES.get(s.state, s.state.value))
        if s.static_gesture:
            g = self.ctrl.gesture_config.get(s.static_gesture)
            self.l_pose.setText(f"{g.name if g else s.static_gesture} ({s.static_confidence:.2f})")
        else:
            self.l_pose.setText("-")
        self.l_motion.setText(f"{'en movimiento' if s.moving else 'quieta'} · {s.speed:.2f}")
        self.l_rec.setText(f"{s.recognized} / {s.rejected}")
        for gid, bar in self.bars.items():
            bar.setValue(int(round(upd.scores.get(gid, 0.0) * 100)))

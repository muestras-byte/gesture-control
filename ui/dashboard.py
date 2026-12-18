"""Panel principal: estado, controles, actividad reciente y estadísticas."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.controller import AppController, FrameUpdate
from engine.action_router import MODE_ACTIVE, ExecutionRecord
from perception.landmark_processor import TrackingStatus
from recognition.gesture_states import GestureState
from ui.style import ACCENT, DANGER, MUTED, OK, WARN
from ui.widgets import gesture_name, Card, page_header

STATUS_NAMES = {
    "executed": ("Ejecutada", OK), "failed": ("Falló", DANGER), "observed": ("Observación", MUTED),
    "locked": ("Bloqueada: control desarmado", WARN), "rate_limited": ("Limitada", WARN),
    "unmapped": ("Sin acción", MUTED), "disabled": ("Desactivada", MUTED), "control": ("Control", ACCENT),
}
STATE_NAMES = {
    GestureState.IDLE: "Sin mano", GestureState.TRACKING: "Siguiendo",
    GestureState.CANDIDATE: "Validando gesto", GestureState.CONFIRMED: "Gesto confirmado",
    GestureState.COOLDOWN: "En espera",
}


class Dashboard(QWidget):
    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(page_header("Panel", "Estado del sistema y control de la cámara."))

        # Controles principales.
        row = QHBoxLayout()
        self.start_btn = QPushButton("Iniciar reconocimiento")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self._toggle_recognition)
        self.mode_btn = QPushButton()
        self.mode_btn.clicked.connect(ctrl.toggle_mode)
        self.stop_actions_btn = QPushButton("Detener acciones")
        self.stop_actions_btn.setToolTip("Vuelve a modo observación y desarma el control")
        self.stop_actions_btn.clicked.connect(ctrl.emergency_stop)
        self.pointer_btn = QPushButton("Modo puntero")
        self.pointer_btn.setToolTip("La mano mueve el ratón. Pulgar+índice = clic (sostener para "
                                    "arrastrar), pulgar+medio = clic derecho, puño = salir")
        self.pointer_btn.clicked.connect(lambda: ctrl.set_pointer(not ctrl.pointer_active))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(160)
        self.profile_combo.currentIndexChanged.connect(self._on_profile)
        row.addWidget(self.start_btn)
        row.addWidget(self.mode_btn)
        row.addWidget(self.pointer_btn)
        row.addWidget(self.stop_actions_btn)
        row.addStretch(1)
        row.addWidget(QLabel("Perfil:"))
        row.addWidget(self.profile_combo)
        lay.addLayout(row)

        # Tarjetas de estado.
        grid = QGridLayout()
        grid.setSpacing(10)
        self.c_camera = Card("Cámara")
        self.c_recog = Card("Reconocimiento")
        self.c_hand = Card("Mano")
        self.c_fps = Card("FPS")
        self.c_control = Card("Control")
        self.c_last = Card("Último gesto")
        for i, c in enumerate((self.c_camera, self.c_recog, self.c_hand,
                               self.c_fps, self.c_control, self.c_last)):
            grid.addWidget(c, i // 3, i % 3)
        lay.addLayout(grid)

        # Actividad y estadísticas.
        bottom = QHBoxLayout()
        act_box = QGroupBox("Actividad reciente")
        al = QVBoxLayout(act_box)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Hora", "Gesto", "Acción", "Resultado"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        al.addWidget(self.table)
        bottom.addWidget(act_box, 3)

        stats_box = QGroupBox("Estadísticas de la sesión")
        sl = QVBoxLayout(stats_box)
        self.s_recognized = QLabel("-")
        self.s_executed = QLabel("-")
        self.s_rejected = QLabel("-")
        self.s_proc = QLabel("-")
        for name, lbl in (("Gestos reconocidos", self.s_recognized),
                          ("Acciones ejecutadas", self.s_executed),
                          ("Gestos rechazados", self.s_rejected),
                          ("Procesamiento promedio", self.s_proc)):
            r = QHBoxLayout()
            n = QLabel(name)
            n.setObjectName("subtitle")
            r.addWidget(n)
            r.addStretch(1)
            r.addWidget(lbl)
            sl.addLayout(r)
        sl.addStretch(1)
        bottom.addWidget(stats_box, 1)
        lay.addLayout(bottom, 1)

        self.reload_profiles()
        ctrl.running_changed.connect(self._on_running)
        ctrl.mode_changed.connect(lambda _m: self._sync_mode())
        ctrl.pointer_changed.connect(lambda _p: self._sync_mode())
        ctrl.frame_updated.connect(self._on_frame)
        ctrl.action_recorded.connect(self._on_record)
        self._on_running(False)
        self._sync_mode()

    # ---------------------------------------------------------------- slots
    def reload_profiles(self) -> None:
        pm = self.ctrl.router.profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in pm.list():
            self.profile_combo.addItem(p.name, p.profile_id)
        self.profile_combo.setCurrentIndex(max(self.profile_combo.findData(pm.active_id), 0))
        self.profile_combo.blockSignals(False)

    @Slot(int)
    def _on_profile(self, index: int) -> None:
        pid = self.profile_combo.itemData(index)
        if pid:
            self.ctrl.router.profiles.set_active(pid)

    def _toggle_recognition(self) -> None:
        if self.ctrl.running:
            self.ctrl.stop()
        else:
            self.ctrl.start()

    @Slot(bool)
    def _on_running(self, running: bool) -> None:
        self.start_btn.setText("Detener cámara" if running else "Iniciar reconocimiento")
        self.start_btn.setObjectName("danger" if running else "primary")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.c_camera.set("● Activa" if running else "Apagada", DANGER if running else MUTED)
        if not running:
            self.c_recog.set("Detenido", MUTED)
            self.c_hand.set("-")
            self.c_fps.set("-")
        self._sync_mode()

    def _sync_mode(self) -> None:
        active = self.ctrl.mode == MODE_ACTIVE
        self.mode_btn.setText("Acciones ACTIVAS" if active else "Activar acciones")
        self.mode_btn.setObjectName("activeMode" if active else "")
        self.mode_btn.setToolTip("Clic para volver a modo observación" if active
                                 else "En modo observación no se ejecuta ninguna acción")
        self.mode_btn.style().unpolish(self.mode_btn)
        self.mode_btn.style().polish(self.mode_btn)
        pointer = self.ctrl.pointer_active
        self.pointer_btn.setText("Salir del puntero" if pointer else "Modo puntero")
        self.pointer_btn.setObjectName("activeMode" if pointer else "")
        self.pointer_btn.setEnabled(pointer or (active and self.ctrl.running))
        self.pointer_btn.style().unpolish(self.pointer_btn)
        self.pointer_btn.style().polish(self.pointer_btn)
        self._render_control()

    def _render_control(self) -> None:
        if self.ctrl.pointer_active:
            self.c_control.set("● Puntero activo", DANGER)
        elif self.ctrl.mode != MODE_ACTIVE:
            self.c_control.set("Observación", MUTED)
        elif self.ctrl.armed:
            self.c_control.set("● Armado", DANGER)
        else:
            self.c_control.set("Desarmado", ACCENT)

    @Slot(object)
    def _on_frame(self, upd: FrameUpdate) -> None:
        r, s = upd.result, upd.snapshot
        self.c_recog.set(STATE_NAMES.get(s.state, s.state.value), OK if s.state is not GestureState.IDLE else MUTED)
        if r.hands:
            h = r.hands[0]
            side = {"Right": "Derecha", "Left": "Izquierda"}.get(h.handedness, h.handedness)
            self.c_hand.set(f"{side} ({h.handedness_score:.2f})", OK)
        else:
            self.c_hand.set("No detectada" if r.status is not TrackingStatus.LOST else "Perdida", MUTED)
        self.c_fps.set(f"{r.fps:.0f}")
        if s.last_event is not None:
            self.c_last.set(gesture_name(self.ctrl.gesture_config, s.last_event.gesture_id))
        st = self.ctrl.stats
        self.s_recognized.setText(str(st.recognized))
        self.s_executed.setText(str(st.executed))
        self.s_rejected.setText(str(st.rejected))
        self.s_proc.setText(f"{st.avg_processing_ms:.1f} ms")
        self._render_control()

    @Slot(object)
    def _on_record(self, rec: ExecutionRecord) -> None:
        a = self.ctrl.router.registry.get(rec.action_id)
        status, color = STATUS_NAMES.get(rec.status, (rec.status, MUTED))
        if rec.status in ("executed", "failed") and rec.message:
            status = f"{status} · {rec.message}"
        self.table.insertRow(0)
        values = (datetime.fromtimestamp(rec.timestamp).strftime("%H:%M:%S"),
                  gesture_name(self.ctrl.gesture_config, rec.gesture_id), a.name if a else rec.action_id, status)
        for col, text in enumerate(values):
            item = QTableWidgetItem(text)
            if col == 3:
                item.setForeground(QColor(color))
            self.table.setItem(0, col, item)
        while self.table.rowCount() > 100:
            self.table.removeRow(self.table.rowCount() - 1)
        self.s_executed.setText(str(self.ctrl.stats.executed))
        self._render_control()

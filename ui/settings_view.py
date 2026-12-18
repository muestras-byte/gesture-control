"""Ajustes: cámara, fluidez del seguimiento, seguridad y comportamiento de la app."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app import autostart
from app.controller import AppController
from app.settings import AppBehavior, CameraSettings, PointerSettings, TrackingSettings
from perception.camera_manager import list_cameras
from ui.style import OK, WARN
from ui.widgets import page_header

RESOLUTIONS = [(640, 480), (960, 540), (1280, 720)]


class _Bridge(QObject):
    cameras_found = Signal(list)


def _note(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("subtitle")
    lbl.setWordWrap(True)
    return lbl


class SettingsPage(QWidget):
    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        self._bridge = _Bridge()
        self._bridge.cameras_found.connect(self._on_cameras_found)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.addWidget(page_header("Ajustes", "Se guardan en tu equipo y se conservan entre usos."))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("page")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # Cámara
        cam = QGroupBox("Cámara")
        f = QFormLayout(cam)
        row = QHBoxLayout()
        self.camera_combo = QComboBox()
        self.camera_combo.setMinimumWidth(160)
        self.scan_btn = QPushButton("Buscar cámaras")
        self.scan_btn.clicked.connect(self._scan)
        row.addWidget(self.camera_combo)
        row.addWidget(self.scan_btn)
        row.addStretch(1)
        f.addRow("Cámara:", row)
        self.res_combo = QComboBox()
        for w, h in RESOLUTIONS:
            self.res_combo.addItem(f"{w} × {h}", (w, h))
        f.addRow("Resolución:", self.res_combo)
        self.mjpg = QCheckBox("Usar formato MJPG (más FPS en la mayoría de webcams USB)")
        f.addRow("", self.mjpg)
        self.mirror = QCheckBox("Vista espejo (como un selfie)")
        f.addRow("", self.mirror)
        f.addRow(_note("Los cambios de cámara se aplican la próxima vez que inicies el reconocimiento. "
                       "640 × 480 es lo más rápido y suficiente para reconocer la mano."))
        lay.addWidget(cam)

        # Fluidez
        flu = QGroupBox("Fluidez del seguimiento")
        f = QFormLayout(flu)
        self.min_cutoff = QDoubleSpinBox()
        self.min_cutoff.setRange(0.3, 6.0)
        self.min_cutoff.setSingleStep(0.1)
        self.min_cutoff.setDecimals(1)
        f.addRow("Estabilidad en reposo:", self.min_cutoff)
        f.addRow(_note("Más bajo = puntos más quietos cuando la mano está quieta (menos temblor), "
                       "pero un poco más de retraso. Recomendado: 1.5."))
        self.beta = QDoubleSpinBox()
        self.beta.setRange(0.0, 30.0)
        self.beta.setSingleStep(1.0)
        self.beta.setDecimals(1)
        f.addRow("Respuesta al movimiento:", self.beta)
        f.addRow(_note("Más alto = sigue más rápido los movimientos rápidos (menos retraso en "
                       "deslizamientos). Recomendado: 8."))
        self.det_conf = QDoubleSpinBox()
        self.det_conf.setRange(0.3, 0.9)
        self.det_conf.setSingleStep(0.05)
        self.det_conf.setDecimals(2)
        f.addRow("Confianza de detección de mano:", self.det_conf)
        lay.addWidget(flu)

        # Puntero
        ptr = QGroupBox("Modo puntero")
        f = QFormLayout(ptr)
        self.p_region = QSpinBox()
        self.p_region.setRange(30, 100)
        self.p_region.setSuffix(" %")
        f.addRow("Área de la cámara para toda la pantalla:", self.p_region)
        f.addRow(_note("Menor = basta mover poco la mano para cruzar la pantalla (más rápido, "
                       "pero se nota más el temblor). Recomendado: 60 %."))
        self.p_cutoff = QDoubleSpinBox()
        self.p_cutoff.setRange(0.2, 5.0)
        self.p_cutoff.setSingleStep(0.1)
        self.p_cutoff.setDecimals(1)
        f.addRow("Estabilidad del cursor:", self.p_cutoff)
        self.p_beta = QDoubleSpinBox()
        self.p_beta.setRange(0.0, 30.0)
        self.p_beta.setSingleStep(1.0)
        self.p_beta.setDecimals(1)
        f.addRow("Respuesta del cursor:", self.p_beta)
        f.addRow(_note("Estabilidad más baja = cursor más quieto para apuntar a botones pequeños. "
                       "Respuesta más alta = sigue más rápido los movimientos largos. "
                       "Recomendado: 1.0 y 6. Se aplican al volver a iniciar el reconocimiento."))
        lay.addWidget(ptr)

        # Seguridad
        sec = QGroupBox("Seguridad")
        f = QFormLayout(sec)
        self.require_arming = QCheckBox("Exigir armar el control con la palma abierta antes de ejecutar acciones")
        f.addRow("", self.require_arming)
        self.arm_timeout = QSpinBox()
        self.arm_timeout.setRange(5, 300)
        self.arm_timeout.setSuffix(" s")
        f.addRow("Desarmar solo tras inactividad de:", self.arm_timeout)
        f.addRow(_note("El gesto OK desarma en cualquier momento. «Detener acciones» en el panel o "
                       "Ctrl+Shift+X detienen todo de inmediato."))
        lay.addWidget(sec)

        # Aplicación
        app = QGroupBox("Aplicación")
        f = QFormLayout(app)
        self.to_tray = QCheckBox("Al cerrar la ventana, seguir en la bandeja del sistema")
        self.start_min = QCheckBox("Abrir directamente en la bandeja")
        self.autostart = QCheckBox("Iniciar con Windows (minimizada y con la cámara apagada)")
        if not autostart.is_supported():
            self.autostart.setEnabled(False)
            self.autostart.setToolTip("Solo disponible en Windows")
        for w in (self.to_tray, self.start_min, self.autostart):
            f.addRow("", w)
        f.addRow(_note("La cámara nunca se enciende sola: siempre debes pulsar «Iniciar reconocimiento»."))
        lay.addWidget(app)
        lay.addStretch(1)
        for w in (self.res_combo, self.min_cutoff, self.beta, self.det_conf, self.arm_timeout,
                  self.p_region, self.p_cutoff, self.p_beta):
            w.setMaximumWidth(180)

        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("subtitle")
        bottom.addWidget(self.status, 1)
        self.defaults_btn = QPushButton("Valores recomendados")
        self.defaults_btn.clicked.connect(self._defaults)
        self.save_btn = QPushButton("Guardar")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        bottom.addWidget(self.defaults_btn)
        bottom.addWidget(self.save_btn)
        outer.addLayout(bottom)

        self.load()
        ctrl.running_changed.connect(self._on_running)
        self._on_running(ctrl.running)

    # ------------------------------------------------------------ carga
    def load(self) -> None:
        s = self.ctrl.settings
        self._set_camera_items([s.camera.index], s.camera.index)
        i = self.res_combo.findData((s.camera.width, s.camera.height))
        self.res_combo.setCurrentIndex(max(i, 0))
        self.mjpg.setChecked(s.camera.fourcc.upper() == "MJPG")
        self.mirror.setChecked(s.tracking.mirror)
        self.min_cutoff.setValue(s.tracking.filter_min_cutoff)
        self.beta.setValue(s.tracking.filter_beta)
        self.det_conf.setValue(s.tracking.min_detection_confidence)
        self.require_arming.setChecked(s.app.require_arming)
        self.arm_timeout.setValue(int(s.app.arm_timeout_s))
        self.p_region.setValue(int(round(s.pointer.region * 100)))
        self.p_cutoff.setValue(s.pointer.min_cutoff)
        self.p_beta.setValue(s.pointer.beta)
        self.to_tray.setChecked(s.app.minimize_to_tray)
        self.start_min.setChecked(s.app.start_minimized)
        self.autostart.setChecked(autostart.is_enabled() if autostart.is_supported()
                                  else s.app.start_with_windows)
        self.status.setText("")

    def _set_camera_items(self, indices: list[int], current: int) -> None:
        self.camera_combo.clear()
        for idx in indices:
            self.camera_combo.addItem(f"Cámara {idx}", idx)
        self.camera_combo.setCurrentIndex(max(self.camera_combo.findData(current), 0))

    def _defaults(self) -> None:
        cam, trk, app, ptr = CameraSettings(), TrackingSettings(), AppBehavior(), PointerSettings()
        self.p_region.setValue(int(round(ptr.region * 100)))
        self.p_cutoff.setValue(ptr.min_cutoff)
        self.p_beta.setValue(ptr.beta)
        self.res_combo.setCurrentIndex(max(self.res_combo.findData((cam.width, cam.height)), 0))
        self.mjpg.setChecked(cam.fourcc == "MJPG")
        self.mirror.setChecked(trk.mirror)
        self.min_cutoff.setValue(trk.filter_min_cutoff)
        self.beta.setValue(trk.filter_beta)
        self.det_conf.setValue(trk.min_detection_confidence)
        self.require_arming.setChecked(app.require_arming)
        self.arm_timeout.setValue(int(app.arm_timeout_s))
        self.status.setText(f"<span style='color:{WARN}'>Valores recomendados cargados: pulsa Guardar.</span>")

    def save(self) -> None:
        s = self.ctrl.settings
        if self.camera_combo.currentData() is not None:
            s.camera.index = int(self.camera_combo.currentData())
        s.camera.width, s.camera.height = self.res_combo.currentData()
        s.camera.fourcc = "MJPG" if self.mjpg.isChecked() else ""
        s.tracking.mirror = self.mirror.isChecked()
        s.tracking.filter_min_cutoff = self.min_cutoff.value()
        s.tracking.filter_beta = self.beta.value()
        s.tracking.min_detection_confidence = self.det_conf.value()
        s.app.require_arming = self.require_arming.isChecked()
        s.app.arm_timeout_s = float(self.arm_timeout.value())
        s.pointer.region = self.p_region.value() / 100.0
        s.pointer.min_cutoff = self.p_cutoff.value()
        s.pointer.beta = self.p_beta.value()
        s.app.minimize_to_tray = self.to_tray.isChecked()
        s.app.start_minimized = self.start_min.isChecked()
        msg = "Guardado."
        if autostart.is_supported() and self.autostart.isChecked() != autostart.is_enabled():
            if not autostart.set_enabled(self.autostart.isChecked()):
                msg = "Guardado, pero no se pudo cambiar el inicio con Windows."
        s.app.start_with_windows = self.autostart.isChecked()
        self.ctrl.apply_settings()
        if self.ctrl.running:
            msg += " Los cambios de cámara y seguimiento se aplicarán al reiniciar el reconocimiento."
        self.status.setText(f"<span style='color:{OK}'>{msg}</span>")

    # ---------------------------------------------------------- cámaras
    @Slot(bool)
    def _on_running(self, running: bool) -> None:
        self.scan_btn.setEnabled(not running)
        self.scan_btn.setToolTip("Detén el reconocimiento para buscar cámaras" if running else "")

    def _scan(self) -> None:
        self.scan_btn.setEnabled(False)
        self.camera_combo.clear()
        self.camera_combo.addItem("Buscando...")
        max_index = self.ctrl.settings.camera.max_probe_index

        def work() -> None:
            try:
                found = list_cameras(max_index)
            except Exception:  # noqa: BLE001 - se informa en la interfaz
                found = []
            self._bridge.cameras_found.emit(found)

        threading.Thread(target=work, name="camera-scan", daemon=True).start()

    @Slot(list)
    def _on_cameras_found(self, found: list) -> None:
        current = self.ctrl.settings.camera.index
        if found:
            self._set_camera_items(found, current)
            self.status.setText(f"Cámaras encontradas: {len(found)}.")
        else:
            self._set_camera_items([current], current)
            self.status.setText(f"<span style='color:{WARN}'>No se encontraron cámaras.</span>")
        self.scan_btn.setEnabled(not self.ctrl.running)

"""Icono en la bandeja del sistema: control visible de la cámara y salida completa."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app.controller import AppController
from engine.action_router import MODE_ACTIVE
from ui.style import ACCENT, DANGER


def make_icon(camera_on: bool = False, size: int = 64) -> QIcon:
    """Icono dibujado en código (sin archivos): mano estilizada sobre fondo azul.
    Con la cámara encendida lleva un punto rojo."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64.0
    p.setBrush(QColor(ACCENT))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 14 * s, 14 * s)
    # Palma y dedos.
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(18 * s, 30 * s, 26 * s, 22 * s), 8 * s, 8 * s)
    for i, (x, top) in enumerate(((19, 16), (26, 11), (33, 12), (40, 17))):
        p.drawRoundedRect(QRectF(x * s, top * s, 5.5 * s, 24 * s), 2.75 * s, 2.75 * s)
    thumb = QPainterPath()
    thumb.moveTo(QPointF(19 * s, 42 * s))
    thumb.lineTo(QPointF(11 * s, 31 * s))
    pen = QPen(QColor("white"), 6 * s, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.drawPath(thumb)
    if camera_on:
        p.setPen(QPen(QColor("white"), 3 * s))
        p.setBrush(QColor(DANGER))
        p.drawEllipse(QPointF(50 * s, 14 * s), 10 * s, 10 * s)
    p.end()
    return QIcon(pix)


class TrayManager(QObject):
    open_requested = Signal()
    quit_requested = Signal()

    def __init__(self, ctrl: AppController, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctrl = ctrl
        self._icons = {False: make_icon(False), True: make_icon(True)}
        self.tray = QSystemTrayIcon(self._icons[False], self)
        menu = QMenu()
        self.a_open = QAction("Abrir panel", menu)
        self.a_open.triggered.connect(self.open_requested)
        self.a_camera = QAction("Iniciar reconocimiento", menu)
        self.a_camera.triggered.connect(self._toggle_camera)
        self.a_mode = QAction("Activar acciones", menu)
        self.a_mode.triggered.connect(ctrl.toggle_mode)
        self.a_stop = QAction("Detener acciones", menu)
        self.a_stop.triggered.connect(ctrl.emergency_stop)
        self.a_quit = QAction("Salir", menu)
        self.a_quit.triggered.connect(self.quit_requested)
        menu.addAction(self.a_open)
        menu.addSeparator()
        menu.addAction(self.a_camera)
        menu.addAction(self.a_mode)
        menu.addAction(self.a_stop)
        menu.addSeparator()
        menu.addAction(self.a_quit)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        ctrl.running_changed.connect(lambda _r: self.refresh())
        ctrl.mode_changed.connect(lambda _m: self.refresh())
        self.refresh()

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self.tray.show()

    def hide(self) -> None:
        self.tray.hide()

    def notify(self, title: str, text: str) -> None:
        self.tray.showMessage(title, text, self._icons[self.ctrl.running], 5000)

    def refresh(self) -> None:
        running = self.ctrl.running
        active = self.ctrl.mode == MODE_ACTIVE
        self.tray.setIcon(self._icons[running])
        self.a_camera.setText("Detener cámara" if running else "Iniciar reconocimiento")
        self.a_mode.setText("Volver a modo observación" if active else "Activar acciones")
        cam = "cámara ACTIVA" if running else "cámara apagada"
        mode = "acciones activas" if active else "modo observación"
        self.tray.setToolTip(f"Gesture Control · {cam} · {mode}")

    def _toggle_camera(self) -> None:
        if self.ctrl.running:
            self.ctrl.stop()
        else:
            self.ctrl.start()

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_requested.emit()

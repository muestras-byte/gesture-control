"""Ventana principal: navegación lateral, páginas y bandeja del sistema."""

from __future__ import annotations

import logging
import sys

from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.controller import AppController
from app.settings import Settings, save_settings
from ui.action_mapping import ActionMappingPage
from ui.activity_log import ActivityLogPage
from ui.dashboard import Dashboard
from ui.diagnostics_view import DiagnosticsPage
from ui.gesture_library import GestureLibraryPage
from ui.settings_view import SettingsPage
from ui.style import STYLESHEET
from ui.tray_manager import TrayManager, make_icon

log = logging.getLogger(__name__)

APP_NAME = "Gesture Control"
APP_VERSION = "0.1.0"


class MainWindow(QMainWindow):
    def __init__(self, ctrl: AppController, use_tray: bool = True) -> None:
        super().__init__()
        self.ctrl = ctrl
        self._quitting = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon())
        self.resize(1180, 760)
        self.setMinimumSize(960, 620)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setFixedWidth(210)
        side.setStyleSheet("background: #eeeeee;")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(8, 16, 8, 12)
        brand = QLabel(f"<b style='font-size:13pt'>{APP_NAME}</b><br>"
                       f"<span style='color:#616161'>versión {APP_VERSION}</span>")
        brand.setContentsMargins(10, 0, 0, 12)
        sl.addWidget(brand)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        sl.addWidget(self.nav, 1)
        self.cam_badge = QLabel()
        self.cam_badge.setContentsMargins(10, 6, 0, 0)
        sl.addWidget(self.cam_badge)
        root.addWidget(side)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.dashboard = Dashboard(ctrl)
        self.mapping = ActionMappingPage(ctrl)
        self.library = GestureLibraryPage(ctrl)
        self.settings_page = SettingsPage(ctrl)
        self.diagnostics = DiagnosticsPage(ctrl)
        self.history = ActivityLogPage(ctrl)
        for name, page in (("Panel", self.dashboard), ("Asignar gestos", self.mapping),
                           ("Biblioteca de gestos", self.library), ("Ajustes", self.settings_page),
                           ("Diagnóstico", self.diagnostics), ("Historial", self.history)):
            self.nav.addItem(name)
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self._on_nav)
        self.nav.setCurrentRow(0)

        # Botón de parada inmediata también por teclado (con la ventana enfocada).
        QShortcut(QKeySequence("Ctrl+Shift+X"), self, activated=ctrl.emergency_stop)

        self.tray: TrayManager | None = None
        if use_tray and TrayManager.available():
            self.tray = TrayManager(ctrl, self)
            self.tray.open_requested.connect(self.show_and_raise)
            self.tray.quit_requested.connect(self.quit_app)
            self.tray.show()

        ctrl.running_changed.connect(self._on_running)
        ctrl.error.connect(self._on_error)
        self._on_running(ctrl.running)

    # ------------------------------------------------------------ navegación
    def _on_nav(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        # Los perfiles pueden haber cambiado en otra página.
        page = self.stack.currentWidget()
        if page is self.mapping:
            self.mapping.reload_profiles()
        elif page is self.dashboard:
            self.dashboard.reload_profiles()

    def _on_running(self, running: bool) -> None:
        self.cam_badge.setText("<b style='color:#c42b1c'>● Cámara activa</b>" if running
                               else "<span style='color:#616161'>○ Cámara apagada</span>")

    def _on_error(self, message: str) -> None:
        log.error("Error: %s", message)
        if self.isVisible():
            QMessageBox.warning(self, APP_NAME, message)
        elif self.tray is not None:
            self.tray.notify(APP_NAME, message)

    # ------------------------------------------------------- ventana/bandeja
    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self.tray is not None and self.ctrl.settings.app.minimize_to_tray:
            event.ignore()
            self.hide()
            app = self.ctrl.settings.app
            if not app.tray_notice_shown:
                self.tray.notify(APP_NAME, "Sigue funcionando en la bandeja del sistema. "
                                 "Usa su menú para detener la cámara o salir.")
                app.tray_notice_shown = True
                save_settings(self.ctrl.settings)
            return
        event.accept()
        self.quit_app()

    def quit_app(self) -> None:
        """Salir completamente: apaga la cámara, detiene acciones y cierra el proceso.

        No depende de close(): con la ventana oculta en la bandeja, close() no
        genera closeEvent y el proceso (con la cámara) seguía vivo.
        """
        self._quitting = True
        self.ctrl.shutdown()
        if self.tray is not None:
            self.tray.hide()
        self.hide()
        QApplication.instance().quit()


def run_app(settings: Settings, minimized: bool = False, controller_hook=None) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLESHEET)
    app.setQuitOnLastWindowClosed(False)
    lock = _single_instance_lock()
    if lock is None:
        QMessageBox.information(None, APP_NAME, "Gesture Control ya está abierto. Búscalo en la "
                                "bandeja del sistema, junto al reloj.")
        return 0
    ctrl = AppController(settings)
    app.aboutToQuit.connect(ctrl.shutdown)  # cierre de sesión de Windows, etc.
    if controller_hook is not None:
        controller_hook(ctrl)
    win = MainWindow(ctrl)
    start_hidden = (minimized or settings.app.start_minimized) and win.tray is not None
    if not start_hidden:
        win.show()
    else:
        win.tray.notify(APP_NAME, "Gesture Control está en la bandeja. La cámara está apagada.")
    code = app.exec()
    ctrl.shutdown()
    lock.unlock()
    return code


def _single_instance_lock():
    """Evita dos copias abiertas peleando por la cámara."""
    from PySide6.QtCore import QLockFile

    from app.settings import user_data_dir

    path = user_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(path / "gesture_control.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        return None
    return lock

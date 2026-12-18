"""Historial: todas las acciones de la sesión, con filtro y acceso a los registros."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QUrl, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.controller import AppController
from app.settings import logs_dir
from engine.action_router import ExecutionRecord
from ui.dashboard import STATUS_NAMES
from ui.style import MUTED
from ui.widgets import page_header

MAX_ROWS = 2000


class ActivityLogPage(QWidget):
    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        self.records: list[ExecutionRecord] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(page_header(
            "Historial",
            "Gestos y acciones de esta sesión. El registro completo se guarda como texto "
            "(sin imágenes) en la carpeta de registros.",
        ))
        top = QHBoxLayout()
        top.addWidget(QLabel("Mostrar:"))
        self.filter = QComboBox()
        self.filter.addItem("Todo", None)
        for key, (name, _c) in STATUS_NAMES.items():
            self.filter.addItem(name, key)
        self.filter.currentIndexChanged.connect(lambda _i: self._rebuild())
        top.addWidget(self.filter)
        top.addStretch(1)
        clear = QPushButton("Limpiar vista")
        clear.clicked.connect(self._clear)
        open_logs = QPushButton("Abrir carpeta de registros")
        open_logs.clicked.connect(self._open_logs)
        top.addWidget(clear)
        top.addWidget(open_logs)
        lay.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Hora", "Perfil", "Gesto", "Acción", "Resultado"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        ctrl.action_recorded.connect(self._on_record)

    @Slot(object)
    def _on_record(self, rec: ExecutionRecord) -> None:
        self.records.append(rec)
        if len(self.records) > MAX_ROWS:
            del self.records[: len(self.records) - MAX_ROWS]
        if self._matches(rec):
            self._insert(rec)

    def _matches(self, rec: ExecutionRecord) -> bool:
        wanted = self.filter.currentData()
        return wanted is None or rec.status == wanted

    def _insert(self, rec: ExecutionRecord) -> None:
        g = self.ctrl.gesture_config.get(rec.gesture_id)
        a = self.ctrl.router.registry.get(rec.action_id)
        status, color = STATUS_NAMES.get(rec.status, (rec.status, MUTED))
        if rec.message:
            status = f"{status} · {rec.message}"
        values = (datetime.fromtimestamp(rec.timestamp).strftime("%H:%M:%S"), rec.profile,
                  g.name if g else rec.gesture_id,
                  a.name if a else rec.action_id, status)
        self.table.insertRow(0)
        for col, text in enumerate(values):
            item = QTableWidgetItem(text)
            if col == 4:
                item.setForeground(QColor(color))
            self.table.setItem(0, col, item)
        while self.table.rowCount() > MAX_ROWS:
            self.table.removeRow(self.table.rowCount() - 1)

    def _rebuild(self) -> None:
        self.table.setRowCount(0)
        for rec in self.records:
            if self._matches(rec):
                self._insert(rec)

    def _clear(self) -> None:
        self.records.clear()
        self.table.setRowCount(0)

    def _open_logs(self) -> None:
        path = logs_dir()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

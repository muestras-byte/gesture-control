"""Biblioteca de gestos: activar, desactivar y ajustar la sensibilidad de cada gesto."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.controller import AppController
from app.settings import GestureConfig, reset_gesture_config, save_gesture_config
from ui.style import OK, WARN
from ui.widgets import GESTURE_HELP, TYPE_NAMES, page_header

# Gestos que el control de seguridad necesita (armar / desarmar).
SAFETY_GESTURES = {"open_palm", "ok_sign"}


def _centered(widget: QWidget) -> QWidget:
    holder = QWidget()
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(12, 0, 0, 0)
    lay.addWidget(widget)
    return holder


class GestureLibraryPage(QWidget):
    COLS = ["Activo", "Gesto", "Tipo", "Cómo hacerlo", "Confianza mínima", "Estabilidad",
            "Espera entre usos"]

    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(page_header(
            "Biblioteca de gestos",
            "Confianza mínima: más alta = menos disparos accidentales. Estabilidad: cuánto "
            "tiempo debes sostener la posición. Espera: tiempo mínimo antes de repetir el gesto.",
        ))

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("subtitle")
        bottom.addWidget(self.status, 1)
        self.reset_btn = QPushButton("Restaurar valores de fábrica")
        self.reset_btn.clicked.connect(self._reset)
        self.save_btn = QPushButton("Guardar cambios")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._save)
        bottom.addWidget(self.reset_btn)
        bottom.addWidget(self.save_btn)
        lay.addLayout(bottom)
        self.load(ctrl.gesture_config)

    def load(self, config: GestureConfig) -> None:
        gestures = list(config.gestures.values())
        self.table.setRowCount(len(gestures))
        self._rows = []
        for row, g in enumerate(gestures):
            enabled = QCheckBox()
            enabled.setChecked(g.enabled)
            enabled.toggled.connect(self._mark_dirty)
            self.table.setCellWidget(row, 0, _centered(enabled))
            self.table.setItem(row, 1, QTableWidgetItem(g.name))
            self.table.setItem(row, 2, QTableWidgetItem(TYPE_NAMES.get(g.type, g.type)))
            self.table.setItem(row, 3, QTableWidgetItem(GESTURE_HELP.get(g.gesture_id, "")))

            conf = QDoubleSpinBox()
            conf.setRange(0.30, 0.99)
            conf.setSingleStep(0.05)
            conf.setDecimals(2)
            conf.setValue(g.min_confidence)
            stab = QSpinBox()
            stab.setRange(0, 1500)
            stab.setSingleStep(50)
            stab.setSuffix(" ms")
            stab.setValue(int(g.stability_ms))
            cool = QSpinBox()
            cool.setRange(0, 5000)
            cool.setSingleStep(100)
            cool.setSuffix(" ms")
            cool.setValue(int(g.cooldown_ms))
            if g.type in ("dynamic", "continuous"):
                stab.setEnabled(False)
                stab.setToolTip("Los movimientos no usan tiempo de estabilidad")
            for w in (conf, stab, cool):
                w.valueChanged.connect(self._mark_dirty)
            self.table.setCellWidget(row, 4, conf)
            self.table.setCellWidget(row, 5, stab)
            self.table.setCellWidget(row, 6, cool)
            self._rows.append((g.gesture_id, enabled, conf, stab, cool))
        self.table.resizeRowsToContents()
        self.status.setText("")

    def _mark_dirty(self, *_args) -> None:
        self.status.setText(f"<span style='color:{WARN}'>Hay cambios sin guardar.</span>")

    def current_config(self) -> GestureConfig:
        cfg = self.ctrl.gesture_config
        gestures = dict(cfg.gestures)
        for gid, enabled, conf, stab, cool in self._rows:
            gestures[gid] = replace(gestures[gid], enabled=enabled.isChecked(),
                                    min_confidence=conf.value(), stability_ms=float(stab.value()),
                                    cooldown_ms=float(cool.value()))
        return GestureConfig(gestures, dict(cfg.engine), dict(cfg.dynamic))

    def _save(self) -> None:
        config = self.current_config()
        off = [config.gestures[g].name for g in SAFETY_GESTURES
               if g in config.gestures and not config.gestures[g].enabled]
        if off and QMessageBox.warning(
            self, "Gesto de seguridad",
            "Apagaste " + " y ".join(off) + ", que se usan para armar o desarmar el control. "
            "Sin ellos tendrás que usar los botones del panel. ¿Guardar de todos modos?",
            QMessageBox.Yes | QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        save_gesture_config(config)
        self.ctrl.update_gesture_config(config)
        self.status.setText(f"<span style='color:{OK}'>Guardado y aplicado.</span>")

    def _reset(self) -> None:
        if QMessageBox.question(self, "Restaurar gestos",
                                "¿Volver todos los gestos a los valores de fábrica?") != QMessageBox.Yes:
            return
        config = reset_gesture_config()
        self.ctrl.update_gesture_config(config)
        self.load(config)
        self.status.setText(f"<span style='color:{OK}'>Valores de fábrica restaurados.</span>")

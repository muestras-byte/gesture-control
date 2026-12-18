"""Asignación de acciones: elegir qué hace cada gesto en cada perfil.

Las acciones salen del catálogo (ActionRegistry); los cambios se guardan al
instante en la copia del perfil del usuario y se aplican sin reiniciar.
"""

from __future__ import annotations

import logging

from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from actions.base_action import ActionError, BaseAction, validate_keys
from app.controller import AppController
from ui.style import DANGER, MUTED
from ui.widgets import GESTURE_HELP, TYPE_NAMES, page_header

log = logging.getLogger(__name__)

CATEGORY_NAMES = {
    "control": "Control", "windows": "Windows", "browser": "Navegador", "edición": "Edición",
    "multimedia": "Multimedia", "presentation": "Presentación", "general": "General",
}
CATEGORY_ORDER = ["general", "control", "windows", "browser", "edición", "multimedia", "presentation"]

# Parámetros editables: nombre -> (etiqueta, mínimo, máximo, sufijo)
PARAM_SPECS = {
    "step": ("Paso", 1, 10, " %"),
    "amount": ("Cantidad", 1, 50, ""),
}


def _keys_text(keys) -> str:
    return "+".join(keys or [])


def compatible_actions(registry, gesture_type: str) -> list[BaseAction]:
    """Acciones que tienen sentido para un tipo de gesto (perillas solo con giro)."""
    continuous = gesture_type == "continuous"
    out = []
    for aid in registry.ids():
        a = registry.get(aid)
        if aid == "none" or a.continuous == continuous:
            out.append(a)
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    return sorted(out, key=lambda a: (order.get(a.category, 99), a.name))


class ActionCombo(QComboBox):
    """Lista de acciones agrupadas por categoría (los títulos no se pueden elegir)."""

    def __init__(self, actions: list[BaseAction]) -> None:
        super().__init__()
        self.setMaxVisibleItems(25)
        model: QStandardItemModel = self.model()
        current = None
        for a in actions:
            if a.category != current:
                current = a.category
                self.addItem(f"— {CATEGORY_NAMES.get(current, current)} —")
                model.item(self.count() - 1).setEnabled(False)
            self.addItem("    " + a.name, a.action_id)

    def select(self, action_id: str) -> None:
        i = self.findData(action_id)
        self.setCurrentIndex(i if i >= 0 else self.findData("none"))


class ParamsEditor(QWidget):
    """Editor de parámetros según la acción elegida."""

    def __init__(self, on_change) -> None:
        super().__init__()
        self._on_change = on_change
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(4, 0, 4, 0)
        self._widgets: dict[str, QWidget] = {}

    def set_action(self, action: BaseAction | None, params: dict) -> None:
        while self._lay.count():
            w = self._lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self._widgets = {}
        if action is None:
            return
        values = action.params(params)
        for name, default in action.default_params.items():
            if name == "keys":
                edit = QLineEdit(_keys_text(values.get("keys")))
                edit.setPlaceholderText("p. ej. ctrl+shift+t")
                edit.setToolTip("Teclas separadas por +. Ejemplos: ctrl+c, win+e, alt+f4, f5")
                edit.editingFinished.connect(self._on_change)
                self._lay.addWidget(edit)
                self._widgets[name] = edit
            elif name in PARAM_SPECS:
                label, lo, hi, suffix = PARAM_SPECS[name]
                spin = QSpinBox()
                spin.setRange(lo, hi)
                spin.setSuffix(suffix)
                spin.setValue(int(values.get(name, default)))
                spin.setPrefix(f"{label}: ")
                spin.valueChanged.connect(lambda _v: self._on_change())
                self._lay.addWidget(spin)
                self._widgets[name] = spin
        if not self._widgets:
            dash = QLabel("—")
            dash.setStyleSheet(f"color:{MUTED}")
            self._lay.addWidget(dash)
        self._lay.addStretch(1)

    def values(self) -> dict:
        """Devuelve los parámetros; lanza ActionError si un atajo no es válido."""
        out = {}
        for name, w in self._widgets.items():
            if isinstance(w, QLineEdit):
                text = w.text().strip().lower().replace(" ", "")
                keys = [k for k in text.split("+") if k]
                try:
                    out[name] = list(validate_keys(keys))
                    w.setStyleSheet("")
                except ActionError:
                    w.setStyleSheet(f"border: 1px solid {DANGER};")
                    raise
            else:
                out[name] = w.value()
        return out


class ActionMappingPage(QWidget):
    COLS = ["Activo", "Gesto", "Tipo", "Acción", "Parámetros"]

    def __init__(self, ctrl: AppController) -> None:
        super().__init__()
        self.setObjectName("page")
        self.ctrl = ctrl
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(page_header(
            "Asignar gestos",
            "Elige qué hace cada gesto. Los cambios se guardan al momento y se aplican sin "
            "reiniciar. Las perillas (volumen, brillo, scroll) solo se asignan al gesto de giro.",
        ))

        top = QHBoxLayout()
        top.addWidget(QLabel("Perfil a editar:"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(180)
        self.profile_combo.currentIndexChanged.connect(lambda _i: self.load())
        top.addWidget(self.profile_combo)
        self.desc = QLabel()
        self.desc.setObjectName("subtitle")
        top.addWidget(self.desc, 1)
        self.reset_btn = QPushButton("Restaurar perfil de fábrica")
        self.reset_btn.clicked.connect(self._reset)
        top.addWidget(self.reset_btn)
        lay.addLayout(top)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)

        self.status = QLabel()
        self.status.setObjectName("subtitle")
        lay.addWidget(self.status)
        self.reload_profiles()

    # ------------------------------------------------------------ carga
    def reload_profiles(self) -> None:
        pm = self.ctrl.router.profiles
        keep = self.profile_combo.currentData() or pm.active_id
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in pm.list():
            label = p.name + ("  (activo)" if p.profile_id == pm.active_id else "")
            self.profile_combo.addItem(label, p.profile_id)
        self.profile_combo.setCurrentIndex(max(self.profile_combo.findData(keep), 0))
        self.profile_combo.blockSignals(False)
        self.load()

    @property
    def profile_id(self) -> str:
        return self.profile_combo.currentData()

    def load(self) -> None:
        pm = self.ctrl.router.profiles
        pid = self.profile_id
        if pid is None:
            return
        profile = pm.profiles[pid]
        self.desc.setText(profile.description)
        registry = self.ctrl.router.registry
        gestures = list(self.ctrl.gesture_config.gestures.values())
        self._loading = True
        self.table.setRowCount(len(gestures))
        self._rows: list[tuple[str, QCheckBox, ActionCombo, ParamsEditor]] = []
        for row, g in enumerate(gestures):
            m = profile.mappings.get(g.gesture_id)
            enabled = QCheckBox()
            enabled.setChecked(bool(m.enabled) if m else True)
            enabled.setToolTip("Desmarca para que este gesto no haga nada en este perfil")
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(12, 0, 0, 0)
            hl.addWidget(enabled)
            self.table.setCellWidget(row, 0, holder)

            name = QTableWidgetItem(g.name + ("" if g.enabled else "  (gesto apagado)"))
            name.setToolTip(GESTURE_HELP.get(g.gesture_id, ""))
            self.table.setItem(row, 1, name)
            self.table.setItem(row, 2, QTableWidgetItem(TYPE_NAMES.get(g.type, g.type)))

            combo = ActionCombo(compatible_actions(registry, g.type))
            combo.select(m.action if m else "none")
            self.table.setCellWidget(row, 3, combo)

            editor = ParamsEditor(lambda r=row: self._save_row(r))
            editor.set_action(registry.get(combo.currentData()), m.params if m else {})
            self.table.setCellWidget(row, 4, editor)

            combo.currentIndexChanged.connect(lambda _i, r=row: self._on_action_changed(r))
            enabled.toggled.connect(lambda _c, r=row: self._save_row(r))
            self._rows.append((g.gesture_id, enabled, combo, editor))
        self.table.resizeRowsToContents()
        self._loading = False
        self.status.setText("")

    # ---------------------------------------------------------- cambios
    def _on_action_changed(self, row: int) -> None:
        gid, _en, combo, editor = self._rows[row]
        action = self.ctrl.router.registry.get(combo.currentData())
        editor.set_action(action, {})
        self._save_row(row)

    def _save_row(self, row: int) -> None:
        if self._loading:
            return
        gid, enabled, combo, editor = self._rows[row]
        action_id = combo.currentData() or "none"
        try:
            params = editor.values()
        except ActionError as exc:
            self.status.setText(f"<span style='color:{DANGER}'>No guardado: {exc}</span>")
            return
        self.ctrl.router.profiles.set_mapping(gid, action_id, params, enabled.isChecked(),
                                              self.profile_id)
        g = self.ctrl.gesture_config.get(gid)
        a = self.ctrl.router.registry.get(action_id)
        self.status.setText(f"Guardado: {g.name if g else gid} → {a.name if a else action_id}")
        log.info("Asignación %s/%s -> %s %s", self.profile_id, gid, action_id, params)

    def _reset(self) -> None:
        pid = self.profile_id
        name = self.profile_combo.currentText()
        if QMessageBox.question(
            self, "Restaurar perfil",
            f"¿Volver el perfil «{name}» a sus asignaciones de fábrica?",
        ) != QMessageBox.Yes:
            return
        self.ctrl.router.profiles.reset_profile(pid)
        self.reload_profiles()
        self.status.setText("Perfil restaurado a los valores de fábrica.")

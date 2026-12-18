"""Acciones de navegación entre pestañas (navegadores, editores, etc.)."""

from __future__ import annotations

from actions.base_action import BaseAction, HotkeyAction


def browser_actions() -> list[BaseAction]:
    return [
        HotkeyAction("next_tab", "Pestaña siguiente (Ctrl+Tab)", ("ctrl", "tab"), "browser"),
        HotkeyAction("prev_tab", "Pestaña anterior (Ctrl+Shift+Tab)", ("ctrl", "shift", "tab"), "browser"),
        HotkeyAction("browser_back", "Atrás (Alt+Izquierda)", ("alt", "left"), "browser"),
        HotkeyAction("browser_forward", "Adelante (Alt+Derecha)", ("alt", "right"), "browser"),
    ]

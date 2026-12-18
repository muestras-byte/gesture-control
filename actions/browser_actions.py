"""Acciones de navegación entre pestañas (navegadores, editores, etc.)."""

from __future__ import annotations

from actions.base_action import BaseAction, HotkeyAction


def browser_actions() -> list[BaseAction]:
    return [
        HotkeyAction("next_tab", "Pestaña siguiente (Ctrl+Tab)", ("ctrl", "tab"), "browser"),
        HotkeyAction("prev_tab", "Pestaña anterior (Ctrl+Shift+Tab)", ("ctrl", "shift", "tab"), "browser"),
        HotkeyAction("browser_back", "Atrás (Alt+Izquierda)", ("alt", "left"), "browser"),
        HotkeyAction("browser_forward", "Adelante (Alt+Derecha)", ("alt", "right"), "browser"),
        HotkeyAction("new_tab", "Nueva pestaña (Ctrl+T)", ("ctrl", "t"), "browser"),
        HotkeyAction("close_tab", "Cerrar pestaña (Ctrl+W)", ("ctrl", "w"), "browser"),
        HotkeyAction("reopen_tab", "Reabrir pestaña cerrada (Ctrl+Shift+T)", ("ctrl", "shift", "t"), "browser"),
        HotkeyAction("refresh", "Recargar (F5)", ("f5",), "browser"),
        HotkeyAction("zoom_in", "Acercar (Ctrl+Más)", ("ctrl", "add"), "browser"),
        HotkeyAction("zoom_out", "Alejar (Ctrl+Menos)", ("ctrl", "subtract"), "browser"),
        HotkeyAction("fullscreen", "Pantalla completa (F11)", ("f11",), "browser"),
    ]

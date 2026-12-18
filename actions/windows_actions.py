"""Acciones de Windows (ratón, scroll, cambio de aplicación) y backend PyAutoGUI."""

from __future__ import annotations

import logging

from actions.base_action import ActionError, ActionResult, BaseAction, HotkeyAction

log = logging.getLogger(__name__)


class PyAutoGUIInput:
    """Teclado y ratón reales mediante PyAutoGUI.

    Se mantiene el FAILSAFE de PyAutoGUI: llevar el puntero a una esquina de la
    pantalla cancela la acción en curso (el ActionRouter lo trata como parada
    de emergencia).
    """

    def __init__(self) -> None:
        import pyautogui

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.0  # sin espera artificial entre llamadas
        self._pg = pyautogui

    def hotkey(self, *keys: str) -> None:
        self._pg.hotkey(*keys)

    def press(self, key: str) -> None:
        self._pg.press(key)

    def click(self, clicks: int = 1) -> None:
        self._pg.click(clicks=clicks, interval=0.08)

    def scroll(self, amount: int) -> None:
        self._pg.scroll(amount)

    # ------------------------------------------------------- modo puntero
    def move_to(self, x: float, y: float) -> None:
        w, h = self._pg.size()
        # A 1 px del borde: las esquinas exactas disparan el FAILSAFE.
        px = min(max(int(round(x * (w - 1))), 1), w - 2)
        py = min(max(int(round(y * (h - 1))), 1), h - 2)
        self._pg.moveTo(px, py, _pause=False)

    def mouse_down(self, button: str = "left") -> None:
        self._pg.mouseDown(button=button, _pause=False)

    def mouse_up(self, button: str = "left") -> None:
        self._pg.mouseUp(button=button, _pause=False)

    def click_button(self, button: str = "left") -> None:
        self._pg.click(button=button, _pause=False)


def is_failsafe_error(exc: BaseException) -> bool:
    return type(exc).__name__ == "FailSafeException"


class ClickAction(BaseAction):
    category = "windows"

    def __init__(self, action_id: str, name: str, clicks: int) -> None:
        self.action_id = action_id
        self.name = name
        self.clicks = clicks

    def execute(self, ctx, params):
        self._input(ctx).click(self.clicks)
        return ActionResult(True, f"{self.clicks} clic(s) en la posición actual del puntero")


class ScrollAction(BaseAction):
    category = "windows"
    default_params = {"amount": 5}

    def __init__(self, action_id: str, name: str, direction: int) -> None:
        self.action_id = action_id
        self.name = name
        self.direction = direction

    def execute(self, ctx, params):
        try:
            amount = int(params.get("amount", 5))
        except (TypeError, ValueError) as exc:
            raise ActionError("amount debe ser un número entero") from exc
        amount = max(1, min(abs(amount), 50))
        # En PyAutoGUI cada unidad equivale a un "clic" de rueda (120 en Windows).
        self._input(ctx).scroll(self.direction * amount * 120)
        return ActionResult(True, f"scroll {'arriba' if self.direction > 0 else 'abajo'} {amount}")


class RightClickAction(BaseAction):
    action_id = "right_click"
    name = "Clic derecho"
    category = "windows"

    def execute(self, ctx, params):
        self._input(ctx).click_button("right")
        return ActionResult(True, "clic derecho en la posición actual del puntero")


class ScrollKnobAction(BaseAction):
    """Perilla de scroll: girar a la derecha baja la página, a la izquierda la sube."""

    action_id = "scroll_knob"
    name = "Perilla de scroll"
    category = "windows"
    continuous = True
    default_params = {"amount": 2}

    def execute(self, ctx, params):
        try:
            ticks = int(params.get("value", 0))
            amount = max(1, min(abs(int(params.get("amount", 2))), 20))
        except (TypeError, ValueError) as exc:
            raise ActionError("Parámetros de perilla inválidos") from exc
        if ticks:
            self._input(ctx).scroll(-ticks * amount * 120)
        return ActionResult(True, f"scroll {ticks:+d}")


def windows_actions() -> list[BaseAction]:
    return [
        ClickAction("left_click", "Clic izquierdo", 1),
        ClickAction("double_click", "Doble clic", 2),
        RightClickAction(),
        ScrollAction("scroll_up", "Scroll hacia arriba", +1),
        ScrollAction("scroll_down", "Scroll hacia abajo", -1),
        ScrollKnobAction(),
        HotkeyAction("alt_tab", "Cambiar aplicación (Alt+Tab)", ("alt", "tab"), "windows"),
        HotkeyAction("show_desktop", "Mostrar escritorio (Win+D)", ("win", "d"), "windows"),
        HotkeyAction("task_view", "Vista de tareas (Win+Tab)", ("win", "tab"), "windows"),
        HotkeyAction("minimize_window", "Minimizar ventana (Win+Abajo)", ("win", "down"), "windows"),
        HotkeyAction("maximize_window", "Maximizar ventana (Win+Arriba)", ("win", "up"), "windows"),
        HotkeyAction("snap_left", "Ventana a la izquierda (Win+Izquierda)", ("win", "left"), "windows"),
        HotkeyAction("snap_right", "Ventana a la derecha (Win+Derecha)", ("win", "right"), "windows"),
        HotkeyAction("screenshot", "Recorte de pantalla (Win+Shift+S)", ("win", "shift", "s"), "windows"),
        HotkeyAction("lock_screen", "Bloquear sesión (Win+L)", ("win", "l"), "windows"),
        HotkeyAction("copy", "Copiar (Ctrl+C)", ("ctrl", "c"), "edición"),
        HotkeyAction("paste", "Pegar (Ctrl+V)", ("ctrl", "v"), "edición"),
        HotkeyAction("cut", "Cortar (Ctrl+X)", ("ctrl", "x"), "edición"),
        HotkeyAction("undo", "Deshacer (Ctrl+Z)", ("ctrl", "z"), "edición"),
        HotkeyAction("redo", "Rehacer (Ctrl+Y)", ("ctrl", "y"), "edición"),
        HotkeyAction("select_all", "Seleccionar todo (Ctrl+A)", ("ctrl", "a"), "edición"),
        HotkeyAction("save", "Guardar (Ctrl+S)", ("ctrl", "s"), "edición"),
        HotkeyAction("enter", "Enter", ("enter",), "edición"),
        HotkeyAction("escape", "Escape", ("esc",), "edición"),
        HotkeyAction("page_up", "Página arriba", ("pageup",), "edición"),
        HotkeyAction("page_down", "Página abajo", ("pagedown",), "edición"),
    ]

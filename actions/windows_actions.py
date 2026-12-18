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


def windows_actions() -> list[BaseAction]:
    return [
        ClickAction("left_click", "Clic izquierdo", 1),
        ClickAction("double_click", "Doble clic", 2),
        ScrollAction("scroll_up", "Scroll hacia arriba", +1),
        ScrollAction("scroll_down", "Scroll hacia abajo", -1),
        HotkeyAction("alt_tab", "Cambiar aplicación (Alt+Tab)", ("alt", "tab"), "windows"),
        HotkeyAction("show_desktop", "Mostrar escritorio (Win+D)", ("win", "d"), "windows"),
    ]

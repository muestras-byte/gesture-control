"""Abstracción de acciones.

Una acción recibe parámetros y un ActionContext con los "backends" del sistema
(teclado/ratón y volumen). Los backends reales usan PyAutoGUI y pycaw en
Windows; las pruebas usan backends falsos. Ninguna acción ejecuta comandos de
consola ni programas arbitrarios.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol


class InputBackend(Protocol):
    def hotkey(self, *keys: str) -> None: ...
    def press(self, key: str) -> None: ...
    def click(self, clicks: int = 1) -> None: ...
    def scroll(self, amount: int) -> None: ...
    # Modo puntero (coordenadas 0-1 de la pantalla principal).
    def move_to(self, x: float, y: float) -> None: ...
    def mouse_down(self, button: str = "left") -> None: ...
    def mouse_up(self, button: str = "left") -> None: ...
    def click_button(self, button: str = "left") -> None: ...


class VolumeBackend(Protocol):
    def get_level(self) -> float: ...          # 0.0 - 1.0
    def set_level(self, level: float) -> None: ...
    def get_mute(self) -> bool: ...
    def set_mute(self, mute: bool) -> None: ...


class BrightnessBackend(Protocol):
    def get_level(self) -> float: ...          # 0 - 100
    def set_level(self, level: float) -> None: ...


@dataclass
class ActionContext:
    input: Optional[InputBackend] = None
    volume: Optional[VolumeBackend] = None
    brightness: Optional[BrightnessBackend] = None


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    message: str = ""


class ActionError(RuntimeError):
    pass


class BaseAction(ABC):
    """Acción ejecutable. Subclases definen id, nombre y execute()."""

    action_id: str = ""
    name: str = ""
    category: str = "general"
    # Las acciones de control (armar/desarmar) no requieren estar armado.
    requires_arming: bool = True
    # Las acciones continuas reciben pasos de giro (perilla) en params["value"].
    continuous: bool = False
    default_params: dict[str, Any] = {}

    def params(self, overrides: Optional[dict] = None) -> dict[str, Any]:
        return {**self.default_params, **(overrides or {})}

    def run(self, ctx: ActionContext, params: Optional[dict] = None) -> ActionResult:
        try:
            return self.execute(ctx, self.params(params))
        except ActionError as exc:
            return ActionResult(False, str(exc))

    @abstractmethod
    def execute(self, ctx: ActionContext, params: dict[str, Any]) -> ActionResult: ...

    @staticmethod
    def _input(ctx: ActionContext) -> InputBackend:
        if ctx.input is None:
            raise ActionError("Control de teclado y ratón no disponible")
        return ctx.input

    @staticmethod
    def _volume(ctx: ActionContext) -> VolumeBackend:
        if ctx.volume is None:
            raise ActionError("Control de volumen no disponible")
        return ctx.volume

    @staticmethod
    def _brightness(ctx: ActionContext) -> BrightnessBackend:
        if ctx.brightness is None:
            raise ActionError("Control de brillo no disponible en esta pantalla")
        return ctx.brightness


# Teclas permitidas para atajos: nada que escriba texto libre ni ejecute comandos.
_ALLOWED_KEYS = (
    {chr(c) for c in range(ord("a"), ord("z") + 1)}
    | {str(d) for d in range(10)}
    | {f"f{i}" for i in range(1, 25)}
    | {"ctrl", "ctrlleft", "ctrlright", "alt", "altleft", "altright", "shift",
       "shiftleft", "shiftright", "win", "winleft", "winright",
       "tab", "enter", "esc", "space", "backspace", "delete", "insert",
       "home", "end", "pageup", "pagedown", "up", "down", "left", "right",
       "volumeup", "volumedown", "volumemute", "playpause", "nexttrack",
       "prevtrack", "stop", "printscreen", "add", "subtract",
       "+", "-", ",", ".", "/", ";", "[", "]"}
)


def validate_keys(keys) -> tuple[str, ...]:
    if not isinstance(keys, (list, tuple)) or not keys:
        raise ActionError("El atajo debe ser una lista de teclas")
    if len(keys) > 4:
        raise ActionError("Un atajo admite como máximo 4 teclas")
    out = []
    for k in keys:
        key = str(k).lower()
        if key not in _ALLOWED_KEYS:
            raise ActionError(f"Tecla no permitida en atajos: {k!r}")
        out.append(key)
    return tuple(out)


class HotkeyAction(BaseAction):
    """Pulsa una combinación de teclas fija."""

    def __init__(self, action_id: str, name: str, keys: tuple[str, ...], category: str) -> None:
        self.action_id = action_id
        self.name = name
        self.category = category
        self.keys = validate_keys(keys)

    def execute(self, ctx, params):
        inp = self._input(ctx)
        if len(self.keys) == 1:
            inp.press(self.keys[0])
        else:
            inp.hotkey(*self.keys)
        return ActionResult(True, "+".join(self.keys))


class CustomHotkeyAction(BaseAction):
    """Atajo configurable desde el perfil: {"keys": ["ctrl", "c"]}."""

    action_id = "hotkey"
    name = "Atajo de teclado"
    category = "windows"
    default_params = {"keys": []}

    def execute(self, ctx, params):
        keys = validate_keys(params.get("keys"))
        self._input(ctx).hotkey(*keys)
        return ActionResult(True, "+".join(keys))


class NoAction(BaseAction):
    action_id = "none"
    name = "Sin acción"
    requires_arming = False

    def execute(self, ctx, params):
        return ActionResult(True, "sin acción")


@dataclass
class ActionRegistry:
    actions: dict[str, BaseAction] = field(default_factory=dict)

    def register(self, action: BaseAction) -> None:
        if not action.action_id:
            raise ValueError("La acción necesita action_id")
        if action.action_id in self.actions:
            raise ValueError(f"Acción duplicada: {action.action_id}")
        self.actions[action.action_id] = action

    def get(self, action_id: str) -> Optional[BaseAction]:
        return self.actions.get(action_id)

    def __contains__(self, action_id: str) -> bool:
        return action_id in self.actions

    def ids(self) -> list[str]:
        return sorted(self.actions)

"""Volumen y reproducción. El volumen usa la API de audio de Windows (pycaw)."""

from __future__ import annotations

import logging

from actions.base_action import ActionError, ActionResult, BaseAction, HotkeyAction

log = logging.getLogger(__name__)


class PycawVolume:
    """Volumen maestro del dispositivo de salida predeterminado.

    Se crea en el hilo que lo usa: COM se inicializa por hilo.
    """

    def __init__(self) -> None:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        self._endpoint = AudioUtilities.GetSpeakers().EndpointVolume

    def get_level(self) -> float:
        return float(self._endpoint.GetMasterVolumeLevelScalar())

    def set_level(self, level: float) -> None:
        self._endpoint.SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)

    def get_mute(self) -> bool:
        return bool(self._endpoint.GetMute())

    def set_mute(self, mute: bool) -> None:
        self._endpoint.SetMute(1 if mute else 0, None)


class VolumeStepAction(BaseAction):
    category = "multimedia"
    default_params = {"step": 5}

    def __init__(self, action_id: str, name: str, direction: int) -> None:
        self.action_id = action_id
        self.name = name
        self.direction = direction

    def execute(self, ctx, params):
        try:
            step = float(params.get("step", 5))
        except (TypeError, ValueError) as exc:
            raise ActionError("step debe ser un número") from exc
        step = max(1.0, min(step, 25.0)) / 100.0
        vol = self._volume(ctx)
        new = max(0.0, min(1.0, vol.get_level() + self.direction * step))
        vol.set_level(new)
        if self.direction > 0 and vol.get_mute():
            vol.set_mute(False)  # subir volumen quita el silencio
        return ActionResult(True, f"volumen {round(new * 100)}%")


class ToggleMuteAction(BaseAction):
    action_id = "mute_toggle"
    name = "Silenciar / reactivar audio"
    category = "multimedia"

    def execute(self, ctx, params):
        vol = self._volume(ctx)
        muted = not vol.get_mute()
        vol.set_mute(muted)
        return ActionResult(True, "silenciado" if muted else "audio reactivado")


class ScreenBrightness:
    """Brillo de la pantalla principal con screen_brightness_control.

    Funciona en pantallas de portátil (WMI) y en muchos monitores externos con
    DDC/CI activado en su menú. Si la pantalla no lo admite, falla al crearse.
    """

    def __init__(self, display: int = 0) -> None:
        import screen_brightness_control as sbc

        self._sbc = sbc
        self.display = display
        self.get_level()  # comprobar que la pantalla responde

    def get_level(self) -> float:
        return float(self._sbc.get_brightness(display=self.display)[0])

    def set_level(self, level: float) -> None:
        self._sbc.set_brightness(int(round(max(0.0, min(100.0, level)))), display=self.display)


def _knob_steps(params) -> tuple[int, float]:
    try:
        ticks = int(params.get("value", 0))
        step = float(params.get("step", 2))
    except (TypeError, ValueError) as exc:
        raise ActionError("Parámetros de perilla inválidos") from exc
    return ticks, max(0.5, min(step, 10.0))


class VolumeKnobAction(BaseAction):
    """Perilla de volumen: cada paso de giro cambia `step` puntos porcentuales."""

    action_id = "volume_knob"
    name = "Perilla de volumen"
    category = "multimedia"
    continuous = True
    default_params = {"step": 2}

    def execute(self, ctx, params):
        ticks, step = _knob_steps(params)
        vol = self._volume(ctx)
        new = max(0.0, min(1.0, vol.get_level() + ticks * step / 100.0))
        vol.set_level(new)
        if ticks > 0 and vol.get_mute():
            vol.set_mute(False)
        return ActionResult(True, f"volumen {round(new * 100)}%")


class BrightnessKnobAction(BaseAction):
    action_id = "brightness_knob"
    name = "Perilla de brillo"
    category = "multimedia"
    continuous = True
    default_params = {"step": 3}

    def execute(self, ctx, params):
        ticks, step = _knob_steps(params)
        br = self._brightness(ctx)
        new = max(0.0, min(100.0, br.get_level() + ticks * step))
        br.set_level(new)
        return ActionResult(True, f"brillo {round(new)}%")


def multimedia_actions() -> list[BaseAction]:
    return [
        VolumeStepAction("volume_up", "Subir volumen", +1),
        VolumeStepAction("volume_down", "Bajar volumen", -1),
        ToggleMuteAction(),
        VolumeKnobAction(),
        BrightnessKnobAction(),
        HotkeyAction("play_pause", "Reproducir / pausar", ("playpause",), "multimedia"),
        HotkeyAction("next_track", "Pista siguiente", ("nexttrack",), "multimedia"),
        HotkeyAction("prev_track", "Pista anterior", ("prevtrack",), "multimedia"),
        HotkeyAction("media_stop", "Detener reproducción", ("stop",), "multimedia"),
    ]

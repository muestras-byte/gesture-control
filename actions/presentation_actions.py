"""Acciones para presentaciones (PowerPoint, visores PDF, Google Slides...)."""

from __future__ import annotations

from actions.base_action import BaseAction, HotkeyAction


def presentation_actions() -> list[BaseAction]:
    return [
        HotkeyAction("next_slide", "Diapositiva siguiente", ("right",), "presentation"),
        HotkeyAction("prev_slide", "Diapositiva anterior", ("left",), "presentation"),
        HotkeyAction("start_presentation", "Iniciar presentación (F5)", ("f5",), "presentation"),
        HotkeyAction("end_presentation", "Terminar presentación (Esc)", ("esc",), "presentation"),
    ]

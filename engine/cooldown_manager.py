"""Tiempos de espera entre ejecuciones: uno global y uno por gesto."""

from __future__ import annotations

from typing import Optional


class CooldownManager:
    def __init__(self, global_ms: float = 300.0) -> None:
        self.global_ms = global_ms
        self._global_until = float("-inf")
        self._until: dict[str, float] = {}

    def start(self, gesture_id: str, now_ms: float, gesture_ms: float) -> None:
        self._global_until = max(self._global_until, now_ms + self.global_ms)
        self._until[gesture_id] = now_ms + gesture_ms

    def active(self, now_ms: float, gesture_id: Optional[str] = None) -> bool:
        if now_ms < self._global_until:
            return True
        return gesture_id is not None and now_ms < self._until.get(gesture_id, float("-inf"))

    def remaining_ms(self, now_ms: float, gesture_id: Optional[str] = None) -> float:
        until = self._global_until
        if gesture_id is not None:
            until = max(until, self._until.get(gesture_id, float("-inf")))
        return max(0.0, until - now_ms)

    def reset(self) -> None:
        self._global_until = float("-inf")
        self._until.clear()

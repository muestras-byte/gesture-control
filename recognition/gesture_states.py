"""Máquina de estados de confirmación de gestos.

IDLE       sin mano.
TRACKING   mano detectada, sin gesto candidato.
CANDIDATE  posible gesto: debe mantenerse `stability_ms` para confirmarse.
CONFIRMED  gesto validado (también mientras se sigue sosteniendo).
COOLDOWN   espera obligatoria tras una confirmación; no se aceptan candidatos.

Un gesto sostenido se confirma una sola vez: queda "enganchado" (latched) y no
vuelve a dispararse hasta que la mano lo suelte durante `release_ms`.
"""

from __future__ import annotations

import enum
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Optional


class GestureState(enum.Enum):
    IDLE = "idle"
    TRACKING = "tracking"
    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    COOLDOWN = "cooldown"


class RejectReason(str, enum.Enum):
    UNSTABLE = "unstable"            # el candidato desapareció antes de estabilizarse
    CHANGED = "changed"              # otro gesto reemplazó al candidato
    TRACKING_LOST = "tracking_lost"  # se perdió la mano durante la candidatura
    LOW_CONFIDENCE = "low_confidence"
    AMBIGUOUS = "ambiguous"          # dos gestos incompatibles a la vez


@dataclass(frozen=True)
class Confirmation:
    gesture_id: str
    confidence: float     # media durante la candidatura
    duration_ms: float    # cuánto se sostuvo antes de confirmarse


@dataclass
class _Candidate:
    gesture_id: str
    start_ms: float
    last_seen_ms: float
    conf_sum: float = 0.0
    frames: int = 0

    def add(self, conf: float, now: float) -> None:
        self.conf_sum += conf
        self.frames += 1
        self.last_seen_ms = now

    @property
    def mean_confidence(self) -> float:
        return self.conf_sum / self.frames if self.frames else 0.0


@dataclass
class GestureStateMachine:
    stability_ms: Callable[[str], float]
    grace_ms: float = 120.0
    release_ms: float = 150.0
    state: GestureState = GestureState.IDLE
    latched: Optional[str] = None
    rejections: Counter = field(default_factory=Counter)
    _candidate: Optional[_Candidate] = None
    _latched_last_seen: float = 0.0

    @property
    def candidate(self) -> Optional[str]:
        return self._candidate.gesture_id if self._candidate else None

    def candidate_progress(self, now_ms: float) -> float:
        """Fracción del tiempo de estabilidad cumplido por el candidato (0-1)."""
        c = self._candidate
        if c is None:
            return 0.0
        need = self.stability_ms(c.gesture_id)
        return 1.0 if need <= 0 else min(1.0, (now_ms - c.start_ms) / need)

    def reject(self, reason: RejectReason) -> None:
        self.rejections[reason.value] += 1

    def latch(self, gesture_id: Optional[str], now_ms: float) -> None:
        """Marca un gesto como ya ejecutado mientras siga sostenido."""
        self.latched = gesture_id
        self._latched_last_seen = now_ms
        self._candidate = None

    def reset(self) -> None:
        self.state = GestureState.IDLE
        self.latched = None
        self._candidate = None

    def hand_lost(self) -> None:
        if self._candidate is not None:
            self.reject(RejectReason.TRACKING_LOST)
        self.reset()

    def update(self, seen: Optional[str], confidence: float, now_ms: float,
               cooling_down: bool, hold_latch: bool = False) -> Optional[Confirmation]:
        """Avanza un fotograma con mano. `seen` = gesto estático aceptado o None.

        hold_latch: no liberar el gesto enganchado en este fotograma (p. ej. la
        mano se está moviendo y la pose no se puede evaluar).
        """
        # Mantener o liberar el gesto enganchado.
        if self.latched is not None:
            if seen == self.latched or (hold_latch and seen is None):
                self._latched_last_seen = now_ms
            elif now_ms - self._latched_last_seen >= self.release_ms:
                self.latched = None

        if cooling_down:
            self._candidate = None
            self.state = GestureState.COOLDOWN
            return None

        if seen is not None and seen == self.latched:
            self._candidate = None
            self.state = GestureState.CONFIRMED
            return None

        c = self._candidate
        if seen is None:
            if c is not None and now_ms - c.last_seen_ms > self.grace_ms:
                self.reject(RejectReason.UNSTABLE)
                self._candidate = c = None
            self.state = GestureState.CANDIDATE if c else GestureState.TRACKING
            return None

        if c is None or c.gesture_id != seen:
            if c is not None:
                self.reject(RejectReason.CHANGED)
            c = self._candidate = _Candidate(seen, now_ms, now_ms)

        c.add(confidence, now_ms)
        if now_ms - c.start_ms >= self.stability_ms(seen):
            result = Confirmation(seen, round(c.mean_confidence, 4), now_ms - c.start_ms)
            self.latch(seen, now_ms)
            self.state = GestureState.CONFIRMED
            return result
        self.state = GestureState.CANDIDATE
        return None

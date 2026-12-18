"""Modo puntero: la mano mueve el cursor como un láser de realidad virtual.

- Posición: centro de la palma (no se mueve al pellizcar), dentro de un área
  central de la imagen que se proyecta sobre toda la pantalla.
- Clic izquierdo: pulgar con índice. Mantenerlo cerrado = arrastrar.
- Clic derecho: pulgar con medio.
- Salir: puño sostenido.

Solo calcula datos; mover el ratón es trabajo del ActionRouter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from perception.landmark_processor import HandLandmarks

WRIST, THUMB_TIP, INDEX_MCP, INDEX_TIP, MIDDLE_MCP, MIDDLE_TIP, PINKY_MCP = 0, 4, 5, 8, 9, 12, 17


@dataclass
class PointerParams:
    region: float = 0.6            # fracción de la imagen que cubre toda la pantalla
    center_y: float = 0.45         # la mano suele estar algo por encima del centro
    min_cutoff: float = 1.0        # filtro One Euro del cursor (Hz en reposo)
    beta: float = 6.0              # respuesta a la velocidad
    deadzone: float = 0.0015       # movimientos menores (en pantalla 0-1) se ignoran
    press: float = 0.28            # distancia punta-punta / palma para "cerrar"
    release: float = 0.42          # distancia para "abrir" (histéresis)
    min_reach: float = 0.95        # el dedo que hace clic debe estar lejos de la muñeca
                                   # (en un puño las puntas quedan cerca del pulgar)
    freeze_ms: float = 180.0       # cursor quieto al empezar un clic (evita que salte)
    exit_hold_ms: float = 600.0    # puño sostenido para salir


@dataclass
class PointerFrame:
    x: float                       # 0-1 de la pantalla
    y: float
    left: bool                     # botón izquierdo presionado
    right: bool
    events: list[str] = field(default_factory=list)   # left_down, left_up, right_click
    exit: bool = False


def _alpha(cutoff: float, dt: float) -> float:
    tau = 1.0 / (2.0 * np.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class PointerTracker:
    def __init__(self, params: PointerParams | None = None, mirrored: bool = True) -> None:
        self.p = params or PointerParams()
        self.mirrored = mirrored
        self.reset()

    def reset(self) -> None:
        self._pos: Optional[np.ndarray] = None
        self._vel = np.zeros(2)
        self._t: Optional[float] = None
        self._out: Optional[np.ndarray] = None
        self.left = False
        self.right = False
        self._freeze_until = -1.0
        self._fist_since: Optional[float] = None

    # ------------------------------------------------------------ posición
    def raw_position(self, hand: HandLandmarks) -> np.ndarray:
        pts = hand.points[:, :2].astype(np.float64)
        palm = pts[[WRIST, INDEX_MCP, MIDDLE_MCP, PINKY_MCP]].mean(axis=0)
        x = palm[0] if self.mirrored else 1.0 - palm[0]
        r = min(max(self.p.region, 0.2), 1.0)
        sx = (x - (0.5 - r / 2)) / r
        sy = (palm[1] - (self.p.center_y - r / 2)) / r
        return np.clip(np.array([sx, sy]), 0.0, 1.0)

    def _filter(self, raw: np.ndarray, t_s: float) -> np.ndarray:
        if self._pos is None or self._t is None or t_s <= self._t or t_s - self._t > 0.5:
            self._pos, self._vel, self._t = raw.copy(), np.zeros(2), t_s
            return raw
        dt = t_s - self._t
        a_d = _alpha(1.0, dt)
        self._vel = a_d * (raw - self._pos) / dt + (1 - a_d) * self._vel
        cutoff = self.p.min_cutoff + self.p.beta * float(np.linalg.norm(self._vel))
        a = _alpha(cutoff, dt)
        self._pos = a * raw + (1 - a) * self._pos
        self._t = t_s
        return self._pos

    # --------------------------------------------------------------- dedos
    @staticmethod
    def _tip_distance(pts: np.ndarray, a: int, b: int) -> float:
        palm = float(np.linalg.norm(pts[MIDDLE_MCP] - pts[WRIST])) or 1e-6
        return float(np.linalg.norm(pts[a] - pts[b])) / palm

    def update(self, hand: HandLandmarks, now_ms: float, is_fist: bool = False) -> PointerFrame:
        pts = hand.points[:, :2].astype(np.float64)
        events: list[str] = []
        d_index = self._tip_distance(pts, THUMB_TIP, INDEX_TIP)
        d_middle = self._tip_distance(pts, THUMB_TIP, MIDDLE_TIP)
        # Un dedo recogido (puño, índice extendido) no cuenta como clic.
        if self._tip_distance(pts, WRIST, INDEX_TIP) < self.p.min_reach and not self.left:
            d_index = max(d_index, self.p.release + 1.0)
        if self._tip_distance(pts, WRIST, MIDDLE_TIP) < self.p.min_reach and not self.right:
            d_middle = max(d_middle, self.p.release + 1.0)

        # Izquierdo: pulgar-índice (se mantiene para arrastrar).
        if not self.left and d_index <= self.p.press and d_index < d_middle and not self.right:
            self.left = True
            events.append("left_down")
            self._freeze_until = now_ms + self.p.freeze_ms
        elif self.left and d_index >= self.p.release:
            self.left = False
            events.append("left_up")
        # Derecho: pulgar-medio (un clic al cerrar).
        if not self.right and not self.left and d_middle <= self.p.press and d_middle < d_index:
            self.right = True
            events.append("right_click")
            self._freeze_until = now_ms + self.p.freeze_ms
        elif self.right and d_middle >= self.p.release:
            self.right = False

        # Salida: puño sostenido (sin ningún dedo tocando el pulgar).
        exit_ = False
        if is_fist and not self.left:
            self._fist_since = self._fist_since if self._fist_since is not None else now_ms
            exit_ = now_ms - self._fist_since >= self.p.exit_hold_ms
        else:
            self._fist_since = None

        pos = self._filter(self.raw_position(hand), now_ms / 1000.0)
        if self._out is None:
            self._out = pos.copy()
        elif now_ms >= self._freeze_until and np.max(np.abs(pos - self._out)) >= self.p.deadzone:
            self._out = pos.copy()
        return PointerFrame(float(self._out[0]), float(self._out[1]), self.left, self.right,
                            events, exit_)

    def release_all(self) -> list[str]:
        """Al perder la mano o salir: soltar lo que esté presionado."""
        events = ["left_up"] if self.left else []
        self.left = self.right = False
        self._fist_since = None
        return events

"""Historial de movimiento de la mano.

Guarda la trayectoria del centro de la palma en coordenadas de imagen
isotrópicas (unidades = alto del fotograma) para analizar velocidad y
desplazamientos.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from perception.landmark_processor import HandLandmarks

# Muñeca y bases de los dedos: puntos estables aunque los dedos se muevan.
PALM_POINTS = (0, 5, 9, 13, 17)


def palm_center(hand: HandLandmarks, aspect: float, mirrored: bool = True) -> tuple[float, float]:
    """Centro de la palma con x creciente hacia la DERECHA DEL USUARIO.

    Con la vista espejada la derecha de la imagen es la derecha del usuario;
    sin espejo hay que invertir x.
    """
    c = hand.points[list(PALM_POINTS), :2].mean(axis=0)
    x = float(c[0]) if mirrored else 1.0 - float(c[0])
    return x * aspect, float(c[1])


@dataclass(frozen=True)
class MotionSample:
    t_ms: float
    x: float
    y: float


class MotionHistory:
    def __init__(self, window_ms: float = 1500.0) -> None:
        self.window_ms = window_ms
        self.samples: deque[MotionSample] = deque()

    def add(self, t_ms: float, x: float, y: float) -> None:
        self.samples.append(MotionSample(t_ms, x, y))
        while self.samples and t_ms - self.samples[0].t_ms > self.window_ms:
            self.samples.popleft()

    def reset(self) -> None:
        self.samples.clear()

    def __len__(self) -> int:
        return len(self.samples)

    def recent(self, span_ms: float) -> list[MotionSample]:
        if not self.samples:
            return []
        t_end = self.samples[-1].t_ms
        return [s for s in self.samples if t_end - s.t_ms <= span_ms]

    def speed(self, span_ms: float = 150.0) -> float:
        """Velocidad media reciente en alturas de fotograma por segundo."""
        pts = self.recent(span_ms)
        if len(pts) < 2:
            return 0.0
        dt = (pts[-1].t_ms - pts[0].t_ms) / 1000.0
        if dt <= 0:
            return 0.0
        return float(np.hypot(pts[-1].x - pts[0].x, pts[-1].y - pts[0].y) / dt)

    def arrays(self, span_ms: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        pts = list(self.samples) if span_ms is None else self.recent(span_ms)
        t = np.array([p.t_ms for p in pts], dtype=np.float64)
        x = np.array([p.x for p in pts], dtype=np.float64)
        y = np.array([p.y for p in pts], dtype=np.float64)
        return t, x, y

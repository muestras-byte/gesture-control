"""Procesamiento puro de landmarks: estructuras, normalización, suavizado y
seguimiento de pérdida de mano. No depende de MediaPipe ni de OpenCV.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

NUM_LANDMARKS = 21

# Índices de MediaPipe Hand Landmarker.
WRIST = 0
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_TIP = 12
RING_TIP = 16
PINKY_MCP = 17
PINKY_TIP = 20

LANDMARK_NAMES = (
    "wrist",
    "thumb_cmc", "thumb_mcp", "thumb_ip", "thumb_tip",
    "index_mcp", "index_pip", "index_dip", "index_tip",
    "middle_mcp", "middle_pip", "middle_dip", "middle_tip",
    "ring_mcp", "ring_pip", "ring_dip", "ring_tip",
    "pinky_mcp", "pinky_pip", "pinky_dip", "pinky_tip",
)

# Conexiones del esqueleto de la mano (mismas que HandLandmarksConnections).
HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),          # pulgar
    (0, 5), (5, 6), (6, 7), (7, 8),          # índice
    (5, 9), (9, 10), (10, 11), (11, 12),     # medio
    (9, 13), (13, 14), (14, 15), (15, 16),   # anular
    (13, 17), (17, 18), (18, 19), (19, 20),  # meñique
    (0, 17),                                 # base de la palma
)


@dataclass(frozen=True)
class HandLandmarks:
    """Una mano detectada.

    points: array (21, 3) con x, y normalizados a [0, 1] respecto a la imagen
    (pueden salir levemente del rango cuando la mano está en el borde) y z
    relativa a la muñeca (más negativa = más cerca de la cámara).
    """

    points: np.ndarray
    handedness: str = "Unknown"  # "Left" | "Right" | "Unknown"
    handedness_score: float = 0.0
    world_points: Optional[np.ndarray] = None  # (21, 3) en metros, origen en la mano

    def __post_init__(self) -> None:
        validate_points(self.points)

    def to_pixels(self, width: int, height: int) -> np.ndarray:
        return to_pixels(self.points, width, height)

    def normalized(self) -> np.ndarray:
        return normalize_to_hand(self.points)

    @property
    def bounding_box(self) -> tuple[float, float, float, float]:
        """(x_min, y_min, x_max, y_max) en coordenadas normalizadas."""
        xy = self.points[:, :2]
        x0, y0 = xy.min(axis=0)
        x1, y1 = xy.max(axis=0)
        return float(x0), float(y0), float(x1), float(y1)


def validate_points(points: np.ndarray) -> None:
    if not isinstance(points, np.ndarray):
        raise TypeError("points debe ser un numpy.ndarray")
    if points.shape != (NUM_LANDMARKS, 3):
        raise ValueError(
            f"Se esperaban {NUM_LANDMARKS} landmarks con 3 coordenadas, "
            f"se recibió la forma {points.shape}"
        )
    if not np.all(np.isfinite(points)):
        raise ValueError("Los landmarks contienen valores no finitos")


def points_from_landmarks(landmarks: Sequence) -> np.ndarray:
    """Convierte una lista de objetos con atributos x, y, z en un array (21, 3)."""
    arr = np.array([[lm.x, lm.y, lm.z] for lm in landmarks], dtype=np.float32)
    validate_points(arr)
    return arr


def to_pixels(points: np.ndarray, width: int, height: int) -> np.ndarray:
    """Coordenadas normalizadas -> píxeles enteros (21, 2), recortadas a la imagen."""
    xy = points[:, :2] * np.array([width, height], dtype=np.float32)
    xy = np.round(xy).astype(np.int32)
    xy[:, 0] = np.clip(xy[:, 0], 0, max(width - 1, 0))
    xy[:, 1] = np.clip(xy[:, 1], 0, max(height - 1, 0))
    return xy


def palm_size(points: np.ndarray) -> float:
    """Distancia muñeca -> base del dedo medio (escala de referencia de la mano)."""
    return float(np.linalg.norm(points[MIDDLE_MCP, :2] - points[WRIST, :2]))


def normalize_to_hand(points: np.ndarray) -> np.ndarray:
    """Coordenadas invariantes a posición y tamaño.

    Origen en la muñeca y escala tal que |muñeca -> MCP medio| = 1. Es la base
    que usará el reconocimiento de gestos del Sprint 2.
    """
    validate_points(points)
    centered = points - points[WRIST]
    scale = palm_size(points)
    if scale < 1e-6:
        raise ValueError("Tamaño de palma degenerado; no se puede normalizar")
    return (centered / scale).astype(np.float32)


def mirror_points(points: np.ndarray) -> np.ndarray:
    """Refleja horizontalmente coordenadas normalizadas."""
    out = points.copy()
    out[:, 0] = 1.0 - out[:, 0]
    return out


class LandmarkSmoother:
    """Suavizado exponencial (EMA) para reducir el temblor de los landmarks.

    alpha = peso del valor anterior: 0 desactiva el suavizado. Se reinicia
    automáticamente si cambia la lateralidad o tras una pérdida de seguimiento.
    """

    def __init__(self, alpha: float = 0.5) -> None:
        if not 0.0 <= alpha < 1.0:
            raise ValueError("alpha debe estar en [0, 1)")
        self.alpha = alpha
        self._state: Optional[np.ndarray] = None
        self._handedness: Optional[str] = None

    def reset(self) -> None:
        self._state = None
        self._handedness = None

    def update(self, hand: HandLandmarks) -> HandLandmarks:
        if self._state is None or hand.handedness != self._handedness or self.alpha == 0.0:
            self._state = hand.points.astype(np.float32).copy()
        else:
            self._state = self.alpha * self._state + (1.0 - self.alpha) * hand.points
        self._handedness = hand.handedness
        return HandLandmarks(
            points=self._state.copy(),
            handedness=hand.handedness,
            handedness_score=hand.handedness_score,
            world_points=hand.world_points,
        )


class TrackingStatus(enum.Enum):
    NO_HAND = "no_hand"     # sin mano desde hace más de lost_timeout
    TRACKING = "tracking"   # mano detectada en este fotograma
    LOST = "lost"           # mano perdida hace poco (posible oclusión breve)


@dataclass
class TrackingMonitor:
    """Máquina de estados de seguimiento basada en tiempo.

    TRACKING -> LOST cuando un fotograma no trae mano.
    LOST -> NO_HAND si pasan lost_timeout_ms sin mano.
    LOST/NO_HAND -> TRACKING en cuanto vuelve a detectarse.
    """

    lost_timeout_ms: int = 500
    status: TrackingStatus = TrackingStatus.NO_HAND
    last_seen_ms: Optional[float] = None
    tracking_since_ms: Optional[float] = None
    # Veces que se recuperó la mano tras perderla (útil para el criterio de aceptación).
    recoveries: int = 0
    losses: int = 0
    _was_lost: bool = field(default=False, repr=False)

    def update(self, hand_present: bool, now_ms: float) -> TrackingStatus:
        if hand_present:
            if self.status is not TrackingStatus.TRACKING:
                if self._was_lost:
                    self.recoveries += 1
                self.tracking_since_ms = now_ms
            self.status = TrackingStatus.TRACKING
            self.last_seen_ms = now_ms
            self._was_lost = False
            return self.status

        if self.status is TrackingStatus.TRACKING:
            self.status = TrackingStatus.LOST
            self.losses += 1
            self._was_lost = True
            self.tracking_since_ms = None
        if self.status is TrackingStatus.LOST:
            assert self.last_seen_ms is not None
            if now_ms - self.last_seen_ms >= self.lost_timeout_ms:
                self.status = TrackingStatus.NO_HAND
        return self.status

    def tracking_duration_ms(self, now_ms: float) -> float:
        if self.status is TrackingStatus.TRACKING and self.tracking_since_ms is not None:
            return now_ms - self.tracking_since_ms
        return 0.0

    def reset(self) -> None:
        self.status = TrackingStatus.NO_HAND
        self.last_seen_ms = None
        self.tracking_since_ms = None
        self._was_lost = False


class OneEuroSmoother:
    """Filtro One Euro (Casiez et al., 2012) aplicado a los 21 landmarks.

    Adaptativo: con la mano quieta filtra fuerte (sin temblor) y con la mano en
    movimiento sube la frecuencia de corte (casi sin retraso). Más fluido que
    un promedio exponencial fijo.

    min_cutoff: Hz de corte en reposo (menor = más estable, más retraso).
    beta: cuánto aumenta el corte con la velocidad (mayor = menos retraso).
    """

    def __init__(self, min_cutoff: float = 1.5, beta: float = 8.0, d_cutoff: float = 1.0) -> None:
        if min_cutoff <= 0 or d_cutoff <= 0 or beta < 0:
            raise ValueError("Parámetros del filtro inválidos")
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self) -> None:
        self._x: Optional[np.ndarray] = None
        self._dx: Optional[np.ndarray] = None
        self._t: Optional[float] = None
        self._handedness: Optional[str] = None

    @staticmethod
    def _alpha(cutoff: np.ndarray | float, dt: float) -> np.ndarray | float:
        tau = 1.0 / (2.0 * np.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def update(self, hand: HandLandmarks, t: float) -> HandLandmarks:
        x = hand.points.astype(np.float64)
        if (self._x is None or self._t is None or hand.handedness != self._handedness
                or t <= self._t or t - self._t > 0.5):
            self._x, self._dx, self._t = x.copy(), np.zeros_like(x), t
            self._handedness = hand.handedness
            return hand
        dt = t - self._t
        dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx = a_d * dx + (1.0 - a_d) * self._dx
        # Velocidad por landmark (norma de x, y) para que todo el punto use el mismo corte.
        speed = np.linalg.norm(self._dx[:, :2], axis=1, keepdims=True)
        cutoff = self.min_cutoff + self.beta * speed
        a = self._alpha(cutoff, dt)
        self._x = a * x + (1.0 - a) * self._x
        self._t = t
        return HandLandmarks(
            points=self._x.astype(np.float32),
            handedness=hand.handedness,
            handedness_score=hand.handedness_score,
            world_points=hand.world_points,
        )

"""Reconocimiento de gestos estáticos mediante geometría de landmarks.

Cada gesto se evalúa como una puntuación de confianza en [0, 1] a partir de
rasgos geométricos invariantes a posición y escala: extensión de cada dedo,
distancias relativas al tamaño de la palma y dirección del pulgar.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from perception.landmark_processor import INDEX_TIP, MIDDLE_MCP, THUMB_TIP, WRIST, HandLandmarks

# Índices (MCP, PIP, DIP, TIP) de los cuatro dedos largos.
FINGERS = {
    "index": (5, 6, 7, 8),
    "middle": (9, 10, 11, 12),
    "ring": (13, 14, 15, 16),
    "pinky": (17, 18, 19, 20),
}
THUMB = (1, 2, 3, 4)  # CMC, MCP, IP, TIP

STATIC_GESTURES = (
    "open_palm",
    "fist",
    "pinch",
    "two_fingers",
    "thumb_up",
    "thumb_down",
    "index_pointing",
    "ok_sign",
)


def _ramp(value: float, zero_at: float, one_at: float) -> float:
    """Rampa lineal recortada a [0, 1]; admite rampas descendentes."""
    if one_at == zero_at:
        return float(value >= one_at)
    t = (value - zero_at) / (one_at - zero_at)
    return float(min(1.0, max(0.0, t)))


def _angle_deg(v1: np.ndarray, v2: np.ndarray) -> float:
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0
    cos = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
    return float(np.degrees(np.arccos(cos)))


@dataclass(frozen=True)
class HandFeatures:
    """Rasgos geométricos de una mano, todos en [0, 1] salvo que se indique."""

    extension: dict[str, float]   # index/middle/ring/pinky/thumb: 1 = extendido
    pinch_closeness: float        # 1 = pulgar e índice tocándose
    index_reach: float            # 1 = punta del índice lejos de la muñeca
    thumb_up: float               # 1 = pulgar apuntando hacia arriba en la imagen
    thumb_down: float
    palm_size: float              # unidades de las coordenadas usadas (no normalizado)

    def curl(self, finger: str) -> float:
        return 1.0 - self.extension[finger]


def _shape_points(hand: HandLandmarks, aspect: float) -> np.ndarray:
    """Puntos 3D para medir la forma: coordenadas del mundo si existen.

    Las coordenadas del mundo (metros) no sufren la distorsión de perspectiva
    de la imagen. Si no están, se usan las de imagen corregidas por aspecto.
    """
    if hand.world_points is not None:
        return hand.world_points.astype(np.float64)
    pts = hand.points.astype(np.float64).copy()
    pts[:, 0] *= aspect
    pts[:, 2] *= aspect  # z de MediaPipe usa aproximadamente la escala de x
    return pts


def image_points(hand: HandLandmarks, aspect: float) -> np.ndarray:
    """Coordenadas de imagen isotrópicas (x escalado por ancho/alto)."""
    pts = hand.points[:, :2].astype(np.float64).copy()
    pts[:, 0] *= aspect
    return pts


def finger_extension(pts: np.ndarray, mcp: int, pip: int, dip: int, tip: int) -> float:
    """1 = dedo recto y alejado de la muñeca, 0 = dedo flexionado."""
    bend = _angle_deg(pts[pip] - pts[mcp], pts[dip] - pts[pip]) + _angle_deg(
        pts[dip] - pts[pip], pts[tip] - pts[dip]
    )
    straight = _ramp(bend, 120.0, 40.0)
    wrist = pts[WRIST]
    reach_ratio = np.linalg.norm(pts[tip] - wrist) / max(np.linalg.norm(pts[pip] - wrist), 1e-9)
    reach = _ramp(reach_ratio, 0.95, 1.35)
    return 0.5 * straight + 0.5 * reach


def thumb_extension(pts: np.ndarray, palm: float) -> float:
    cmc, mcp, ip, tip = THUMB
    bend = _angle_deg(pts[mcp] - pts[cmc], pts[ip] - pts[mcp]) + _angle_deg(
        pts[ip] - pts[mcp], pts[tip] - pts[ip]
    )
    straight = _ramp(bend, 90.0, 30.0)
    # Con el pulgar recogido, su punta queda sobre las falanges medias del
    # índice o del medio; extendido, queda lejos de ambas.
    away = min(np.linalg.norm(pts[tip] - pts[6]), np.linalg.norm(pts[tip] - pts[10])) / palm
    far = _ramp(away, 0.3, 0.6)
    return 0.4 * straight + 0.6 * far


def compute_features(hand: HandLandmarks, aspect: float = 4 / 3) -> HandFeatures:
    pts = _shape_points(hand, aspect)
    palm = float(np.linalg.norm(pts[MIDDLE_MCP] - pts[WRIST]))
    palm = max(palm, 1e-9)

    extension = {name: finger_extension(pts, *idx) for name, idx in FINGERS.items()}
    extension["thumb"] = thumb_extension(pts, palm)

    pinch_dist = np.linalg.norm(pts[THUMB_TIP] - pts[INDEX_TIP]) / palm
    pinch_closeness = _ramp(pinch_dist, 0.45, 0.2)
    index_reach = _ramp(np.linalg.norm(pts[INDEX_TIP] - pts[WRIST]) / palm, 0.85, 1.15)

    # La dirección del pulgar se mide en la imagen: "arriba" es la pantalla.
    img = image_points(hand, aspect)
    vec = img[THUMB_TIP] - img[THUMB[1]]
    norm = np.linalg.norm(vec)
    uy = float(vec[1] / norm) if norm > 1e-9 else 0.0
    thumb_up = _ramp(-uy, 0.5, 0.85)
    thumb_down = _ramp(uy, 0.5, 0.85)

    return HandFeatures(
        extension=extension,
        pinch_closeness=pinch_closeness,
        index_reach=index_reach,
        thumb_up=thumb_up,
        thumb_down=thumb_down,
        palm_size=palm,
    )


def score_static_gestures(f: HandFeatures) -> dict[str, float]:
    """Confianza de cada gesto estático. Cada gesto es el mínimo de sus condiciones."""
    e = f.extension
    four_curled = min(f.curl(n) for n in ("index", "middle", "ring", "pinky"))
    not_pinching = 1.0 - f.pinch_closeness
    # Medio, anular y meñique: estirados en el OK, recogidos en el pellizco.
    three_extended = min(e["middle"], e["ring"], e["pinky"])
    # Punta del pulgar tocando la punta del índice (lejos de la muñeca): pellizco, no puño.
    # Con manos reales el índice queda totalmente doblado al pellizcar y sin esto el
    # puño empataba con el pellizco (registros del Sprint 4).
    tip_to_tip = min(f.pinch_closeness, f.index_reach)

    scores = {
        "open_palm": min(e["index"], e["middle"], e["ring"], e["pinky"], e["thumb"]),
        "fist": min(four_curled, 1.0 - max(f.thumb_up, f.thumb_down) * e["thumb"],
                    1.0 - tip_to_tip),
        "pinch": min(f.pinch_closeness, f.index_reach, 1.0 - three_extended),
        "ok_sign": min(f.pinch_closeness, three_extended),
        "two_fingers": min(e["index"], e["middle"], f.curl("ring"), f.curl("pinky"), not_pinching),
        "thumb_up": min(e["thumb"], four_curled, f.thumb_up),
        "thumb_down": min(e["thumb"], four_curled, f.thumb_down),
        "index_pointing": min(
            e["index"], f.curl("middle"), f.curl("ring"), f.curl("pinky"), not_pinching
        ),
    }
    return {k: round(float(v), 4) for k, v in scores.items()}


@dataclass(frozen=True)
class StaticResult:
    gesture_id: str | None   # None si no hay gesto claro
    confidence: float
    scores: dict[str, float]
    ambiguous: bool = False


class StaticGestureRecognizer:
    """Elige el gesto estático más probable.

    Rechaza el resultado si el mejor no supera `min_score` o si el segundo está
    a menos de `ambiguity_margin` (gestos incompatibles detectados a la vez).
    """

    def __init__(self, min_score: float = 0.5, ambiguity_margin: float = 0.15,
                 enabled: tuple[str, ...] = STATIC_GESTURES) -> None:
        self.min_score = min_score
        self.ambiguity_margin = ambiguity_margin
        self.enabled = set(enabled)

    def recognize(self, hand: HandLandmarks, aspect: float = 4 / 3) -> StaticResult:
        return self.from_features(compute_features(hand, aspect))

    def from_features(self, features: HandFeatures) -> StaticResult:
        scores = score_static_gestures(features)
        ranked = sorted(
            ((s, g) for g, s in scores.items() if g in self.enabled), reverse=True
        )
        if not ranked or ranked[0][0] < self.min_score:
            return StaticResult(None, ranked[0][0] if ranked else 0.0, scores)
        best_score, best = ranked[0]
        if len(ranked) > 1 and best_score - ranked[1][0] < self.ambiguity_margin:
            return StaticResult(None, best_score, scores, ambiguous=True)
        return StaticResult(best, best_score, scores)

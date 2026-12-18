"""Dibujo de landmarks y conexiones sobre el fotograma (herramienta de desarrollo)."""

from __future__ import annotations

import cv2
import numpy as np

from perception.landmark_processor import HAND_CONNECTIONS, HandLandmarks

# Colores BGR sobrios.
_LINE = (200, 200, 200)
_POINT = (60, 170, 255)
_TIP = (80, 220, 120)
_TIPS = {4, 8, 12, 16, 20}


def draw_hand(image: np.ndarray, hand: HandLandmarks) -> np.ndarray:
    """Dibuja la mano sobre `image` (in situ) y la devuelve."""
    h, w = image.shape[:2]
    px = hand.to_pixels(w, h)
    for a, b in HAND_CONNECTIONS:
        cv2.line(image, tuple(map(int, px[a])), tuple(map(int, px[b])), _LINE, 2, cv2.LINE_AA)
    for i, (x, y) in enumerate(px):
        color = _TIP if i in _TIPS else _POINT
        cv2.circle(image, (int(x), int(y)), 5 if i in _TIPS else 4, color, -1, cv2.LINE_AA)

    x0, y0, _, _ = hand.bounding_box
    label = f"{hand.handedness} {hand.handedness_score:.2f}"
    org = (int(np.clip(x0 * w, 0, w - 1)), int(np.clip(y0 * h - 10, 15, h - 1)))
    cv2.putText(image, label, org, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)
    return image

"""Clasificador por fotograma: combina gestos estáticos y dinámicos.

Un gesto estático solo se evalúa con la mano quieta; mientras la mano se mueve
solo se buscan gestos dinámicos. Así se diferencian posiciones de movimientos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from perception.landmark_processor import HandLandmarks
from recognition.dynamic_gestures import DynamicDetection, DynamicGestureRecognizer, DynamicParams
from recognition.motion_detector import MotionHistory, palm_center
from recognition.static_gestures import (
    STATIC_GESTURES,
    StaticGestureRecognizer,
    HandFeatures,
    StaticResult,
    compute_features,
    image_points,
)
from recognition.dynamic_gestures import hand_roll_deg


@dataclass(frozen=True)
class FrameClassification:
    static: StaticResult          # gesto estático (gesture_id None si no hay)
    dynamic: Optional[DynamicDetection]
    speed: float                  # alturas de fotograma por segundo
    moving: bool
    openness: float               # extensión media de los cuatro dedos
    features: HandFeatures
    roll_deg: float               # giro de la mano (para la perilla)


class GestureClassifier:
    def __init__(
        self,
        static: StaticGestureRecognizer | None = None,
        dynamic: DynamicGestureRecognizer | None = None,
        still_speed: float = 0.6,
        mirrored: bool = True,
        motion_window_ms: float = 1500.0,
    ) -> None:
        self.static = static or StaticGestureRecognizer()
        self.dynamic = dynamic or DynamicGestureRecognizer(DynamicParams())
        self.still_speed = still_speed
        self.mirrored = mirrored
        self.motion = MotionHistory(motion_window_ms)

    def reset_motion(self) -> None:
        self.motion.reset()

    def classify(self, hand: HandLandmarks, now_ms: float, aspect: float) -> FrameClassification:
        x, y = palm_center(hand, aspect, self.mirrored)
        self.motion.add(now_ms, x, y)
        speed = self.motion.speed()
        moving = speed > self.still_speed

        features = compute_features(hand, aspect)
        openness = sum(features.extension[f] for f in ("index", "middle", "ring", "pinky")) / 4

        if moving:
            static = StaticResult(None, 0.0, {})
        else:
            static = self.static.from_features(features)
        dynamic = self.dynamic.recognize(self.motion, openness) if len(self.motion) >= 4 else None
        roll = hand_roll_deg(image_points(hand, aspect), self.mirrored)
        return FrameClassification(static, dynamic, speed, moving, openness, features, roll)


__all__ = ["GestureClassifier", "FrameClassification", "STATIC_GESTURES"]

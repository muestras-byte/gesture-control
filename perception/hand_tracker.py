"""Integración con MediaPipe Hand Landmarker (Tasks API).

El modelo se carga desde disco (assets/mediapipe/hand_landmarker.task); nunca
se descarga en tiempo de ejecución. Ver scripts/download_model.py.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np

from perception.landmark_processor import HandLandmarks, points_from_landmarks

log = logging.getLogger(__name__)

_SWAP = {"Left": "Right", "Right": "Left"}


class ModelNotFoundError(FileNotFoundError):
    pass


class HandTracker:
    """Detecta manos en fotogramas BGR y devuelve HandLandmarks.

    Usa el modo VIDEO de MediaPipe: entre fotogramas sigue la mano en lugar de
    volver a detectarla desde cero, lo que es más rápido y estable.

    input_is_mirrored: MediaPipe asume imágenes espejadas (tipo selfie) para
    asignar la lateralidad. Si la imagen NO está espejada, se invierte la
    etiqueta para que "Right" sea siempre la mano derecha real del usuario.
    """

    def __init__(
        self,
        model_path: Path,
        num_hands: int = 1,
        min_detection_confidence: float = 0.5,
        min_presence_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
        input_is_mirrored: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        self.num_hands = num_hands
        self.min_detection_confidence = min_detection_confidence
        self.min_presence_confidence = min_presence_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.input_is_mirrored = input_is_mirrored
        self._landmarker = None
        self._last_ts_ms = -1

    # ------------------------------------------------------------- ciclo vida
    def open(self) -> None:
        if self._landmarker is not None:
            return
        if not self.model_path.is_file():
            raise ModelNotFoundError(
                f"No se encontró el modelo de MediaPipe en '{self.model_path}'. "
                "Descárgalo una sola vez con: python scripts/download_model.py"
            )
        from mediapipe.tasks.python import BaseOptions, vision

        # Se pasa el contenido del modelo en memoria: evita problemas con rutas
        # que contienen caracteres no ASCII en Windows.
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=self.model_path.read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=self.num_hands,
            min_hand_detection_confidence=self.min_detection_confidence,
            min_hand_presence_confidence=self.min_presence_confidence,
            min_tracking_confidence=self.min_tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_ts_ms = -1
        log.info("Modelo de manos cargado desde %s", self.model_path)

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def __enter__(self) -> "HandTracker":
        self.open()
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def is_open(self) -> bool:
        return self._landmarker is not None

    # ------------------------------------------------------------- detección
    def process(self, frame_bgr: np.ndarray, timestamp_ms: int) -> list[HandLandmarks]:
        if self._landmarker is None:
            raise RuntimeError("HandTracker no está abierto; llama a open() primero")
        import cv2
        import mediapipe as mp

        # El modo VIDEO exige marcas de tiempo estrictamente crecientes.
        ts = max(int(timestamp_ms), self._last_ts_ms + 1)
        self._last_ts_ms = ts

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._landmarker.detect_for_video(image, ts)
        return self._convert(result)

    def _convert(self, result) -> list[HandLandmarks]:
        hands: list[HandLandmarks] = []
        world = getattr(result, "hand_world_landmarks", None) or []
        for i, landmarks in enumerate(result.hand_landmarks or []):
            label, score = "Unknown", 0.0
            if result.handedness and i < len(result.handedness) and result.handedness[i]:
                category = result.handedness[i][0]
                label = category.category_name or "Unknown"
                score = float(category.score or 0.0)
                if not self.input_is_mirrored:
                    label = _SWAP.get(label, label)
            try:
                points = points_from_landmarks(landmarks)
                world_points = points_from_landmarks(world[i]) if i < len(world) else None
            except ValueError:
                log.warning("Detección descartada: landmarks incompletos o inválidos")
                continue
            hands.append(
                HandLandmarks(
                    points=points,
                    handedness=label,
                    handedness_score=score,
                    world_points=world_points,
                )
            )
        return hands

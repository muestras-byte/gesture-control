"""Pruebas con el modelo real de MediaPipe (se omiten si no está descargado)."""

import os
from pathlib import Path

import numpy as np
import pytest

from app.settings import DEFAULT_MODEL_PATH
from perception.hand_tracker import HandTracker, ModelNotFoundError

needs_model = pytest.mark.skipif(
    not DEFAULT_MODEL_PATH.is_file(),
    reason="Modelo no descargado: python scripts/download_model.py",
)


def test_missing_model_raises_helpful_error(tmp_path):
    tracker = HandTracker(tmp_path / "no_existe.task")
    with pytest.raises(ModelNotFoundError, match="download_model.py"):
        tracker.open()
    assert not tracker.is_open


def test_process_before_open_raises():
    with pytest.raises(RuntimeError):
        HandTracker(DEFAULT_MODEL_PATH).process(np.zeros((10, 10, 3), np.uint8), 0)


@needs_model
@pytest.mark.model
def test_blank_frames_produce_no_hands_and_timestamps_are_monotonic():
    with HandTracker(DEFAULT_MODEL_PATH) as tracker:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        # Marcas de tiempo repetidas o decrecientes no deben romper el modo VIDEO.
        for ts in (100, 100, 50, 200):
            assert tracker.process(frame, ts) == []
    assert not tracker.is_open


@needs_model
@pytest.mark.model
def test_detects_21_landmarks_on_real_hand_image():
    """Opcional: define GC_HAND_IMAGE con la ruta de una foto con una mano."""
    path = os.environ.get("GC_HAND_IMAGE")
    if not path or not Path(path).is_file():
        pytest.skip("GC_HAND_IMAGE no definido")
    import cv2

    image = cv2.imread(path)
    with HandTracker(DEFAULT_MODEL_PATH, num_hands=2) as tracker:
        hands = []
        for ts in range(0, 10 * 33, 33):  # varios fotogramas para estabilizar
            hands = tracker.process(image, ts)
    assert hands, "No se detectó ninguna mano"
    for hand in hands:
        assert hand.points.shape == (21, 3)
        assert hand.handedness in ("Left", "Right")
        assert 0.0 <= hand.handedness_score <= 1.0
        assert hand.world_points is not None and hand.world_points.shape == (21, 3)

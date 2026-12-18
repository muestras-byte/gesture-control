import numpy as np
import pytest

from perception.landmark_processor import (
    HAND_CONNECTIONS,
    NUM_LANDMARKS,
    HandLandmarks,
    LandmarkSmoother,
    mirror_points,
    normalize_to_hand,
    points_from_landmarks,
    to_pixels,
)
from tests.fakes import make_hand


class P:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


def test_points_from_landmarks_builds_21x3_array():
    pts = points_from_landmarks([P(i / 21, 0.5, 0.0) for i in range(21)])
    assert pts.shape == (NUM_LANDMARKS, 3)
    assert pts.dtype == np.float32


@pytest.mark.parametrize("n", [0, 20, 22])
def test_wrong_number_of_landmarks_is_rejected(n):
    with pytest.raises(ValueError):
        points_from_landmarks([P(0.1, 0.1, 0.0)] * n)


def test_non_finite_landmarks_rejected():
    pts = make_hand().points.copy()
    pts[3, 0] = np.nan
    with pytest.raises(ValueError):
        HandLandmarks(points=pts)


def test_to_pixels_scales_and_clips():
    pts = np.zeros((21, 3), dtype=np.float32)
    pts[0] = (0.5, 0.5, 0)
    pts[1] = (1.2, -0.1, 0)  # fuera de la imagen
    px = to_pixels(pts, 640, 480)
    assert tuple(px[0]) == (320, 240)
    assert tuple(px[1]) == (639, 0)


def test_normalization_is_invariant_to_translation_and_scale():
    a = make_hand(offset=0.0, scale=0.2).points
    b = make_hand(offset=0.15, scale=0.1).points
    na, nb = normalize_to_hand(a), normalize_to_hand(b)
    assert np.allclose(na[:, :2], nb[:, :2], atol=1e-5)
    assert np.allclose(na[0], 0.0)
    assert np.isclose(np.linalg.norm(na[9, :2]), 1.0)


def test_normalization_rejects_degenerate_hand():
    with pytest.raises(ValueError):
        normalize_to_hand(np.zeros((21, 3), dtype=np.float32))


def test_mirror_points():
    pts = make_hand().points
    m = mirror_points(pts)
    assert np.allclose(m[:, 0], 1.0 - pts[:, 0])
    assert np.allclose(mirror_points(m), pts)


def test_bounding_box():
    hand = make_hand()
    x0, y0, x1, y1 = hand.bounding_box
    assert x0 < x1 and y0 < y1
    assert y1 == pytest.approx(0.8)


def test_smoother_dampens_jitter_and_resets_on_handedness_change():
    s = LandmarkSmoother(alpha=0.5)
    first = s.update(make_hand(offset=0.0))
    assert np.allclose(first.points, make_hand().points)
    moved = s.update(make_hand(offset=0.1))
    # A mitad de camino entre la posición anterior y la nueva.
    assert np.allclose(moved.points[:, 0], make_hand(offset=0.05).points[:, 0], atol=1e-5)
    other = s.update(make_hand(offset=0.1, handedness="Left"))
    assert np.allclose(other.points, make_hand(offset=0.1).points)


def test_smoother_alpha_zero_is_passthrough():
    s = LandmarkSmoother(alpha=0.0)
    s.update(make_hand())
    out = s.update(make_hand(offset=0.2))
    assert np.allclose(out.points, make_hand(offset=0.2).points)


def test_smoother_invalid_alpha():
    with pytest.raises(ValueError):
        LandmarkSmoother(alpha=1.0)


def test_connections_match_mediapipe():
    vision = pytest.importorskip("mediapipe.tasks.python.vision")
    mp_set = {(c.start, c.end) for c in vision.HandLandmarksConnections.HAND_CONNECTIONS}
    assert set(HAND_CONNECTIONS) == mp_set
    assert all(0 <= i < NUM_LANDMARKS for c in HAND_CONNECTIONS for i in c)

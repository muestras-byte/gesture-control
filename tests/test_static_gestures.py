import numpy as np
import pytest

from perception.landmark_processor import HandLandmarks
from recognition.static_gestures import (
    STATIC_GESTURES,
    StaticGestureRecognizer,
    compute_features,
    finger_extension,
    score_static_gestures,
)
from tests.hand_factory import CURLED, build_hand, pose

rec = StaticGestureRecognizer()


@pytest.mark.parametrize("gesture", STATIC_GESTURES)
def test_each_static_gesture_is_recognized(gesture):
    result = rec.recognize(pose(gesture))
    assert result.gesture_id == gesture
    assert result.confidence >= 0.6


@pytest.mark.parametrize("gesture", STATIC_GESTURES)
def test_recognition_without_world_landmarks(gesture):
    h = pose(gesture)
    assert rec.recognize(HandLandmarks(points=h.points)).gesture_id == gesture


@pytest.mark.parametrize("gesture", [g for g in STATIC_GESTURES if g not in ("thumb_up", "thumb_down")])
@pytest.mark.parametrize("rotation", [-25, 25])
def test_rotation_tolerance(gesture, rotation):
    assert rec.recognize(pose(gesture, rotation_deg=rotation)).gesture_id == gesture


@pytest.mark.parametrize("gesture", STATIC_GESTURES)
@pytest.mark.parametrize("scale,center", [(1.5, (0.3, 0.6)), (3.5, (0.6, 0.5))])
def test_position_and_size_invariance(gesture, scale, center):
    assert rec.recognize(pose(gesture, scale=scale, center=center)).gesture_id == gesture


@pytest.mark.parametrize("gesture", STATIC_GESTURES)
def test_robust_to_landmark_noise(gesture):
    rng = np.random.default_rng(0)
    hits = sum(
        rec.recognize(pose(gesture, noise=0.002, rng=rng)).gesture_id == gesture
        for _ in range(30)
    )
    assert hits >= 27  # >= 90 %


def test_thumb_direction_distinguishes_up_and_down():
    up = score_static_gestures(compute_features(pose("thumb_up")))
    down = score_static_gestures(compute_features(pose("thumb_down")))
    assert up["thumb_up"] > 0.6 > up["thumb_down"]
    assert down["thumb_down"] > 0.6 > down["thumb_up"]


def test_sideways_thumb_is_not_thumb_up_or_down():
    side = pose("thumb_up", rotation_deg=90)
    assert rec.recognize(side).gesture_id not in ("thumb_up", "thumb_down")


def test_finger_extension_extremes():
    ext = build_hand().world_points
    curl = build_hand({"index": CURLED}).world_points
    assert finger_extension(ext, 5, 6, 7, 8) > 0.9
    assert finger_extension(curl, 5, 6, 7, 8) < 0.1


def test_ambiguous_pose_is_rejected():
    # Anular y meñique a medio doblar: ni palma abierta ni dos dedos claramente.
    half = (40.0, 50.0, 30.0)
    h = build_hand({"ring": half, "pinky": half}, thumb="tucked")
    result = StaticGestureRecognizer(min_score=0.2, ambiguity_margin=0.3).recognize(h)
    assert result.gesture_id is None


def test_disabled_gestures_are_not_returned():
    r = StaticGestureRecognizer(enabled=("open_palm",))
    assert r.recognize(pose("fist")).gesture_id is None


def test_scores_are_bounded():
    for g in STATIC_GESTURES:
        for v in score_static_gestures(compute_features(pose(g))).values():
            assert 0.0 <= v <= 1.0


def test_real_pinch_with_index_fully_curled_is_not_fist():
    """Valores medidos con la mano de Juan: al pellizcar el índice queda doblado."""
    from recognition.static_gestures import HandFeatures, score_static_gestures

    ext = {"index": 0.0, "middle": 0.0, "ring": 0.0, "pinky": 0.0, "thumb": 0.17}
    pinch = HandFeatures(ext, pinch_closeness=1.0, index_reach=0.9, thumb_up=0.0,
                         thumb_down=0.0, palm_size=1.0)
    s = score_static_gestures(pinch)
    assert s["pinch"] >= 0.9 and s["fist"] <= 0.1
    fist = HandFeatures(dict(ext, thumb=0.2), pinch_closeness=0.1, index_reach=0.1,
                        thumb_up=0.0, thumb_down=0.0, palm_size=1.0)
    s = score_static_gestures(fist)
    assert s["fist"] >= 0.8 and s["pinch"] <= 0.1

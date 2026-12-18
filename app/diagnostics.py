"""Registro de diagnóstico por fotograma (solo números, nunca imágenes).

Se activa con `python main.py --log-scores`. Sirve para ajustar umbrales con
la mano real del usuario.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from engine.gesture_engine import GestureEngine
from perception.landmark_processor import HandLandmarks
from recognition.static_gestures import compute_features


class ScoreLogger:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a", encoding="utf-8")
        self._lock = threading.Lock()

    def log(self, hands: list[HandLandmarks], aspect: float, engine: GestureEngine) -> None:
        snap = engine.snapshot()
        row: dict = {"t": round(time.time(), 3), "hand": bool(hands), "state": snap.state.value,
                     "candidate": snap.candidate}
        cls = engine.last_classification
        if hands and cls is not None:
            f = compute_features(hands[0], aspect)
            row.update(
                handedness=hands[0].handedness,
                moving=cls.moving,
                speed=round(cls.speed, 3),
                static=cls.static.gesture_id,
                ambiguous=cls.static.ambiguous,
                scores={k: round(v, 3) for k, v in cls.static.scores.items()},
                ext={k: round(v, 3) for k, v in f.extension.items()},
                pinch=round(f.pinch_closeness, 3),
                index_reach=round(f.index_reach, 3),
                thumb_up=round(f.thumb_up, 3),
                thumb_down=round(f.thumb_down, 3),
            )
        line = json.dumps(row, ensure_ascii=False)
        with self._lock:
            self._fh.write(line + "\n")

    def close(self) -> None:
        with self._lock:
            self._fh.close()

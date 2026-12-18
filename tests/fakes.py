"""Dobles de prueba: cámara y tracker falsos (sin hardware ni modelo)."""

from __future__ import annotations

import threading
import time

import numpy as np

from perception.landmark_processor import HandLandmarks


class FakeCapture:
    """Imita cv2.VideoCapture."""

    def __init__(self, opened=True, frames=None, fail_after=None, raise_on_read=False,
                 shape=(48, 64, 3)):
        self.opened = opened
        self.frames = frames  # None = infinitos
        self.fail_after = fail_after
        self.raise_on_read = raise_on_read
        self.shape = shape
        self.reads = 0
        self.released = False
        self.props = {}
        self._lock = threading.Lock()

    def isOpened(self):
        return self.opened and not self.released

    def read(self):
        time.sleep(0.002)
        with self._lock:
            self.reads += 1
            n = self.reads
        if self.raise_on_read:
            raise OSError("dispositivo desconectado")
        if self.fail_after is not None and n > self.fail_after:
            return False, None
        if self.frames is not None and n > self.frames:
            return False, None
        img = np.full(self.shape, n % 255, dtype=np.uint8)
        return True, img

    def release(self):
        self.released = True

    def set(self, prop, value):
        self.props[prop] = value
        return True


class FakeFactory:
    def __init__(self, devices):
        self.devices = devices  # dict índice -> FakeCapture (o excepción)
        self.created = []

    def __call__(self, index):
        dev = self.devices.get(index)
        if isinstance(dev, Exception):
            raise dev
        if dev is None:
            dev = FakeCapture(opened=False)
        self.created.append((index, dev))
        return dev


def make_hand(offset=0.0, handedness="Right", scale=0.2):
    """Mano sintética plausible: muñeca abajo y dedos hacia arriba."""
    pts = np.zeros((21, 3), dtype=np.float32)
    pts[0] = (0.5, 0.8, 0.0)
    for finger in range(5):
        base_x = 0.5 + (finger - 2) * 0.25 * scale
        for joint in range(4):
            idx = 1 + finger * 4 + joint
            pts[idx] = (base_x, 0.8 - scale * (0.5 + 0.25 * joint), -0.01 * joint)
    pts[9] = (0.5, 0.8 - scale, 0.0)  # MCP medio a distancia `scale` de la muñeca
    pts[:, 0] += offset
    return HandLandmarks(points=pts, handedness=handedness, handedness_score=0.95)


class ScriptedTracker:
    """Devuelve una secuencia predefinida: True = mano, False = sin mano."""

    def __init__(self, script=None, default=True):
        self.script = list(script or [])
        self.default = default
        self.opened = False
        self.closed = False
        self.calls = 0

    def open(self):
        self.opened = True

    def close(self):
        self.closed = True

    def process(self, frame, ts):
        self.calls += 1
        present = self.script.pop(0) if self.script else self.default
        return [make_hand()] if present else []


class FakeClock:
    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds

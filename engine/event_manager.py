"""Publicación de eventos de gesto a suscriptores desacoplados.

En el Sprint 3 el ActionRouter se suscribirá aquí; el reconocimiento no sabe
quién consume los eventos.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class GestureEvent:
    gesture_id: str
    confidence: float
    hand: str               # "right" | "left" | "unknown"
    duration_ms: float
    kind: str               # "static" | "dynamic" | "continuous"
    timestamp: float        # time.time() del evento
    event: str = "gesture_detected"
    value: float = 0.0      # gestos continuos: pasos de la perilla (+ derecha, - izquierda)
    data: dict = field(default_factory=dict)   # modo puntero: x, y, botones, eventos

    def to_dict(self) -> dict:
        d = asdict(self)
        d["confidence"] = round(self.confidence, 3)
        d["duration_ms"] = int(round(self.duration_ms))
        d["timestamp"] = round(self.timestamp, 3)
        return d


Subscriber = Callable[[GestureEvent], None]


class EventManager:
    def __init__(self, history: int = 50) -> None:
        self._subs: list[Subscriber] = []
        self._lock = threading.Lock()
        self.history: deque[GestureEvent] = deque(maxlen=history)

    def subscribe(self, callback: Subscriber) -> None:
        with self._lock:
            self._subs.append(callback)

    def unsubscribe(self, callback: Subscriber) -> None:
        with self._lock:
            if callback in self._subs:
                self._subs.remove(callback)

    def publish(self, event: GestureEvent) -> None:
        with self._lock:
            self.history.append(event)
            subs = list(self._subs)
        for cb in subs:
            try:
                cb(event)
            except Exception:  # un suscriptor defectuoso no debe detener el motor
                log.exception("Error en suscriptor de eventos")


class EventLogWriter:
    """Escribe cada evento como una línea JSON (solo datos, nunca imágenes)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def __call__(self, event: GestureEvent) -> None:
        if event.kind == "pointer" and not event.data.get("events"):
            return  # los movimientos del puntero no se registran, solo los clics
        line = json.dumps(event.to_dict(), ensure_ascii=False)
        with self._lock, open(self.path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

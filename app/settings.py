"""Configuración del Sprint 1.

Valores por defecto en código; en sprints posteriores se cargarán desde
config/default_settings.json y desde el perfil del usuario.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "GestureControl"

# Raíz del proyecto (o carpeta temporal de PyInstaller cuando esté empaquetado).
PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))

MODEL_FILENAME = "hand_landmarker.task"
DEFAULT_MODEL_PATH = PROJECT_ROOT / "assets" / "mediapipe" / MODEL_FILENAME
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)


def user_data_dir() -> Path:
    """Carpeta de datos del usuario: %LOCALAPPDATA%\\GestureControl.

    Fuera de Windows (solo durante pruebas) usa ~/.local/share/GestureControl.
    """
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def logs_dir() -> Path:
    return user_data_dir() / "logs"


@dataclass
class CameraSettings:
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    # Cuántos índices probar al buscar cámaras.
    max_probe_index: int = 5
    # Lecturas fallidas seguidas antes de considerar la cámara perdida.
    max_consecutive_failures: int = 30


@dataclass
class TrackingSettings:
    model_path: Path = DEFAULT_MODEL_PATH
    num_hands: int = 1
    min_detection_confidence: float = 0.5
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5
    # Suavizado exponencial de landmarks (0 = sin suavizado, 1 = congelado).
    smoothing: float = 0.5
    # Tiempo sin mano antes de pasar de LOST a NO_HAND.
    lost_timeout_ms: int = 500
    # Espejar la imagen (vista tipo selfie). La lateralidad se corrige en consecuencia.
    mirror: bool = True


@dataclass
class Settings:
    camera: CameraSettings = field(default_factory=CameraSettings)
    tracking: TrackingSettings = field(default_factory=TrackingSettings)
    # Cada cuántos segundos escribir una línea de rendimiento en el log.
    perf_log_interval_s: float = 5.0
    # Si se define, se registran las puntuaciones de gestos de cada fotograma.
    diagnostics_path: Path | None = None


# ---------------------------------------------------------------- gestos (Sprint 2)
GESTURE_DEFINITIONS_PATH = PROJECT_ROOT / "config" / "gesture_definitions.json"


def user_gesture_definitions_path() -> Path:
    """Copia editable del usuario; si existe, sobrescribe los valores por defecto."""
    return user_data_dir() / "gesture_definitions.json"


@dataclass
class GestureDefinition:
    gesture_id: str
    name: str
    type: str  # "static" | "dynamic" | "sequence"
    enabled: bool = True
    min_confidence: float = 0.6
    stability_ms: float = 300.0
    cooldown_ms: float = 800.0


@dataclass
class GestureConfig:
    gestures: dict[str, GestureDefinition]
    engine: dict = field(default_factory=dict)
    dynamic: dict = field(default_factory=dict)

    def get(self, gesture_id: str) -> GestureDefinition | None:
        return self.gestures.get(gesture_id)

    def is_enabled(self, gesture_id: str) -> bool:
        g = self.gestures.get(gesture_id)
        return bool(g and g.enabled)

    def enabled_ids(self, type_: str | None = None) -> tuple[str, ...]:
        return tuple(
            gid for gid, g in self.gestures.items()
            if g.enabled and (type_ is None or g.type == type_)
        )


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def parse_gesture_config(data: dict) -> GestureConfig:
    gestures: dict[str, GestureDefinition] = {}
    for gid, raw in data.get("gestures", {}).items():
        conf = float(raw.get("min_confidence", 0.6))
        if not 0.0 <= conf <= 1.0:
            raise ValueError(f"min_confidence de '{gid}' debe estar entre 0 y 1")
        stability = float(raw.get("stability_ms", 300))
        cooldown = float(raw.get("cooldown_ms", 800))
        if stability < 0 or cooldown < 0:
            raise ValueError(f"Tiempos negativos en '{gid}'")
        gestures[gid] = GestureDefinition(
            gesture_id=gid,
            name=str(raw.get("name", gid)),
            type=str(raw.get("type", "static")),
            enabled=bool(raw.get("enabled", True)),
            min_confidence=conf,
            stability_ms=stability,
            cooldown_ms=cooldown,
        )
    return GestureConfig(gestures, dict(data.get("engine", {})), dict(data.get("dynamic", {})))


def load_gesture_config(path: Path | None = None, user_path: Path | None = None) -> GestureConfig:
    """Carga config/gesture_definitions.json y aplica la copia del usuario si existe."""
    import json

    with open(path or GESTURE_DEFINITIONS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    user_file = user_path if user_path is not None else user_gesture_definitions_path()
    if user_file.is_file():
        try:
            with open(user_file, encoding="utf-8") as fh:
                merged = _merge(data, json.load(fh))
            return parse_gesture_config(merged)
        except (OSError, ValueError) as exc:
            import logging

            logging.getLogger(__name__).warning(
                "Se ignora %s por ser inválido (%s); se usan los valores por defecto",
                user_file, exc,
            )
    return parse_gesture_config(data)

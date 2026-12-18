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

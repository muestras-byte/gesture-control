"""Configuración de la aplicación.

Valores por defecto en código; lo que el usuario cambia desde la interfaz se
guarda en %LOCALAPPDATA%\\GestureControl\\settings.json (load_settings/save_settings).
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
    # MJPG permite 30 FPS reales en la mayoría de webcams USB ("" = formato de la cámara).
    fourcc: str = "MJPG"


@dataclass
class TrackingSettings:
    model_path: Path = DEFAULT_MODEL_PATH
    num_hands: int = 1
    min_detection_confidence: float = 0.5
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5
    # Filtro One Euro: corte en reposo (Hz) y respuesta a la velocidad.
    filter_min_cutoff: float = 1.5
    filter_beta: float = 8.0
    # Tiempo sin mano antes de pasar de LOST a NO_HAND.
    lost_timeout_ms: int = 500
    # Espejar la imagen (vista tipo selfie). La lateralidad se corrige en consecuencia.
    mirror: bool = True


@dataclass
class AppBehavior:
    # Exigir armar el control (palma abierta) antes de ejecutar acciones.
    require_arming: bool = True
    arm_timeout_s: float = 15.0
    # Cerrar la ventana la oculta en la bandeja en lugar de salir.
    minimize_to_tray: bool = True
    # Abrir directamente en la bandeja (la cámara nunca arranca sola).
    start_minimized: bool = False
    start_with_windows: bool = False
    tray_notice_shown: bool = False


@dataclass
class PointerSettings:
    # Fracción de la imagen de la cámara que cubre toda la pantalla (menor = menos
    # movimiento de mano para cruzar la pantalla, pero más sensible al temblor).
    region: float = 0.6
    # Filtro del cursor: estabilidad en reposo (Hz) y respuesta a la velocidad.
    min_cutoff: float = 1.0
    beta: float = 6.0


@dataclass
class Settings:
    camera: CameraSettings = field(default_factory=CameraSettings)
    tracking: TrackingSettings = field(default_factory=TrackingSettings)
    app: AppBehavior = field(default_factory=AppBehavior)
    pointer: PointerSettings = field(default_factory=PointerSettings)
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



# ------------------------------------------------------- persistencia (Sprint 4)
def user_settings_path() -> Path:
    return user_data_dir() / "settings.json"


# Campos que el usuario puede cambiar desde la interfaz.
_PERSISTED = {
    "camera": ("index", "width", "height", "fourcc"),
    "tracking": ("mirror", "filter_min_cutoff", "filter_beta", "min_detection_confidence",
                 "min_tracking_confidence"),
    "app": ("require_arming", "arm_timeout_s", "minimize_to_tray", "start_minimized",
            "start_with_windows", "tray_notice_shown"),
    "pointer": ("region", "min_cutoff", "beta"),
}


def _read_json(path: Path) -> dict:
    import json

    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_settings(path: Path | None = None) -> Settings:
    """Valores por defecto + lo guardado por el usuario. Ignora valores inválidos."""
    settings = Settings()
    data = _read_json(path or user_settings_path())
    for section, keys in _PERSISTED.items():
        target = getattr(settings, section)
        saved = data.get(section, {})
        if not isinstance(saved, dict):
            continue
        for key in keys:
            if key in saved:
                current = getattr(target, key)
                value = saved[key]
                try:
                    if isinstance(current, bool):
                        value = bool(value)
                    elif isinstance(current, int):
                        value = int(value)
                    elif isinstance(current, float):
                        value = float(value)
                    elif isinstance(current, str):
                        value = str(value)
                except (TypeError, ValueError):
                    continue
                setattr(target, key, value)
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    """Guarda los campos editables sin borrar otras claves (p. ej. active_profile)."""
    import json

    path = path or user_settings_path()
    data = _read_json(path)
    for section, keys in _PERSISTED.items():
        src = getattr(settings, section)
        data[section] = {k: getattr(src, k) for k in keys}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def save_gesture_config(config: GestureConfig, user_path: Path | None = None) -> Path:
    """Guarda la configuración de todos los gestos en la copia del usuario."""
    import json

    path = user_path or user_gesture_definitions_path()
    data = {
        "gestures": {
            gid: {
                "enabled": g.enabled,
                "min_confidence": round(g.min_confidence, 3),
                "stability_ms": g.stability_ms,
                "cooldown_ms": g.cooldown_ms,
            }
            for gid, g in config.gestures.items()
        }
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def reset_gesture_config(user_path: Path | None = None) -> GestureConfig:
    path = user_path or user_gesture_definitions_path()
    if path.is_file():
        path.unlink()
    return load_gesture_config(user_path=path)

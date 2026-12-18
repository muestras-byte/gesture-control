"""Perfiles: asignaciones gesto -> acción guardadas en JSON.

- Perfiles de fábrica: carpeta profiles/ del proyecto (solo lectura).
- Copias modificadas por el usuario: %LOCALAPPDATA%\\GestureControl\\profiles.
- Perfil activo: %LOCALAPPDATA%\\GestureControl\\settings.json.

Cambiar una asignación nunca requiere tocar código.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

DEFAULT_PROFILE = "default"


@dataclass(frozen=True)
class Mapping:
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True


@dataclass
class Profile:
    profile_id: str
    name: str
    description: str
    mappings: dict[str, Mapping]

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        pid = str(data.get("id", "")).strip()
        if not pid:
            raise ValueError("El perfil necesita un 'id'")
        mappings = {}
        for gesture, raw in (data.get("mappings") or {}).items():
            if not isinstance(raw, dict) or not raw.get("action"):
                raise ValueError(f"Asignación inválida para '{gesture}' en el perfil '{pid}'")
            params = raw.get("params") or {}
            if not isinstance(params, dict):
                raise ValueError(f"'params' de '{gesture}' debe ser un objeto")
            mappings[gesture] = Mapping(str(raw["action"]), dict(params), bool(raw.get("enabled", True)))
        return cls(pid, str(data.get("name", pid)), str(data.get("description", "")), mappings)

    def to_dict(self) -> dict:
        return {
            "id": self.profile_id,
            "name": self.name,
            "description": self.description,
            "mappings": {
                g: {"action": m.action, "params": m.params, "enabled": m.enabled}
                for g, m in self.mappings.items()
            },
        }


class ProfileManager:
    def __init__(self, defaults_dir: Path, user_dir: Path, settings_path: Path) -> None:
        self.defaults_dir = Path(defaults_dir)
        self.user_dir = Path(user_dir)
        self.settings_path = Path(settings_path)
        self._lock = threading.RLock()
        self.profiles: dict[str, Profile] = {}
        self.active_id = DEFAULT_PROFILE
        self.reload()

    # --------------------------------------------------------------- carga
    def _read(self, path: Path) -> Optional[Profile]:
        try:
            with open(path, encoding="utf-8") as fh:
                return Profile.from_dict(json.load(fh))
        except (OSError, ValueError) as exc:
            log.warning("Perfil ignorado %s: %s", path, exc)
            return None

    def reload(self) -> None:
        with self._lock:
            profiles: dict[str, Profile] = {}
            for directory in (self.defaults_dir, self.user_dir):  # el usuario sobrescribe
                if directory.is_dir():
                    for path in sorted(directory.glob("*.json")):
                        p = self._read(path)
                        if p:
                            profiles[p.profile_id] = p
            if not profiles:
                raise FileNotFoundError(f"No hay perfiles en {self.defaults_dir}")
            self.profiles = profiles
            wanted = self._read_settings().get("active_profile", DEFAULT_PROFILE)
            self.active_id = wanted if wanted in profiles else (
                DEFAULT_PROFILE if DEFAULT_PROFILE in profiles else next(iter(profiles))
            )

    def _read_settings(self) -> dict:
        try:
            with open(self.settings_path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_settings(self, updates: dict) -> None:
        data = self._read_settings()
        data.update(updates)
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.settings_path)

    # ------------------------------------------------------------- consulta
    @property
    def active(self) -> Profile:
        with self._lock:
            return self.profiles[self.active_id]

    def mapping_for(self, gesture_id: str) -> Optional[Mapping]:
        with self._lock:
            return self.profiles[self.active_id].mappings.get(gesture_id)

    def list(self) -> list[Profile]:
        with self._lock:
            return list(self.profiles.values())

    # -------------------------------------------------------------- cambios
    def set_active(self, profile_id: str) -> None:
        with self._lock:
            if profile_id not in self.profiles:
                raise KeyError(f"Perfil desconocido: {profile_id}")
            self.active_id = profile_id
            self._write_settings({"active_profile": profile_id})

    def set_mapping(self, gesture_id: str, action: str, params: Optional[dict] = None,
                    enabled: bool = True, profile_id: Optional[str] = None) -> None:
        """Cambia una asignación y guarda una copia del perfil en la carpeta del usuario."""
        with self._lock:
            pid = profile_id or self.active_id
            profile = self.profiles[pid]
            profile.mappings[gesture_id] = Mapping(action, dict(params or {}), enabled)
            self._save_user_copy(profile)

    def set_enabled(self, gesture_id: str, enabled: bool, profile_id: Optional[str] = None) -> None:
        with self._lock:
            pid = profile_id or self.active_id
            m = self.profiles[pid].mappings.get(gesture_id)
            if m is None:
                raise KeyError(f"'{gesture_id}' no tiene asignación en '{pid}'")
            self.set_mapping(gesture_id, m.action, m.params, enabled, pid)

    def reset_profile(self, profile_id: str) -> None:
        """Elimina la copia del usuario y vuelve a la versión de fábrica."""
        with self._lock:
            user_file = self.user_dir / f"{profile_id}.json"
            if user_file.is_file():
                user_file.unlink()
            self.reload()

    def _save_user_copy(self, profile: Profile) -> None:
        self.user_dir.mkdir(parents=True, exist_ok=True)
        path = self.user_dir / f"{profile.profile_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

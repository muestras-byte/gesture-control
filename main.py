"""Gesture Control - punto de entrada (Sprint 1: visor de seguimiento de mano).

Uso:
    python main.py                  # abre el visor de desarrollo
    python main.py --camera 1       # preselecciona otra cámara
    python main.py --list-cameras   # lista cámaras disponibles y sale
    python main.py --check          # verifica modelo y cámaras sin abrir la interfaz
"""

from __future__ import annotations

import argparse
import logging
import sys

try:
    import cv2  # noqa: F401
    import mediapipe  # noqa: F401
    import numpy  # noqa: F401
except ImportError as exc:  # dependencias sin instalar o instalación incompleta
    sys.exit(
        f"Falta una dependencia ({exc.name}). Activa el entorno virtual y ejecuta:\n"
        "    pip install -r requirements.txt"
    )

from app.application import setup_logging
from app.settings import Settings
from perception.camera_manager import list_cameras


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gesture Control (Sprint 1)")
    parser.add_argument("--camera", type=int, default=None, help="índice de cámara")
    parser.add_argument("--list-cameras", action="store_true", help="listar cámaras y salir")
    parser.add_argument("--check", action="store_true", help="verificar entorno y salir")
    parser.add_argument("--no-mirror", action="store_true", help="no espejar la imagen")
    parser.add_argument("--debug", action="store_true", help="registro detallado")
    parser.add_argument("--log-scores", action="store_true",
                        help="guardar puntuaciones de gestos por fotograma en data/diagnostics")
    args = parser.parse_args(argv)

    setup_logging(logging.DEBUG if args.debug else logging.INFO)
    settings = Settings()
    if args.camera is not None:
        settings.camera.index = args.camera
    if args.no_mirror:
        settings.tracking.mirror = False
    if args.log_scores:
        import time

        from app.settings import PROJECT_ROOT

        stamp = time.strftime("%Y%m%d-%H%M%S")
        settings.diagnostics_path = PROJECT_ROOT / "data" / "diagnostics" / f"scores_{stamp}.jsonl"
        print(f"Diagnóstico activado: {settings.diagnostics_path}")

    if args.list_cameras or args.check:
        cams = list_cameras(settings.camera.max_probe_index)
        print(f"Cámaras disponibles: {cams if cams else 'ninguna'}")
        if args.list_cameras:
            return 0 if cams else 1
        model = settings.tracking.model_path
        model_ok = model.is_file()
        print(f"Modelo MediaPipe: {'OK' if model_ok else 'NO ENCONTRADO'} ({model})")
        if model_ok:
            from perception.hand_tracker import HandTracker

            with HandTracker(model):
                print("Modelo cargado correctamente.")
        return 0 if (cams and model_ok) else 1

    from ui.debug_viewer import run_viewer

    return run_viewer(settings)


if __name__ == "__main__":
    sys.exit(main())

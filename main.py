"""Gesture Control - punto de entrada.

Uso:
    python main.py                  # abre la aplicación (panel + bandeja del sistema)
    python main.py --minimized      # abre directamente en la bandeja (cámara apagada)
    python main.py --camera 1       # usa otra cámara en esta ejecución
    python main.py --list-cameras   # lista cámaras disponibles y sale
    python main.py --check          # verifica modelo y cámaras sin abrir la interfaz
    python main.py --viewer         # visor de desarrollo de los sprints 1-3
"""

from __future__ import annotations

import argparse
import logging
import os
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
from app.settings import load_settings
from perception.camera_manager import list_cameras


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gesture Control")
    parser.add_argument("--camera", type=int, default=None, help="índice de cámara")
    parser.add_argument("--list-cameras", action="store_true", help="listar cámaras y salir")
    parser.add_argument("--check", action="store_true", help="verificar entorno y salir")
    parser.add_argument("--no-mirror", action="store_true", help="no espejar la imagen")
    parser.add_argument("--debug", action="store_true", help="registro detallado")
    parser.add_argument("--log-scores", action="store_true",
                        help="guardar puntuaciones de gestos por fotograma en data/diagnostics")
    parser.add_argument("--minimized", action="store_true", help="abrir en la bandeja del sistema")
    parser.add_argument("--viewer", action="store_true", help="visor de desarrollo (sprints 1-3)")
    args = parser.parse_args(argv)

    setup_logging(logging.DEBUG if args.debug else logging.INFO)
    settings = load_settings()
    if args.camera is not None:
        settings.camera.index = args.camera
    if args.no_mirror:
        settings.tracking.mirror = False
    if args.log_scores:
        import time

        from app.settings import PROJECT_ROOT, user_data_dir

        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = user_data_dir() if getattr(sys, "frozen", False) else PROJECT_ROOT / "data"
        settings.diagnostics_path = base / "diagnostics" / f"scores_{stamp}.jsonl"
        if sys.stdout is not None:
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

    if args.viewer:
        from ui.debug_viewer import run_viewer

        return run_viewer(settings)

    from ui.main_window import run_app

    def hook(ctrl) -> None:
        if settings.diagnostics_path is not None:
            from app.diagnostics import ScoreLogger

            ctrl.score_logger = ScoreLogger(settings.diagnostics_path)

    code = run_app(settings, minimized=args.minimized, controller_hook=hook)
    # La cámara ya se liberó en run_app. Si algún hilo quedara bloqueado (por
    # ejemplo un driver de cámara que no responde), no dejar el proceso vivo.
    logging.shutdown()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())

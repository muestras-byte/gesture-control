"""Descarga única del modelo MediaPipe Hand Landmarker.

    python scripts/download_model.py

Guarda el modelo en assets/mediapipe/hand_landmarker.task. La aplicación nunca
descarga el modelo por sí misma: solo lo carga desde disco.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.settings import DEFAULT_MODEL_PATH, MODEL_URL  # noqa: E402

# El modelo float16 pesa ~7.8 MB; algo mucho menor indica una descarga fallida.
MIN_BYTES = 1_000_000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="volver a descargar aunque exista")
    args = parser.parse_args()

    target = DEFAULT_MODEL_PATH
    if target.is_file() and target.stat().st_size >= MIN_BYTES and not args.force:
        print(f"El modelo ya existe: {target}")
        return 0

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    print(f"Descargando {MODEL_URL}")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as resp, open(tmp, "wb") as fh:
            while chunk := resp.read(1 << 16):
                fh.write(chunk)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        print(f"Error de descarga: {exc}", file=sys.stderr)
        return 1

    size = tmp.stat().st_size
    if size < MIN_BYTES:
        tmp.unlink(missing_ok=True)
        print(f"Archivo descargado demasiado pequeño ({size} bytes)", file=sys.stderr)
        return 1
    tmp.replace(target)
    print(f"Modelo guardado en {target} ({size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

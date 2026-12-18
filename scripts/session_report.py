"""Resumen de una sesión de prueba de gestos a partir de gesture_events.jsonl.

Protocolo sugerido: abre el visor, realiza cada gesto N veces y luego ejecuta

    python scripts/session_report.py --minutes 10 --expect fist=20 open_palm=20

Muestra cuántos eventos produjo cada gesto, su confianza media y, con
--expect, la tasa de detección frente a las repeticiones realizadas.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.settings import logs_dir  # noqa: E402


def load_events(path: Path, since: float | None) -> list[dict]:
    events = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if since is None or e.get("timestamp", 0) >= since:
                events.append(e)
    return events


def summarize(events: list[dict], expected: dict[str, int]) -> str:
    by: dict[str, list[dict]] = defaultdict(list)
    for e in events:
        by[e["gesture_id"]].append(e)
    lines = [f"{'gesto':16s} {'eventos':>7s} {'conf. media':>11s} {'dur. media':>10s} {'esperados':>9s} {'tasa':>6s}"]
    for gid in sorted(set(by) | set(expected)):
        evs = by.get(gid, [])
        n = len(evs)
        conf = sum(e["confidence"] for e in evs) / n if n else 0.0
        dur = sum(e["duration_ms"] for e in evs) / n if n else 0.0
        exp = expected.get(gid)
        rate = f"{min(n, exp) / exp * 100:5.0f}%" if exp else "     -"
        lines.append(f"{gid:16s} {n:7d} {conf:11.2f} {dur:8.0f}ms {exp if exp else '-':>9} {rate}")
    extra = sum(len(v) for g, v in by.items() if expected and g not in expected)
    if expected:
        lines.append(f"\nEventos de gestos no esperados (posibles falsos positivos): {extra}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=logs_dir() / "gesture_events.jsonl")
    ap.add_argument("--minutes", type=float, default=None, help="solo los últimos N minutos")
    ap.add_argument("--expect", nargs="*", default=[], help="gesto=repeticiones")
    args = ap.parse_args()

    if not args.file.is_file():
        print(f"No existe {args.file}. Ejecuta primero el visor y realiza gestos.")
        return 1
    expected = {}
    for item in args.expect:
        gid, _, n = item.partition("=")
        expected[gid] = int(n)
    since = time.time() - args.minutes * 60 if args.minutes else None
    events = load_events(args.file, since)
    print(f"{len(events)} eventos en {args.file}\n")
    print(summarize(events, expected))
    return 0


if __name__ == "__main__":
    sys.exit(main())

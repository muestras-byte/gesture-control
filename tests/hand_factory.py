"""Fábrica de manos sintéticas con anatomía plausible para probar gestos.

Construye los 21 landmarks en 3D (metros, eje y hacia abajo como en la imagen)
a partir de la flexión de cada dedo, y los proyecta a coordenadas de imagen
normalizadas. Permite rotar, escalar y trasladar la mano.
"""

from __future__ import annotations

import math

import numpy as np

from perception.landmark_processor import HandLandmarks

# Base de cada dedo (MCP) relativa a la muñeca, en metros.
_MCP = {
    "index": (-0.025, -0.090),
    "middle": (0.000, -0.095),
    "ring": (0.020, -0.088),
    "pinky": (0.038, -0.075),
}
_SEGMENTS = {
    "index": (0.040, 0.025, 0.020),
    "middle": (0.045, 0.028, 0.021),
    "ring": (0.042, 0.026, 0.020),
    "pinky": (0.032, 0.020, 0.018),
}
_START = {"index": 1, "middle": 5, "ring": 9, "pinky": 13}  # +4 = MCP index

EXTENDED = (0.0, 0.0, 0.0)
CURLED = (75.0, 100.0, 65.0)
HALF = (35.0, 45.0, 25.0)


def _finger(points, name, flex, spread_deg=0.0):
    mcp_idx = _START[name] + 4
    base = np.array([*_MCP[name], 0.0])
    points[mcp_idx] = base
    phi = 0.0
    pos = base
    s = math.radians(spread_deg)
    for k, (length, ang) in enumerate(zip(_SEGMENTS[name], flex)):
        phi += math.radians(ang)
        # Flexión en el plano y-z (hacia la cámara, z negativo) con apertura lateral.
        d = np.array([math.sin(s) * math.cos(phi), -math.cos(s) * math.cos(phi), -math.sin(phi)])
        pos = pos + length * d
        points[mcp_idx + 1 + k] = pos


def _thumb(points, mode, angle_deg):
    cmc = np.array([-0.028, -0.025, 0.0])
    points[1] = cmc
    if mode == "tucked":
        points[2] = cmc + [-0.012, -0.022, -0.015]
        points[3] = points[2] + [0.012, -0.022, -0.020]
        points[4] = points[3] + [0.018, -0.012, -0.012]
        return
    a = math.radians(angle_deg)
    d = np.array([math.sin(a), -math.cos(a), 0.0])  # 0° = hacia arriba en la imagen
    points[2] = cmc + 0.035 * d
    points[3] = points[2] + 0.030 * d
    points[4] = points[3] + 0.028 * d


def build_hand(
    fingers: dict[str, tuple[float, float, float]] | None = None,
    thumb: str = "out",
    thumb_angle: float = -35.0,
    rotation_deg: float = 0.0,
    center=(0.5, 0.55),
    scale: float = 2.5,
    aspect: float = 4 / 3,
    handedness: str = "Right",
    noise: float = 0.0,
    rng: np.random.Generator | None = None,
) -> HandLandmarks:
    fingers = {**{n: EXTENDED for n in _MCP}, **(fingers or {})}
    world = np.zeros((21, 3))
    spreads = {"index": -8, "middle": 0, "ring": 6, "pinky": 12}
    for name, flex in fingers.items():
        _finger(world, name, flex, spreads[name])
    _thumb(world, thumb, thumb_angle)

    # Rotación en el plano de la imagen (alrededor de la muñeca).
    r = math.radians(rotation_deg)
    rot = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    world = world @ rot.T
    if noise and rng is not None:
        world = world + rng.normal(0, noise, world.shape)

    img = np.zeros((21, 3), dtype=np.float32)
    img[:, 0] = center[0] + world[:, 0] * scale / aspect
    img[:, 1] = center[1] + world[:, 1] * scale
    img[:, 2] = world[:, 2] * scale
    world_c = (world - world.mean(axis=0)).astype(np.float32)
    return HandLandmarks(points=img, handedness=handedness, handedness_score=0.97,
                         world_points=world_c)


def pose(name: str, **kw) -> HandLandmarks:
    """Manos sintéticas para cada gesto estático del catálogo."""
    c = CURLED
    if name == "open_palm":
        return build_hand(**kw)
    if name == "fist":
        return build_hand({n: c for n in _MCP}, thumb="tucked", **kw)
    if name == "two_fingers":
        return build_hand({"ring": c, "pinky": c}, thumb="tucked", **kw)
    if name == "index_pointing":
        return build_hand({"middle": c, "ring": c, "pinky": c}, thumb="tucked", **kw)
    if name == "thumb_up":
        return build_hand({n: c for n in _MCP}, thumb="out", thumb_angle=-10.0, **kw)
    if name == "thumb_down":
        kw.setdefault("rotation_deg", 180.0)
        return build_hand({n: c for n in _MCP}, thumb="out", thumb_angle=-10.0, **kw)
    if name in ("pinch", "ok_sign"):
        # Pellizco: los otros tres dedos recogidos. OK: los otros tres estirados.
        others = {} if name == "ok_sign" else {"middle": c, "ring": c, "pinky": c}
        hand = build_hand({"index": HALF, **others}, thumb="out", **kw)
        # Lleva la punta del pulgar a tocar la punta del índice.
        world = hand.world_points.copy()
        pts = hand.points.copy()
        for arr in (world, pts):
            tip = arr[8].copy()
            ip = arr[3]
            arr[4] = tip + (ip - tip) * 0.08
        return HandLandmarks(points=pts, handedness=hand.handedness,
                             handedness_score=hand.handedness_score, world_points=world)
    raise ValueError(name)

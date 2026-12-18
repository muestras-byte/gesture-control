"""Reconocimiento de gestos dinámicos a partir de la trayectoria de la palma.

- swipe_left / swipe_right: desplazamiento horizontal rápido y recto.
- move_up / move_down: desplazamiento vertical rápido y recto (scroll).
- wave: oscilación horizontal con varias inversiones de sentido.

Las direcciones son las del usuario: "derecha" es su derecha.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from recognition.motion_detector import MotionHistory

DYNAMIC_GESTURES = ("swipe_left", "swipe_right", "move_up", "move_down", "wave")


@dataclass(frozen=True)
class DynamicParams:
    # Desplazamientos (en alturas de fotograma).
    swipe_min_distance: float = 0.25
    swipe_max_duration_ms: float = 700.0
    swipe_min_straightness: float = 0.8   # |desplazamiento neto| / longitud recorrida
    swipe_axis_ratio: float = 2.0         # eje principal >= ratio * eje secundario
    vertical_min_distance: float = 0.2
    # Ondeamiento.
    wave_window_ms: float = 1800.0
    wave_min_amplitude: float = 0.05      # tramo mínimo entre dos inversiones
    wave_max_amplitude: float = 0.7       # más grande que esto es un desplazamiento
    wave_min_reversals: int = 3
    wave_min_open: float = 0.5            # extensión media mínima de los dedos


@dataclass(frozen=True)
class DynamicDetection:
    gesture_id: str
    confidence: float
    duration_ms: float


def _clamp01(v: float) -> float:
    return float(min(1.0, max(0.0, v)))


class DynamicGestureRecognizer:
    def __init__(self, params: DynamicParams | None = None,
                 enabled: tuple[str, ...] = DYNAMIC_GESTURES) -> None:
        self.p = params or DynamicParams()
        self.enabled = set(enabled)

    def recognize(self, motion: MotionHistory, openness: float = 1.0) -> DynamicDetection | None:
        """Analiza la trayectoria. `openness` = extensión media de los dedos (0-1)."""
        if len(motion) < 4:
            return None
        if "wave" in self.enabled:
            wave = self._wave(motion, openness)
            if wave:
                return wave
        return self._swipe(motion)

    # ----------------------------------------------------------- swipes
    def _swipe(self, motion: MotionHistory) -> DynamicDetection | None:
        p = self.p
        t, x, y = motion.arrays(p.swipe_max_duration_ms)
        if len(t) < 4:
            return None
        best: DynamicDetection | None = None
        # Busca el inicio más reciente desde el que el trayecto hasta el final es un swipe.
        for i in range(len(t) - 3, -1, -1):
            dx, dy = x[-1] - x[i], y[-1] - y[i]
            seg = np.hypot(np.diff(x[i:]), np.diff(y[i:])).sum()
            if seg <= 0:
                continue
            straight = np.hypot(dx, dy) / seg
            horizontal = abs(dx) >= p.swipe_axis_ratio * abs(dy)
            vertical = abs(dy) >= p.swipe_axis_ratio * abs(dx)
            if horizontal and abs(dx) >= p.swipe_min_distance:
                gid = "swipe_right" if dx > 0 else "swipe_left"
                dist_score = abs(dx) / p.swipe_min_distance
            elif vertical and abs(dy) >= p.vertical_min_distance:
                gid = "move_down" if dy > 0 else "move_up"
                dist_score = abs(dy) / p.vertical_min_distance
            else:
                continue
            if gid not in self.enabled or straight < p.swipe_min_straightness:
                continue
            conf = _clamp01(0.5 * min(dist_score, 1.5) / 1.5 + 0.5 * straight)
            cand = DynamicDetection(gid, round(conf, 4), float(t[-1] - t[i]))
            if best is None or cand.confidence > best.confidence:
                best = cand
        return best

    # ------------------------------------------------------------- wave
    def _wave(self, motion: MotionHistory, openness: float) -> DynamicDetection | None:
        p = self.p
        if openness < p.wave_min_open:
            return None
        t, x, y = motion.arrays(p.wave_window_ms)
        if len(t) < 6:
            return None
        # Extremos con histéresis: un nuevo tramo empieza cuando el movimiento
        # retrocede al menos wave_min_amplitude desde el último extremo.
        strokes: list[float] = []
        direction = 0
        ext_x = x[0]
        start_t = t[0]
        for xi in x[1:]:
            if direction == 0:
                if abs(xi - x[0]) >= p.wave_min_amplitude:
                    direction = 1 if xi > x[0] else -1
                    ext_x = xi
                continue
            if direction > 0:
                if xi > ext_x:
                    ext_x = xi
                elif ext_x - xi >= p.wave_min_amplitude:
                    strokes.append(ext_x)
                    direction, ext_x = -1, xi
            else:
                if xi < ext_x:
                    ext_x = xi
                elif xi - ext_x >= p.wave_min_amplitude:
                    strokes.append(ext_x)
                    direction, ext_x = 1, xi
        reversals = len(strokes)
        if reversals < p.wave_min_reversals:
            return None
        amps = np.abs(np.diff(strokes)) if len(strokes) > 1 else np.array([p.wave_min_amplitude])
        if amps.max() > p.wave_max_amplitude:
            return None
        # Poco desplazamiento vertical respecto al horizontal.
        if np.ptp(y) > 0.75 * np.ptp(x):
            return None
        conf = _clamp01(0.6 + 0.1 * (reversals - p.wave_min_reversals) + 0.3 * (openness - 0.5) * 2)
        return DynamicDetection("wave", round(min(conf, 1.0), 4), float(t[-1] - start_t))


# ----------------------------------------------------------------- perilla
def wrap_deg(a: float) -> float:
    """Normaliza un ángulo a (-180, 180]."""
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


@dataclass(frozen=True)
class KnobParams:
    enter_closeness: float = 0.6   # pellizco para empezar
    exit_closeness: float = 0.35   # pellizco para soltar (histéresis)
    min_index_reach: float = 0.5
    release_ms: float = 150.0
    deadband_deg: float = 15.0     # giro mínimo para entrar en modo perilla
    tick_deg: float = 8.0          # grados por paso


@dataclass(frozen=True)
class KnobUpdate:
    pinching: bool
    active: bool        # el giro superó la zona muerta: es una perilla, no un clic
    started: bool       # se activó en este fotograma
    ticks: int          # pasos en este fotograma: + sentido horario del usuario, - antihorario
    angle_deg: float    # giro acumulado desde que empezó el pellizco


class KnobTracker:
    """Pellizco sostenido + giro de la mano = perilla.

    El ángulo es el de la recta muñeca -> base del dedo medio, en coordenadas
    orientadas al usuario (x hacia su derecha, y hacia abajo). Así, girar la
    mano en sentido horario visto por el usuario (hacia su derecha) aumenta
    el ángulo y produce pasos positivos.
    """

    def __init__(self, params: KnobParams | None = None) -> None:
        self.p = params or KnobParams()
        self.reset()

    def reset(self) -> None:
        self.pinching = False
        self.active = False
        self._start = 0.0
        self._anchor = 0.0
        self._last = 0.0
        self._low_since: float | None = None

    def update(self, closeness: float, index_reach: float, angle_deg: float,
               now_ms: float) -> KnobUpdate:
        p = self.p
        started = False
        ticks = 0
        if not self.pinching:
            if closeness >= p.enter_closeness and index_reach >= p.min_index_reach:
                self.pinching = True
                self.active = False
                self._start = self._anchor = self._last = angle_deg
                self._low_since = None
        else:
            if closeness < p.exit_closeness:
                if self._low_since is None:
                    self._low_since = now_ms
                elif now_ms - self._low_since >= p.release_ms:
                    self.reset()
                    return KnobUpdate(False, False, False, 0, 0.0)
            else:
                self._low_since = None

        if self.pinching:
            # Desenrollar el ángulo para que cruzar ±180° no produzca saltos.
            angle = self._last + wrap_deg(angle_deg - self._last)
            self._last = angle
            if not self.active and abs(angle - self._start) >= p.deadband_deg:
                self.active = True
                started = True
                self._anchor = angle
            elif self.active:
                steps = int((angle - self._anchor) / p.tick_deg)
                if steps:
                    ticks = steps
                    self._anchor += steps * p.tick_deg
        return KnobUpdate(self.pinching, self.active, started, ticks, self._last - self._start)


def hand_roll_deg(points_xy: np.ndarray, mirrored: bool = True) -> float:
    """Ángulo (grados) de la recta muñeca -> MCP del medio, orientado al usuario."""
    v = points_xy[9] - points_xy[0]
    x = float(v[0]) if mirrored else -float(v[0])
    return float(np.degrees(np.arctan2(float(v[1]), x)))

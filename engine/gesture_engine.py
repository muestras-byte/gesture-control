"""Motor de gestos: convierte landmarks por fotograma en eventos normalizados.

Flujo por fotograma:
    landmarks -> GestureClassifier (estático + dinámico)
              -> umbrales de confianza y gestos habilitados (configuración)
              -> GestureStateMachine (estabilidad, enganche, rechazo)
              -> CooldownManager
              -> GestureEvent -> EventManager

El motor no sabe qué acción ejecutará cada gesto (Sprint 3).
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.settings import GestureConfig
from engine.cooldown_manager import CooldownManager
from engine.event_manager import EventManager, GestureEvent
from perception.landmark_processor import HandLandmarks
from recognition.dynamic_gestures import (
    DynamicDetection,
    DynamicGestureRecognizer,
    DynamicParams,
    KnobParams,
    KnobTracker,
)
from recognition.gesture_classifier import FrameClassification, GestureClassifier
from recognition.pointer import PointerParams, PointerTracker
from recognition.gesture_states import GestureState, GestureStateMachine, RejectReason
from recognition.static_gestures import StaticGestureRecognizer


@dataclass
class EngineStats:
    recognized: int = 0
    by_gesture: Counter = field(default_factory=Counter)
    rejected_by_reason: Counter = field(default_factory=Counter)
    frames: int = 0
    total_ms: float = 0.0

    @property
    def rejected(self) -> int:
        return sum(self.rejected_by_reason.values())

    @property
    def avg_ms(self) -> float:
        return self.total_ms / self.frames if self.frames else 0.0


@dataclass(frozen=True)
class EngineSnapshot:
    state: GestureState
    candidate: Optional[str]
    candidate_progress: float
    static_gesture: Optional[str]      # lo que se ve en este fotograma
    static_confidence: float
    moving: bool
    speed: float
    cooldown_ms: float
    last_event: Optional[GestureEvent]
    recognized: int
    rejected: int
    avg_ms: float


@dataclass
class _PendingSwipe:
    detection: DynamicDetection
    t_ms: float
    hand: str
    static_id: Optional[str]

    @property
    def direction(self) -> int:
        return 1 if self.detection.gesture_id == "swipe_right" else -1


@dataclass
class _PendingPinch:
    t_ms: float
    confidence: float
    duration_ms: float
    hand: str


class GestureEngine:
    def __init__(
        self,
        config: GestureConfig,
        events: Optional[EventManager] = None,
        mirrored: bool = True,
        wall_clock: Callable[[], float] = time.time,
        pointer_params: Optional[PointerParams] = None,
    ) -> None:
        self.config = config
        self.events = events or EventManager()
        self._wall = wall_clock
        e = config.engine
        dyn_params = DynamicParams(**config.dynamic) if config.dynamic else DynamicParams()
        self.classifier = GestureClassifier(
            static=StaticGestureRecognizer(
                min_score=0.3, ambiguity_margin=float(e.get("ambiguity_margin", 0.15))
            ),
            dynamic=DynamicGestureRecognizer(dyn_params, enabled=config.enabled_ids("dynamic")),
            still_speed=float(e.get("still_speed", 0.6)),
            mirrored=mirrored,
            motion_window_ms=max(1500.0, dyn_params.wave_window_ms),
        )
        self.machine = GestureStateMachine(
            stability_ms=self._stability_ms,
            grace_ms=float(e.get("grace_ms", 120)),
            release_ms=float(e.get("release_ms", 150)),
        )
        self.cooldown = CooldownManager(float(e.get("global_cooldown_ms", 300)))
        self.double_pinch_window_ms = float(e.get("double_pinch_window_ms", 700))
        self.knob = KnobTracker(KnobParams(
            deadband_deg=float(e.get("knob_deadband_deg", 15)),
            tick_deg=float(e.get("knob_tick_deg", 8)),
        ))
        self.stats = EngineStats()
        self.last_event: Optional[GestureEvent] = None
        self._pending_pinch: Optional[_PendingPinch] = None
        # Un desplazamiento con la mano abierta espera un momento: si la mano
        # vuelve en sentido contrario es un ondeamiento, no un desplazamiento.
        self.swipe_hold_ms = float(e.get("open_swipe_hold_ms", 300))
        self._wave_min_open = dyn_params.wave_min_open
        self._wave_window_ms = dyn_params.wave_window_ms
        self._pending_swipe: Optional[_PendingSwipe] = None
        self._wave_until = 0.0
        # Modo puntero (lo activa el ActionRouter mediante set_pointer_mode).
        self.pointer = PointerTracker(pointer_params, mirrored=mirrored)
        self.pointer_mode = False
        self._pointer_request: Optional[bool] = None
        self.pointer_lost_exit_ms = 5000.0
        self._pointer_lost_since: Optional[float] = None
        self._issue: Optional[tuple[str, str]] = None
        self._handedness: Optional[str] = None
        self._last: Optional[FrameClassification] = None
        self._last_still_static: Optional[str] = None
        self._now_ms = 0.0

    # -------------------------------------------------------------- público
    def reset(self) -> None:
        self.machine.reset()
        self.classifier.reset_motion()
        self.cooldown.reset()
        self.knob.reset()
        self.pointer.reset()
        self._pending_pinch = None
        self._pending_swipe = None
        self._wave_until = 0.0
        self._issue = None
        self._handedness = None
        self._last = None
        self._last_still_static = None

    def update(self, hands: list[HandLandmarks], image_size: tuple[int, int],
               now_ms: float) -> list[GestureEvent]:
        t0 = time.perf_counter()
        self._now_ms = now_ms
        emitted: list[GestureEvent] = []
        try:
            self._flush_pending_pinch(now_ms, emitted)
            self._flush_pending_swipe(now_ms, emitted, force=not hands)
            req, self._pointer_request = self._pointer_request, None
            if req is not None:
                self.set_pointer_mode(req)
            if self.pointer_mode:
                self._update_pointer(hands, image_size, now_ms, emitted)
                return emitted
            if not hands:
                self.machine.hand_lost()
                self.classifier.reset_motion()
                self.knob.reset()
                self._issue = None
                self._handedness = None
                self._last = None
                self._last_still_static = None
                return emitted

            hand = hands[0]
            if self._handedness is not None and hand.handedness != self._handedness:
                # Cambió la mano: no mezclar trayectorias ni candidatos.
                self.machine.hand_lost()
                self.classifier.reset_motion()
            self._handedness = hand.handedness

            w, h = image_size
            cls = self.classifier.classify(hand, now_ms, w / h if h else 4 / 3)
            self._last = cls
            if not cls.moving:
                self._last_still_static = cls.static.gesture_id
            label = hand.handedness.lower() if hand.handedness else "unknown"

            if self._handle_knob(cls, label, now_ms, emitted):
                return emitted
            if self._handle_dynamic(cls, label, now_ms, emitted):
                return emitted
            self._handle_static(cls, label, now_ms, emitted)
            return emitted
        finally:
            self.stats.frames += 1
            self.stats.total_ms += (time.perf_counter() - t0) * 1000.0

    # --------------------------------------------------------- modo puntero
    def request_pointer_mode(self, active: bool) -> None:
        """Seguro desde cualquier hilo: se aplica en el siguiente fotograma."""
        self._pointer_request = active

    def set_pointer_mode(self, active: bool) -> None:
        """Llamado desde el hilo de procesamiento (vía el router)."""
        if active == self.pointer_mode:
            return
        self.pointer_mode = active
        self.pointer.reset()
        self.knob.reset()
        self._pending_pinch = None
        self._pending_swipe = None
        self._pointer_lost_since = None
        self.classifier.reset_motion()
        # La postura con la que se entra o se sale (índice, puño) no se dispara.
        cls = self._last
        self.machine.reset()
        if cls is not None and cls.static.gesture_id:
            self.machine.latch(cls.static.gesture_id, self._now_ms)

    def _publish_pointer(self, hand: str, data: dict, emitted: list[GestureEvent]) -> None:
        event = GestureEvent("pointer", 1.0, hand, 0.0, "pointer", self._wall(), data=data)
        emitted.append(event)
        self.events.publish(event)

    def _update_pointer(self, hands: list[HandLandmarks], image_size: tuple[int, int],
                        now: float, emitted: list[GestureEvent]) -> None:
        if not hands:
            released = self.pointer.release_all()
            if self._pointer_lost_since is None:
                self._pointer_lost_since = now
            lost_long = now - self._pointer_lost_since >= self.pointer_lost_exit_ms
            if released or lost_long:
                self._publish_pointer("unknown", {"events": released, "exit": lost_long}, emitted)
            self.machine.hand_lost()
            self.classifier.reset_motion()
            self._last = None
            return
        self._pointer_lost_since = None
        hand = hands[0]
        w, h = image_size
        cls = self.classifier.classify(hand, now, w / h if h else 4 / 3)
        self._last = cls
        fist = self.config.get("fist")
        is_fist = (cls.static.gesture_id == "fist"
                   and cls.static.confidence >= (fist.min_confidence if fist else 0.6))
        f = self.pointer.update(hand, now, is_fist)
        self.machine.state = GestureState.TRACKING
        label = hand.handedness.lower() if hand.handedness else "unknown"
        self._publish_pointer(label, {"x": f.x, "y": f.y, "left": f.left, "right": f.right,
                                      "events": f.events, "exit": f.exit}, emitted)

    @property
    def last_classification(self) -> Optional[FrameClassification]:
        return self._last

    def snapshot(self) -> EngineSnapshot:
        cls = self._last
        now = self._now_ms
        return EngineSnapshot(
            state=self.machine.state,
            candidate=self.machine.candidate,
            candidate_progress=self.machine.candidate_progress(now),
            static_gesture=cls.static.gesture_id if cls else None,
            static_confidence=cls.static.confidence if cls else 0.0,
            moving=cls.moving if cls else False,
            speed=cls.speed if cls else 0.0,
            cooldown_ms=self.cooldown.remaining_ms(now),
            last_event=self.last_event,
            recognized=self.stats.recognized,
            rejected=self.stats.rejected + sum(self.machine.rejections.values()),
            avg_ms=self.stats.avg_ms,
        )

    def rejections(self) -> Counter:
        return self.stats.rejected_by_reason + self.machine.rejections

    # ------------------------------------------------------------- internos
    def _stability_ms(self, gesture_id: str) -> float:
        g = self.config.get(gesture_id)
        return g.stability_ms if g else 300.0

    def _count_issue(self, reason: RejectReason, gesture_id: str) -> None:
        """Cuenta un rechazo por episodio, no por cada fotograma."""
        key = (reason.value, gesture_id)
        if self._issue != key:
            self.stats.rejected_by_reason[reason.value] += 1
            self._issue = key

    def _handle_knob(self, cls: FrameClassification, hand: str, now: float,
                     emitted: list[GestureEvent]) -> bool:
        """Pellizco sostenido + giro. Devuelve True si el fotograma es de perilla."""
        if not self.config.is_enabled("knob_rotate"):
            return False
        f = cls.features
        # Con medio, anular y meñique estirados es un OK, no un pellizco de perilla.
        three_ext = min(f.extension["middle"], f.extension["ring"], f.extension["pinky"])
        closeness = min(f.pinch_closeness, 1.0 - three_ext)
        k = self.knob.update(closeness, f.index_reach, cls.roll_deg, now)
        if not k.active:
            return False
        if k.started:
            # Era una perilla, no un clic: cancelar el pellizco pendiente.
            self._pending_pinch = None
            self.machine.latch("pinch", now)
            self.classifier.reset_motion()
        self.machine.state = GestureState.CONFIRMED
        if k.ticks:
            self._emit("knob_rotate", 1.0, 0.0, "continuous", hand, now, emitted, value=k.ticks)
        return True

    def _handle_dynamic(self, cls: FrameClassification, hand: str, now: float,
                        emitted: list[GestureEvent]) -> bool:
        d = cls.dynamic
        if d is None:
            return False
        g = self.config.get(d.gesture_id)
        if g is None or not g.enabled:
            return False
        if d.confidence < g.min_confidence:
            self._count_issue(RejectReason.LOW_CONFIDENCE, d.gesture_id)
            return False
        if d.gesture_id == "wave":
            self._pending_swipe = None
            # Si la persona sigue saludando, esos tramos tampoco son desplazamientos.
            self._wave_until = now + self._wave_window_ms
        elif (d.gesture_id in ("swipe_left", "swipe_right") and self.config.is_enabled("wave")
              and cls.openness >= self._wave_min_open):
            return self._hold_open_swipe(cls, d, hand, now)
        if self.cooldown.active(now, d.gesture_id):
            return False
        self._emit_dynamic(d, hand, now, emitted, cls.static.gesture_id or self._last_still_static)
        return True

    def _emit_dynamic(self, d: DynamicDetection, hand: str, now: float,
                      emitted: list[GestureEvent], static_id: Optional[str]) -> None:
        self._emit(d.gesture_id, d.confidence, d.duration_ms, "dynamic", hand, now, emitted)
        self.classifier.reset_motion()
        # La pose con la que se hizo el movimiento no se dispara al detenerse.
        self.machine.latch(static_id, now)
        self.machine.state = GestureState.CONFIRMED

    def _hold_open_swipe(self, cls: FrameClassification, d: DynamicDetection, hand: str,
                         now: float) -> bool:
        """Desplazamiento con mano abierta: esperar para distinguirlo del ondeamiento."""
        self.machine.state = GestureState.CANDIDATE
        if now < self._wave_until:
            return True                      # ondeamiento en curso: no hay desplazamientos
        p = self._pending_swipe
        direction = 1 if d.gesture_id == "swipe_right" else -1
        if p is not None:
            if direction != p.direction:     # volvió en sentido contrario: es un saludo
                self._pending_swipe = None
                self._wave_until = now + self._wave_window_ms
            return True
        if self.cooldown.active(now, d.gesture_id):
            return False
        self._pending_swipe = _PendingSwipe(d, now, hand,
                                            cls.static.gesture_id or self._last_still_static)
        return True

    def _flush_pending_swipe(self, now: float, emitted: list[GestureEvent],
                             force: bool = False) -> None:
        p = self._pending_swipe
        if p is None or (not force and now - p.t_ms < self.swipe_hold_ms):
            return
        self._pending_swipe = None
        self._emit_dynamic(p.detection, p.hand, now, emitted, p.static_id)

    def _handle_static(self, cls: FrameClassification, hand: str, now: float,
                       emitted: list[GestureEvent]) -> None:
        s = cls.static
        seen: Optional[str] = None
        if s.gesture_id is not None:
            if self._static_allowed(s.gesture_id):
                g = self.config.get(s.gesture_id)
                if s.confidence >= g.min_confidence:
                    seen = s.gesture_id
                    self._issue = None
                else:
                    self._count_issue(RejectReason.LOW_CONFIDENCE, s.gesture_id)
        elif s.ambiguous:
            self._count_issue(RejectReason.AMBIGUOUS, "-")
        else:
            self._issue = None

        if seen == "fist" and self._pending_pinch is not None:
            # Entre dos pellizcos la mano pasa por una forma de puño: no es un gesto.
            seen = None
        cooling = self.cooldown.active(now) or (
            seen is not None and self.cooldown.active(now, seen)
        )
        confirmed = self.machine.update(seen, s.confidence, now, cooling,
                                        hold_latch=cls.moving)
        if confirmed is None:
            return
        if confirmed.gesture_id == "pinch" and self.config.is_enabled("double_pinch"):
            self._on_pinch(confirmed.confidence, confirmed.duration_ms, hand, now, emitted)
        elif self.config.is_enabled(confirmed.gesture_id):
            self._emit(confirmed.gesture_id, confirmed.confidence, confirmed.duration_ms,
                       "static", hand, now, emitted)

    def _static_allowed(self, gesture_id: str) -> bool:
        if gesture_id == "pinch":
            return self.config.is_enabled("pinch") or self.config.is_enabled("double_pinch")
        return self.config.is_enabled(gesture_id)

    def _on_pinch(self, conf: float, dur: float, hand: str, now: float,
                  emitted: list[GestureEvent]) -> None:
        p = self._pending_pinch
        if p is not None and now - p.t_ms <= self.double_pinch_window_ms:
            self._pending_pinch = None
            g = self.config.get("double_pinch")
            mean = (p.confidence + conf) / 2
            if mean >= g.min_confidence:
                self._emit("double_pinch", mean, now - p.t_ms + p.duration_ms,
                           "dynamic", hand, now, emitted)
            return
        self._pending_pinch = _PendingPinch(now, conf, dur, hand)

    def _flush_pending_pinch(self, now: float, emitted: list[GestureEvent],
                             force: bool = False) -> None:
        p = self._pending_pinch
        if p is None:
            return
        # El clic se emite al soltar el pellizco (así un giro posterior lo cancela).
        if not force and (now - p.t_ms <= self.double_pinch_window_ms or self.knob.pinching):
            return
        self._pending_pinch = None
        if self.config.is_enabled("pinch"):
            self._emit("pinch", p.confidence, p.duration_ms, "static", p.hand, now, emitted)

    def _emit(self, gesture_id: str, conf: float, dur: float, kind: str, hand: str,
              now: float, emitted: list[GestureEvent], value: float = 0.0) -> None:
        if kind == "continuous":
            event = GestureEvent(gesture_id, float(conf), hand, float(dur), kind,
                                 self._wall(), value=float(value))
            self.stats.by_gesture[gesture_id] += 1
            self.last_event = event
            emitted.append(event)
            self.events.publish(event)
            return
        if gesture_id not in ("pinch", "double_pinch"):
            # Otro gesto confirmado: el pellizco pendiente ya no será doble.
            self._flush_pending_pinch(now, emitted, force=True)
        g = self.config.get(gesture_id)
        self.cooldown.start(gesture_id, now, g.cooldown_ms if g else 800.0)
        event = GestureEvent(
            gesture_id=gesture_id,
            confidence=float(conf),
            hand=hand,
            duration_ms=float(dur),
            kind=kind,
            timestamp=self._wall(),
        )
        self.stats.recognized += 1
        self.stats.by_gesture[gesture_id] += 1
        self.last_event = event
        emitted.append(event)
        self.events.publish(event)

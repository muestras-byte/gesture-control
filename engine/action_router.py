"""ActionRouter: recibe GestureEvent y ejecuta la acción asignada en el perfil.

No sabe cómo se detectó el gesto; solo consume eventos del EventManager.

Mecanismos de seguridad:
- Modo observación (por defecto al iniciar): registra qué haría, sin ejecutar.
- Control armado: las acciones solo se ejecutan tras armar el control
  (palma abierta en los perfiles de fábrica). El puño lo desarma. Se desarma
  solo tras `arm_timeout_s` sin actividad.
- Límite de acciones por segundo.
- Parada de emergencia: pasa a observación, desarma y vacía la cola.
  El FAILSAFE de PyAutoGUI (puntero a una esquina) también la dispara.
- Las acciones se ejecutan en un hilo propio: nunca bloquean la cámara.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from actions.base_action import ActionContext, ActionRegistry, ActionResult, BaseAction, CustomHotkeyAction, NoAction
from actions.browser_actions import browser_actions
from actions.multimedia_actions import multimedia_actions
from actions.presentation_actions import presentation_actions
from actions.windows_actions import is_failsafe_error, windows_actions
from engine.event_manager import GestureEvent
from engine.profile_manager import ProfileManager

log = logging.getLogger(__name__)

MODE_OBSERVE = "observe"
MODE_ACTIVE = "active"


class ControlAction(BaseAction):
    """Armar / desarmar el control. Las ejecuta el propio router."""

    requires_arming = False
    category = "control"

    def __init__(self, action_id: str, name: str) -> None:
        self.action_id = action_id
        self.name = name

    def execute(self, ctx, params):  # pragma: no cover - el router las intercepta
        return ActionResult(True, self.name)


def default_registry() -> ActionRegistry:
    reg = ActionRegistry()
    for action in (
        [NoAction(), CustomHotkeyAction(),
         ControlAction("arm_control", "Activar modo de control"),
         ControlAction("disarm_control", "Cancelar / detener control"),
         ControlAction("toggle_control", "Alternar modo de control"),
         ControlAction("pointer_toggle", "Modo puntero (mover el ratón con la mano)")]
        + windows_actions() + browser_actions() + multimedia_actions() + presentation_actions()
    ):
        reg.register(action)
    return reg


@dataclass(frozen=True)
class ExecutionRecord:
    timestamp: float
    gesture_id: str
    action_id: str
    status: str        # executed | failed | observed | locked | rate_limited | unmapped | disabled | control
    message: str
    profile: str
    mode: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["timestamp"] = round(self.timestamp, 3)
        return d


class ActionRouter:
    def __init__(
        self,
        registry: ActionRegistry,
        profiles: ProfileManager,
        context_factory: Callable[[], ActionContext],
        log_path: Optional[Path] = None,
        require_arming: bool = True,
        arm_timeout_s: float = 15.0,
        max_actions_per_s: float = 4.0,
        threaded: bool = True,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.registry = registry
        self.profiles = profiles
        self._context_factory = context_factory
        self._ctx: Optional[ActionContext] = None
        self.log_path = Path(log_path) if log_path else None
        self.require_arming = require_arming
        self.arm_timeout_s = arm_timeout_s
        self.max_actions_per_s = max_actions_per_s
        self._clock = clock
        self._wall = wall_clock
        self.mode = MODE_OBSERVE
        self._armed_until = float("-inf")
        self._recent: deque[float] = deque()
        self.history: deque[ExecutionRecord] = deque(maxlen=100)
        self._listeners: list[Callable[[ExecutionRecord], None]] = []
        # Modo puntero: la mano mueve el ratón (ver recognition/pointer.py).
        self.pointer_active = False
        self._pointer_listeners: list[Callable[[bool], None]] = []
        self._left_held = False
        self._lock = threading.RLock()
        self._log_lock = threading.Lock()
        self._threaded = threaded
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        if threaded:
            self._worker = threading.Thread(target=self._run, name="action-router", daemon=True)
            self._worker.start()

    # ---------------------------------------------------------------- estado
    @property
    def armed(self) -> bool:
        if not self.require_arming:
            return True
        return self._clock() < self._armed_until

    def arm(self) -> None:
        with self._lock:
            self._armed_until = self._clock() + self.arm_timeout_s

    def disarm(self) -> None:
        with self._lock:
            self._armed_until = float("-inf")

    def set_mode(self, mode: str) -> None:
        if mode not in (MODE_OBSERVE, MODE_ACTIVE):
            raise ValueError(mode)
        with self._lock:
            self.mode = mode
            if mode == MODE_OBSERVE:
                self.disarm()
                self.set_pointer(False, "modo observación")

    def emergency_stop(self, reason: str = "parada de emergencia") -> None:
        with self._lock:
            self.mode = MODE_OBSERVE
            self.disarm()
            while True:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
        self.set_pointer(False, reason)
        log.warning("Acciones detenidas: %s", reason)

    def add_listener(self, callback: Callable[[ExecutionRecord], None]) -> None:
        self._listeners.append(callback)

    def add_pointer_listener(self, callback: Callable[[bool], None]) -> None:
        self._pointer_listeners.append(callback)

    # ---------------------------------------------------------- modo puntero
    def set_pointer(self, active: bool, reason: str = "",
                    event: Optional[GestureEvent] = None) -> None:
        """Activa o desactiva el modo puntero. Al salir suelta el botón si estaba presionado."""
        with self._lock:
            if active == self.pointer_active:
                return
            if not active and self._left_held:
                try:
                    self._context().input.mouse_up("left")
                except Exception:  # noqa: BLE001 - soltar es lo mejor que se puede hacer
                    log.warning("No se pudo soltar el botón del ratón", exc_info=True)
                self._left_held = False
            self.pointer_active = active
            ev = event or GestureEvent("pointer", 1.0, "unknown", 0.0, "control", self._wall())
            msg = "modo puntero activado" if active else "modo puntero desactivado"
            self._record(ev, "pointer_toggle", "control", f"{msg} ({reason})" if reason else msg,
                         self.profiles.active.profile_id)
        for cb in self._pointer_listeners:
            try:
                cb(active)
            except Exception:  # noqa: BLE001
                log.exception("Error notificando el modo puntero")

    def _on_pointer(self, event: GestureEvent) -> None:
        """Mueve el ratón y hace clics. Se ejecuta en el hilo de procesamiento: es
        inmediato (mover el cursor tarda menos de un milisegundo)."""
        with self._lock:
            if not self.pointer_active:
                return
            if self.mode != MODE_ACTIVE:
                self.set_pointer(False, "modo observación")
                return
            d = event.data
            profile = self.profiles.active.profile_id
            try:
                inp = self._context().input
                if d.get("x") is not None:
                    inp.move_to(float(d["x"]), float(d["y"]))
                for name in d.get("events", ()):
                    if name == "left_down":
                        inp.mouse_down("left")
                        self._left_held = True
                    elif name == "left_up":
                        inp.mouse_up("left")
                        if self._left_held:
                            self._record(event, "left_click", "executed",
                                         "clic izquierdo con el puntero", profile)
                        self._left_held = False
                    elif name == "right_click":
                        inp.click_button("right")
                        self._record(event, "right_click", "executed",
                                     "clic derecho con el puntero", profile)
            except Exception as exc:  # noqa: BLE001
                if is_failsafe_error(exc):
                    self.emergency_stop("puntero en una esquina de la pantalla (failsafe)")
                    return
                log.exception("Error moviendo el puntero")
                self._record(event, "pointer_toggle", "failed", f"error del puntero: {exc}", profile)
                self.set_pointer(False, "error")
                return
            if self.require_arming:
                self.arm()
            if d.get("exit"):
                self.set_pointer(False, "puño" if event.hand != "unknown" else "mano fuera de cámara",
                                 event)

    def close(self) -> None:
        if self._worker is not None:
            self._queue.put(None)
            self._worker.join(timeout=2.0)
            self._worker = None

    # -------------------------------------------------------------- eventos
    def on_event(self, event: GestureEvent) -> None:
        """Suscriptor del EventManager. Decide rápido; ejecuta en el hilo propio."""
        if event.kind == "pointer":
            self._on_pointer(event)
            return
        with self._lock:
            profile = self.profiles.active.profile_id
            mapping = self.profiles.mapping_for(event.gesture_id)
            if mapping is None or mapping.action == "none":
                self._record(event, mapping.action if mapping else "-", "unmapped",
                             "sin acción asignada", profile)
                return
            if not mapping.enabled:
                self._record(event, mapping.action, "disabled", "asignación desactivada", profile)
                return
            action = self.registry.get(mapping.action)
            if action is None:
                self._record(event, mapping.action, "failed", "acción desconocida", profile)
                return

            if isinstance(action, ControlAction):
                self._control(event, action, profile)
                return
            if action.continuous != (event.kind == "continuous") and action.action_id != "none":
                self._record(event, action.action_id, "failed",
                             "acción incompatible: las perillas solo van con el gesto de giro",
                             profile)
                return
            if self.mode != MODE_ACTIVE:
                self._record(event, action.action_id, "observed",
                             f"modo observación: ejecutaría «{action.name}»", profile)
                return
            if action.requires_arming and not self.armed:
                self._record(event, action.action_id, "locked",
                             "control desarmado: haz palma abierta para activarlo", profile)
                return
            params = dict(mapping.params)
            if event.kind == "continuous":
                # La perilla envía muchos pasos pequeños: no cuenta para el límite.
                params["value"] = event.value
            else:
                now = self._clock()
                while self._recent and now - self._recent[0] > 1.0:
                    self._recent.popleft()
                if len(self._recent) >= self.max_actions_per_s:
                    self._record(event, action.action_id, "rate_limited",
                                 "demasiadas acciones por segundo", profile)
                    return
                self._recent.append(now)
            if self.require_arming:
                self.arm()  # cada acción válida renueva el armado
            job = (event, action, params, profile)
        if self._threaded:
            self._queue.put(job)
        else:
            self._execute(*job)

    def _control(self, event: GestureEvent, action: BaseAction, profile: str) -> None:
        if action.action_id == "pointer_toggle":
            if self.mode != MODE_ACTIVE:
                self._record(event, action.action_id, "observed",
                             "modo observación: activaría el modo puntero", profile)
            elif self.require_arming and not self.armed:
                self._record(event, action.action_id, "locked",
                             "control desarmado: haz palma abierta para activarlo", profile)
            else:
                self.arm()
                self.set_pointer(not self.pointer_active, "gesto", event)
            return
        if action.action_id == "arm_control" or (
            action.action_id == "toggle_control" and not self.armed
        ):
            self.arm()
            msg = "control armado" if self.mode == MODE_ACTIVE else "control armado (modo observación)"
        else:
            self.disarm()
            while True:  # cancelar lo pendiente
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
            msg = "control desarmado"
        self._record(event, action.action_id, "control", msg, profile)

    # ------------------------------------------------------------- ejecución
    def _run(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                return
            self._execute(*job)

    def _context(self) -> ActionContext:
        if self._ctx is None:
            self._ctx = self._context_factory()
        return self._ctx

    def _execute(self, event: GestureEvent, action: BaseAction, params: dict, profile: str) -> None:
        if self.mode != MODE_ACTIVE:  # se pasó a observación mientras esperaba
            self._record(event, action.action_id, "observed", "cancelada antes de ejecutarse", profile)
            return
        try:
            result = action.run(self._context(), params)
        except Exception as exc:
            if is_failsafe_error(exc):
                self.emergency_stop("puntero en una esquina de la pantalla (failsafe)")
                self._record(event, action.action_id, "failed",
                             "cancelada: puntero en una esquina (failsafe)", profile)
                return
            log.exception("Error ejecutando %s", action.action_id)
            result = ActionResult(False, f"error: {exc}")
        self._record(event, action.action_id, "executed" if result.ok else "failed",
                     result.message, profile)

    def _record(self, event: GestureEvent, action_id: str, status: str, message: str,
                profile: str) -> None:
        rec = ExecutionRecord(self._wall(), event.gesture_id, action_id, status, message,
                              profile, self.mode)
        self.history.append(rec)
        log.info("acción gesto=%s acción=%s estado=%s %s", rec.gesture_id, action_id, status, message)
        if self.log_path is not None:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self._log_lock, open(self.log_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec.to_dict(), ensure_ascii=False) + "\n")
            except OSError:
                log.warning("No se pudo escribir el registro de acciones", exc_info=True)
        for cb in list(self._listeners):
            try:
                cb(rec)
            except Exception:
                log.exception("Error en listener de acciones")


def windows_context() -> ActionContext:
    """Backends reales. Si alguno falla (p. ej. sin audio), la acción lo informa."""
    ctx = ActionContext()
    try:
        from actions.windows_actions import PyAutoGUIInput

        ctx.input = PyAutoGUIInput()
    except Exception:
        log.exception("Teclado/ratón no disponible")
    try:
        from actions.multimedia_actions import PycawVolume

        ctx.volume = PycawVolume()
    except Exception:
        log.exception("Control de volumen no disponible")
    try:
        from actions.multimedia_actions import ScreenBrightness

        ctx.brightness = ScreenBrightness()
    except Exception as exc:
        log.warning("Control de brillo no disponible: %s", exc)
    return ctx

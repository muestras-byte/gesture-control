"""Arranque compartido: registro de eventos y construcción de componentes."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from app.settings import Settings, logs_dir
from perception.camera_manager import CameraManager
from perception.frame_processor import FrameProcessor
from perception.hand_tracker import HandTracker


def setup_logging(level: int = logging.INFO) -> None:
    """Consola + archivos rotativos en %LOCALAPPDATA%\\GestureControl\\logs.

    Solo se registran eventos y métricas; nunca imágenes.
    """
    root = logging.getLogger()
    if root.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root.setLevel(level)

    if sys.stderr is not None:  # en el ejecutable sin consola no hay stderr
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        root.addHandler(console)

    try:
        directory = logs_dir()
        directory.mkdir(parents=True, exist_ok=True)
        app_file = RotatingFileHandler(
            directory / "gesture_control.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        app_file.setFormatter(fmt)
        root.addHandler(app_file)

        perf_file = RotatingFileHandler(
            directory / "performance.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        perf_file.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        perf = logging.getLogger("gesture_control.performance")
        perf.addHandler(perf_file)
    except OSError:
        logging.getLogger(__name__).warning("No se pudo crear la carpeta de logs", exc_info=True)


def build_processor(settings: Settings, **callbacks) -> FrameProcessor:
    cam = settings.camera
    trk = settings.tracking
    camera = CameraManager(
        index=cam.index,
        width=cam.width,
        height=cam.height,
        fps=cam.fps,
        max_consecutive_failures=cam.max_consecutive_failures,
        fourcc=cam.fourcc,
    )
    tracker = HandTracker(
        model_path=trk.model_path,
        num_hands=trk.num_hands,
        min_detection_confidence=trk.min_detection_confidence,
        min_presence_confidence=trk.min_presence_confidence,
        min_tracking_confidence=trk.min_tracking_confidence,
        input_is_mirrored=trk.mirror,
    )
    return FrameProcessor(
        camera,
        tracker,
        mirror=trk.mirror,
        filter_min_cutoff=trk.filter_min_cutoff,
        filter_beta=trk.filter_beta,
        lost_timeout_ms=trk.lost_timeout_ms,
        perf_log_interval_s=settings.perf_log_interval_s,
        **callbacks,
    )


def build_engine(settings: Settings, config=None):
    """Motor de gestos con registro de eventos en logs/gesture_events.jsonl."""
    from app.settings import load_gesture_config
    from engine.event_manager import EventLogWriter, EventManager
    from engine.gesture_engine import GestureEngine

    events = EventManager()
    try:
        events.subscribe(EventLogWriter(logs_dir() / "gesture_events.jsonl"))
    except OSError:
        logging.getLogger(__name__).warning("No se pudo abrir el registro de eventos", exc_info=True)
    log = logging.getLogger("gesture_control.events")
    events.subscribe(
        lambda e: None if e.kind == "pointer" else log.info(
            "gesto=%s conf=%.2f mano=%s dur=%dms", e.gesture_id, e.confidence, e.hand,
            e.duration_ms)
    )
    from recognition.pointer import PointerParams

    ps = settings.pointer
    return GestureEngine(config or load_gesture_config(), events,
                         mirrored=settings.tracking.mirror,
                         pointer_params=PointerParams(region=ps.region, min_cutoff=ps.min_cutoff,
                                                      beta=ps.beta))


def build_router(settings: Settings):
    """ActionRouter con perfiles y registro de ejecuciones en logs/actions.jsonl."""
    from app.settings import PROJECT_ROOT, user_data_dir
    from engine.action_router import ActionRouter, default_registry, windows_context
    from engine.profile_manager import ProfileManager

    profiles = ProfileManager(
        PROJECT_ROOT / "profiles",
        user_data_dir() / "profiles",
        user_data_dir() / "settings.json",
    )
    return ActionRouter(
        default_registry(),
        profiles,
        windows_context,
        log_path=logs_dir() / "actions.jsonl",
        require_arming=settings.app.require_arming,
        arm_timeout_s=settings.app.arm_timeout_s,
    )

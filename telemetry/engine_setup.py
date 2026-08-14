"""
Telemetry engine factory — creates a :class:`CollectionEngine`, registers
the collectors that are available given the current settings, and
optionally starts a background collection loop.

Both the Dash dashboard and the standalone metrics exporter can call
:func:`get_engine` to obtain the singleton engine instance.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from telemetry.collector import CollectionEngine

logger = logging.getLogger(__name__)

# ── Singleton ─────────────────────────────────────────────────────────────

_engine: CollectionEngine | None = None
_lock = threading.Lock()
_bg_thread: threading.Thread | None = None

# Track which collectors were registered and any errors.
_collector_status: dict[str, dict[str, Any]] = {}
_last_collection_time: float = 0.0
_last_collection_duration: float = 0.0
_last_collection_error: str = ""


# ── Public helpers ────────────────────────────────────────────────────────

def get_engine() -> CollectionEngine:
    """Return the singleton :class:`CollectionEngine`, creating it lazily."""
    global _engine
    with _lock:
        if _engine is None:
            _engine = _create_engine()
        return _engine


def get_collector_status() -> dict[str, dict[str, Any]]:
    """Return ``{collector_name: {"registered": bool, "error": str|None}}``."""
    with _lock:
        return dict(_collector_status)


def get_last_collection_info() -> dict[str, Any]:
    """Return timing info about the most recent collection run."""
    return {
        "time": _last_collection_time,
        "duration": _last_collection_duration,
        "error": _last_collection_error,
    }


def run_collection(targets: list[str] | None = None) -> int:
    """Run one collection cycle.  Returns the number of samples collected."""
    global _last_collection_time, _last_collection_duration, _last_collection_error
    engine = get_engine()
    t0 = time.time()
    try:
        samples = engine.collect_all(targets=targets)
        _last_collection_time = time.time()
        _last_collection_duration = _last_collection_time - t0
        _last_collection_error = ""
        return len(samples)
    except Exception as exc:
        _last_collection_time = time.time()
        _last_collection_duration = time.time() - t0
        _last_collection_error = str(exc)
        logger.exception("Telemetry collection failed")
        return 0


def start_background_loop(
    targets: list[str] | None = None,
    interval: float = 60.0,
) -> None:
    """Start a daemon thread that calls :func:`run_collection` periodically."""
    global _bg_thread
    with _lock:
        if _bg_thread is not None and _bg_thread.is_alive():
            return  # already running

    def _loop() -> None:
        while True:
            try:
                run_collection(targets=targets)
            except Exception:
                logger.exception("Telemetry background loop error")
            time.sleep(interval)

    _bg_thread = threading.Thread(target=_loop, daemon=True, name="telemetry-bg")
    _bg_thread.start()
    logger.info("Telemetry background loop started (interval=%ss)", interval)


# ── Private factory ───────────────────────────────────────────────────────

def _create_engine() -> CollectionEngine:
    """Instantiate the engine and register available collectors."""
    engine = CollectionEngine(max_workers=8, timeout=30.0)

    _try_register_idrac(engine)
    _try_register_dcgm(engine)
    _try_register_omnia(engine)
    _try_register_slurm_job(engine)
    _try_register_infiniband(engine)
    _try_register_sfm(engine)
    _try_register_ome(engine)
    _try_register_powerscale(engine)

    registered = [c.name for c in engine.collectors]
    logger.info(
        "Telemetry engine ready — %d collector(s): %s",
        len(registered),
        ", ".join(registered) or "(none)",
    )
    return engine


# ── Per-collector registration helpers ────────────────────────────────────

def _try_register_idrac(engine: CollectionEngine) -> None:
    name = "iDRAC"
    try:
        from settings import IDRAC_PASS, IDRAC_USER
        if not IDRAC_PASS:
            _collector_status[name] = {"registered": False, "error": "IDRAC_PASS not set"}
            return
        from telemetry.collectors.idrac import IdracCollector
        engine.register(IdracCollector(user=IDRAC_USER, password=IDRAC_PASS))
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_dcgm(engine: CollectionEngine) -> None:
    name = "DCGM"
    try:
        from telemetry.collectors.dcgm import DcgmCollector
        engine.register(DcgmCollector())
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_omnia(engine: CollectionEngine) -> None:
    name = "Omnia"
    try:
        from telemetry.collectors.omnia import OmniaCollector
        engine.register(OmniaCollector())
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_slurm_job(engine: CollectionEngine) -> None:
    name = "Slurm Jobs"
    try:
        from telemetry.collectors.omnia import SlurmJobCollector
        engine.register(SlurmJobCollector())
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_infiniband(engine: CollectionEngine) -> None:
    name = "InfiniBand"
    try:
        from telemetry.collectors.infiniband import InfiniBandCollector
        engine.register(InfiniBandCollector())
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_sfm(engine: CollectionEngine) -> None:
    name = "SFM"
    try:
        url = _get_env("HPC_SFM_URL", "")
        if not url:
            _collector_status[name] = {"registered": False, "error": "HPC_SFM_URL not set"}
            return
        from telemetry.collectors.sfm import SfmCollector
        engine.register(SfmCollector(base_url=url))
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_ome(engine: CollectionEngine) -> None:
    name = "OME"
    try:
        url = _get_env("HPC_OME_URL", "")
        if not url:
            _collector_status[name] = {"registered": False, "error": "HPC_OME_URL not set"}
            return
        from telemetry.collectors.ome import OmeCollector
        engine.register(OmeCollector(base_url=url))
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _try_register_powerscale(engine: CollectionEngine) -> None:
    name = "PowerScale"
    try:
        url = _get_env("HPC_POWERSCALE_URL", "")
        if not url:
            _collector_status[name] = {"registered": False, "error": "HPC_POWERSCALE_URL not set"}
            return
        from telemetry.collectors.powerscale import PowerScaleCollector
        engine.register(PowerScaleCollector(base_url=url))
        _collector_status[name] = {"registered": True, "error": None}
    except Exception as exc:
        _collector_status[name] = {"registered": False, "error": str(exc)}
        logger.debug("Telemetry: %s collector skipped: %s", name, exc)


def _get_env(key: str, default: str = "") -> str:
    import os
    return os.environ.get(key, default)

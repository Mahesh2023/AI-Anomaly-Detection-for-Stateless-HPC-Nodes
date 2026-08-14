"""
Shared background-job state dictionaries and threading locks.
Every module that spawns background threads imports from here.

Each job is represented by a :class:`BackgroundJobState` instance that
wraps the old ``dict + Lock`` pattern with a thread-safe, dict-compatible
API.  **No callback files need to change** — the class supports:

    state.stress_state["status"]          # dict-like read
    state.stress_state["status"] = "run"  # dict-like write
    state.stress_state.get("k", d)        # dict .get()
    state.stress_state.update({...})      # bulk update
    with state.stress_lock:               # explicit lock
        ...

For new code, prefer the richer helpers:

    with state.stress_state.transition("running", "done"):
        ...                               # auto sets status on enter/exit

    state.stress_state.is_stale(seconds=120)
"""

from __future__ import annotations

import enum
import threading
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator


# ---------------------------------------------------------------------------
# Status enum
# ---------------------------------------------------------------------------
class Status(enum.Enum):
    """Canonical status values for background jobs."""
    IDLE    = "idle"
    RUNNING = "running"
    DONE    = "done"
    ERROR   = "error"


# ---------------------------------------------------------------------------
# BackgroundJobState
# ---------------------------------------------------------------------------
class BackgroundJobState:
    """Thread-safe, dict-compatible state container for a background job.

    Parameters
    ----------
    initial : dict
        The initial key/value pairs (same shape you used before).

    Backward-compat guarantee
    -------------------------
    * ``__getitem__`` / ``__setitem__`` / ``__contains__`` / ``get`` /
      ``update`` behave exactly like the underlying dict **but acquire
      the internal lock automatically**, so quick one-liners are safe
      without an external ``with lock:`` block.
    * A ``lock`` property exposes the internal :class:`threading.Lock`
      so that existing ``with state.xxx_lock:`` blocks keep working.
    """

    # ---- construction -----------------------------------------------------
    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        # RLock (reentrant) is essential: existing code does
        #     with state.xxx_lock:
        #         state.xxx_state["key"]   # __getitem__ also acquires _lock
        # A plain Lock would deadlock; RLock allows the same thread to
        # re-acquire safely.
        self._lock = threading.RLock()
        self._data: dict[str, Any] = dict(initial) if initial else {}
        self._updated_at: float = time.monotonic()

    # ---- lock property (backward compat: ``with state.xxx_lock:``) --------
    @property
    def lock(self) -> threading.RLock:
        """Return the internal lock so callers can do ``with obj.lock:``."""
        return self._lock

    # ---- dict-like interface (each call is individually thread-safe) ------
    def __getitem__(self, key: str) -> Any:
        with self._lock:
            return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value
            self._updated_at = time.monotonic()

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._data

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def update(self, mapping: dict[str, Any] = None, **kwargs: Any) -> None:
        """Atomically update multiple keys."""
        with self._lock:
            if mapping:
                self._data.update(mapping)
            if kwargs:
                self._data.update(kwargs)
            self._updated_at = time.monotonic()

    def items(self):
        with self._lock:
            return list(self._data.items())

    def keys(self):
        with self._lock:
            return list(self._data.keys())

    def values(self):
        with self._lock:
            return list(self._data.values())

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            return iter(list(self._data.keys()))

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    # ---- snapshot (useful for reading multiple keys atomically) -----------
    def snapshot(self) -> dict[str, Any]:
        """Return a shallow copy of the full state dict."""
        with self._lock:
            return dict(self._data)

    def copy(self) -> dict[str, Any]:
        """Alias for :meth:`snapshot` — backward-compat with dict.copy().

        Many existing callbacks call ``state.xxx_state.copy()`` under a
        lock.  Without this method they raise ``AttributeError``, which
        ``suppress_callback_exceptions=True`` silently swallows, making
        every polling callback for BMC, Stress, IB, and Benchmarking
        tabs appear frozen.
        """
        return self.snapshot()

    # ---- thread-safe get / set helpers ------------------------------------
    def get_status(self) -> str:
        """Shorthand for ``state["status"]`` (returns the raw string)."""
        return self["status"]

    def set_status(self, value: str) -> None:
        """Shorthand for ``state["status"] = value``."""
        self["status"] = value

    # ---- staleness detection ----------------------------------------------
    def is_stale(self, seconds: float = 120) -> bool:
        """Return *True* if the state has not been updated for *seconds*."""
        with self._lock:
            return (time.monotonic() - self._updated_at) > seconds

    @property
    def updated_at(self) -> float:
        """Monotonic timestamp of the last mutation."""
        with self._lock:
            return self._updated_at

    # ---- context manager for status transitions ---------------------------
    def transition(self, running_status: str = "running",
                   done_status: str = "done",
                   error_status: str = "error",
                   message_key: str = "message",
                   running_message: str = ""):
        """Return a context manager that sets status on enter and exit.

        Usage::

            with state.stress_state.transition("running", "done"):
                do_work()
            # status is now "done" (or "error" if an exception escaped)
        """
        return _StatusTransition(self, running_status, done_status,
                                 error_status, message_key, running_message)

    # ---- Lock protocol (so the object itself can be used in `with`) -------
    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        """Acquire the internal lock (makes the object usable as a lock)."""
        return self._lock.acquire(blocking=blocking, timeout=timeout)

    def release(self) -> None:
        """Release the internal lock."""
        self._lock.release()

    def __enter__(self):
        self._lock.acquire()
        return self

    def __exit__(self, *exc_info):
        self._lock.release()

    # ---- repr -------------------------------------------------------------
    def __repr__(self) -> str:
        with self._lock:
            return f"BackgroundJobState({self._data!r})"


# ---------------------------------------------------------------------------
# Transition context-manager helper
# ---------------------------------------------------------------------------
class _StatusTransition:
    """Used by :meth:`BackgroundJobState.transition`."""

    def __init__(self, state: BackgroundJobState,
                 running: str, done: str, error: str,
                 message_key: str, running_message: str) -> None:
        self._state = state
        self._running = running
        self._done = done
        self._error = error
        self._msg_key = message_key
        self._running_msg = running_message

    def __enter__(self):
        with self._state._lock:
            self._state._data["status"] = self._running
            if self._running_msg and self._msg_key in self._state._data:
                self._state._data[self._msg_key] = self._running_msg
            self._state._updated_at = time.monotonic()
        return self._state

    def __exit__(self, exc_type, exc_val, exc_tb):
        with self._state._lock:
            if exc_type is not None:
                self._state._data["status"] = self._error
                if self._msg_key in self._state._data:
                    self._state._data[self._msg_key] = f"Error: {exc_val}"
            else:
                self._state._data["status"] = self._done
            self._state._updated_at = time.monotonic()
        return False  # do not suppress exceptions


# ===================================================================
# Job state instances — drop-in replacements for the old dict+Lock
# ===================================================================

# -- Stress test --
stress_state = BackgroundJobState(
    {"status": "idle", "message": "", "job_id": None}
)
stress_lock = stress_state.lock

# -- AI predictions --
prediction_state = BackgroundJobState(
    {"status": "idle", "message": ""}
)
prediction_lock = prediction_state.lock

# -- IB perftest --
perftest_state = BackgroundJobState(
    {"status": "idle", "job_id": None, "error": None}
)
perftest_lock = perftest_state.lock

# -- Health check --
health_state = BackgroundJobState(
    {"status": "idle", "error": None}
)
health_lock = health_state.lock

# -- BMC inventory --
bmc_state = BackgroundJobState(
    {"status": "idle", "message": ""}
)
bmc_lock = bmc_state.lock

# -- Pre-install checklist --
checklist_state = BackgroundJobState(
    {"status": "idle", "results": None, "error": None}
)
checklist_lock = checklist_state.lock

# -- IB fabric validation --
ib_validation_state = BackgroundJobState(
    {"status": "idle", "results": None, "error": None}
)
ib_validation_lock = ib_validation_state.lock

# -- STREAM benchmark --
stream_state = BackgroundJobState(
    {"status": "idle", "job_id": None, "results": None, "error": None}
)
stream_lock = stream_state.lock

# -- HPL benchmark --
hpl_state = BackgroundJobState(
    {"status": "idle", "job_id": None, "results": None, "error": None}
)
hpl_lock = hpl_state.lock

# -- FIO storage I/O benchmark --
fio_state = BackgroundJobState(
    {"status": "idle", "job_id": None, "results": None, "error": None}
)
fio_lock = fio_state.lock

# -- NVIDIA container benchmarks --
nvidia_state = BackgroundJobState({
    "hpl_status": None, "hpl_result": None, "hpl_error": None,
    "stream_status": None, "stream_result": None, "stream_error": None,
    "hpcg_status": None, "hpcg_result": None, "hpcg_error": None,
    "hplmxp_status": None, "hplmxp_result": None, "hplmxp_error": None,
    "osu_status": None, "osu_result": None, "osu_error": None,
    "nccl_status": None, "nccl_result": None, "nccl_error": None,
    "cpu_hpl_status": None, "cpu_hpl_result": None, "cpu_hpl_error": None,
    "sanity_status": None, "sanity_result": None, "sanity_error": None,
    # Enhanced tracking — start time, traceback, cancel flag, GPU metrics
    "hpl_started_at": None, "stream_started_at": None,
    "hpcg_started_at": None, "hplmxp_started_at": None,
    "osu_started_at": None, "nccl_started_at": None,
    "cpu_hpl_started_at": None, "sanity_started_at": None,
    "hpl_traceback": None, "stream_traceback": None,
    "hpcg_traceback": None, "hplmxp_traceback": None,
    "osu_traceback": None, "nccl_traceback": None,
    "cpu_hpl_traceback": None, "sanity_traceback": None,
    "hpl_cancel": False, "stream_cancel": False,
    "hpcg_cancel": False, "hplmxp_cancel": False,
    "osu_cancel": False, "nccl_cancel": False,
    "cpu_hpl_cancel": False, "sanity_cancel": False,
    # Live GPU metrics (updated during active benchmarks)
    "gpu_utilization": None,   # list[int] per GPU, e.g. [95, 92, 88, 91]
    "gpu_memory_used": None,   # list[int] MiB per GPU
    "gpu_memory_total": None,  # list[int] MiB per GPU
})
nvidia_lock = nvidia_state.lock

# -- Max Power Stress Test --
maxpower_state = BackgroundJobState({
    "status": "idle", "message": "", "job_id": None,
    "progress_pct": 0, "elapsed_sec": 0, "duration_sec": 0,
})
maxpower_lock = maxpower_state.lock

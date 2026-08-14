"""Graceful shutdown handler.

Inspired by Kubernetes SIGTERM handling / AWS ECS task stopping.
Ensures clean resource cleanup on application exit.
"""
from __future__ import annotations

import atexit
import logging
import signal
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)

ShutdownCallback = Callable[[], None]


class ShutdownHandler:
    """Manages graceful shutdown callbacks."""

    def __init__(self) -> None:
        self._callbacks: list[tuple[str, ShutdownCallback]] = []
        self._lock = threading.Lock()
        self._shutting_down = False

    def register(self, name: str, callback: ShutdownCallback) -> None:
        """Register a shutdown callback."""
        with self._lock:
            self._callbacks.append((name, callback))
            logger.debug("Registered shutdown callback: %s", name)

    def shutdown(self) -> None:
        """Execute all shutdown callbacks in reverse order."""
        with self._lock:
            if self._shutting_down:
                return
            self._shutting_down = True
            callbacks = list(reversed(self._callbacks))

        logger.info("Starting graceful shutdown (%d callbacks)", len(callbacks))
        for name, cb in callbacks:
            try:
                cb()
                logger.info("Shutdown callback '%s' completed", name)
            except Exception:
                logger.exception("Shutdown callback '%s' failed", name)

    @property
    def is_shutting_down(self) -> bool:
        return self._shutting_down

    def clear(self) -> None:
        """Clear all callbacks (for testing)."""
        with self._lock:
            self._callbacks.clear()
            self._shutting_down = False


# Global handler
handler = ShutdownHandler()


def register_signals() -> None:
    """Register signal handlers for graceful shutdown."""
    def _signal_handler(signum: int, frame: Any) -> None:
        sig_name = signal.Signals(signum).name
        logger.info("Received %s, initiating shutdown", sig_name)
        handler.shutdown()

    try:
        signal.signal(signal.SIGTERM, _signal_handler)
        signal.signal(signal.SIGINT, _signal_handler)
    except (OSError, ValueError):
        # Can't set signal handlers in non-main thread
        pass

    atexit.register(handler.shutdown)

"""
data/cache.py — Simple TTL cache for expensive data loading operations.

Tracks hit/miss/eviction statistics and integrates with the
``utils.metrics`` counters (``cache_hits_total``, ``cache_misses_total``).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any, NamedTuple, TypeVar

logger = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., Any])

_cache: dict[str, dict[str, Any]] = {}
_lock: threading.Lock = threading.Lock()

# ── Cache statistics ─────────────────────────────────────────────────────

_stats_lock = threading.Lock()
_hits: int = 0
_misses: int = 0
_evictions: int = 0


class CacheInfo(NamedTuple):
    """Snapshot of cache statistics (modelled after functools.lru_cache)."""

    hits: int
    misses: int
    evictions: int
    current_size: int


def _record_hit() -> None:
    """Record a cache hit in both local stats and global metrics."""
    global _hits
    with _stats_lock:
        _hits += 1
    try:
        from utils.metrics import cache_hits
        cache_hits.inc()
    except Exception:  # pragma: no cover – metrics may not be available in tests
        pass


def _record_miss() -> None:
    """Record a cache miss in both local stats and global metrics."""
    global _misses
    with _stats_lock:
        _misses += 1
    try:
        from utils.metrics import cache_misses
        cache_misses.inc()
    except Exception:  # pragma: no cover
        pass


def _record_eviction() -> None:
    """Record an eviction (TTL expiry that caused removal)."""
    global _evictions
    with _stats_lock:
        _evictions += 1


def cache_info() -> CacheInfo:
    """Return a snapshot of cache statistics.

    Similar to ``functools.lru_cache.cache_info()``.
    """
    with _stats_lock:
        with _lock:
            size = len(_cache)
        return CacheInfo(hits=_hits, misses=_misses, evictions=_evictions, current_size=size)


def reset_stats() -> None:
    """Reset all statistics counters (useful for tests)."""
    global _hits, _misses, _evictions
    with _stats_lock:
        _hits = 0
        _misses = 0
        _evictions = 0


# ── TTL cache decorator ─────────────────────────────────────────────────


def cached(key: str, ttl_seconds: int = 30) -> Callable[[_F], _F]:
    """Decorator that caches function results with a TTL.

    Usage::

        @cached("cluster_status", ttl_seconds=15)
        def get_full_cluster_status():
            ...
    """
    def decorator(func: _F) -> _F:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with _lock:
                entry = _cache.get(key)
                if entry and (time.monotonic() - entry["time"]) < ttl_seconds:
                    logger.debug("Cache hit for %s (age: %.1fs)", key, time.monotonic() - entry["time"])
                    _record_hit()
                    return entry["value"]

                # Expired entry counts as an eviction
                if entry is not None:
                    _record_eviction()
                    del _cache[key]

            # Cache miss — call the underlying function
            _record_miss()
            result = func(*args, **kwargs)

            with _lock:
                _cache[key] = {"value": result, "time": time.monotonic()}

            return result

        wrapper.__wrapped__ = func  # type: ignore[attr-defined]
        wrapper.cache_clear = lambda: _cache.pop(key, None)  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]
    return decorator


def clear_all() -> None:
    """Clear all cached entries."""
    with _lock:
        _cache.clear()

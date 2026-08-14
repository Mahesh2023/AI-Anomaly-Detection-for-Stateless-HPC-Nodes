"""Lightweight in-process metrics collector.

Inspired by Prometheus client_python / StatsD / CloudWatch patterns.
Provides counters, gauges, and histograms for monitoring dashboard health.
Thread-safe and zero-dependency.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)


class Counter:
    """Monotonically increasing counter."""

    def __init__(self, name: str, description: str = "") -> None:
        self.name = name
        self.description = description
        self._value: float = 0.0
        self._lock = threading.Lock()

    def inc(self, amount: float = 1.0) -> None:
        if amount < 0:
            raise ValueError("Counter can only be incremented")
        with self._lock:
            self._value += amount

    @property
    def value(self) -> float:
        with self._lock:
            return self._value

    def reset(self) -> None:
        with self._lock:
            self._value = 0.0


class Gauge:
    """Value that can go up and down."""

    def __init__(self, name: str, description: str = "") -> None:
        self.name = name
        self.description = description
        self._value: float = 0.0
        self._lock = threading.Lock()

    def set(self, value: float) -> None:
        with self._lock:
            self._value = value

    def inc(self, amount: float = 1.0) -> None:
        with self._lock:
            self._value += amount

    def dec(self, amount: float = 1.0) -> None:
        with self._lock:
            self._value -= amount

    @property
    def value(self) -> float:
        with self._lock:
            return self._value

    def reset(self) -> None:
        with self._lock:
            self._value = 0.0


class Histogram:
    """Tracks distribution of values (count, sum, min, max, buckets)."""

    DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, float("inf"))

    def __init__(
        self,
        name: str,
        description: str = "",
        buckets: tuple[float, ...] | None = None,
    ) -> None:
        self.name = name
        self.description = description
        self._buckets = buckets or self.DEFAULT_BUCKETS
        self._bucket_counts: dict[float, int] = {b: 0 for b in self._buckets}
        self._count = 0
        self._sum = 0.0
        self._min = float("inf")
        self._max = float("-inf")
        self._lock = threading.Lock()

    def observe(self, value: float) -> None:
        with self._lock:
            self._count += 1
            self._sum += value
            if value < self._min:
                self._min = value
            if value > self._max:
                self._max = value
            for bucket in self._buckets:
                if value <= bucket:
                    self._bucket_counts[bucket] += 1

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    @property
    def sum(self) -> float:
        with self._lock:
            return self._sum

    @property
    def avg(self) -> float:
        with self._lock:
            return self._sum / self._count if self._count > 0 else 0.0

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "name": self.name,
                "count": self._count,
                "sum": round(self._sum, 6),
                "avg": round(self._sum / self._count, 6) if self._count else 0.0,
                "min": self._min if self._count else 0.0,
                "max": self._max if self._count else 0.0,
                "buckets": dict(self._bucket_counts),
            }

    def reset(self) -> None:
        with self._lock:
            self._count = 0
            self._sum = 0.0
            self._min = float("inf")
            self._max = float("-inf")
            self._bucket_counts = {b: 0 for b in self._buckets}


class MetricsRegistry:
    """Central registry for all metrics."""

    def __init__(self) -> None:
        self._counters: dict[str, Counter] = {}
        self._gauges: dict[str, Gauge] = {}
        self._histograms: dict[str, Histogram] = {}
        self._lock = threading.Lock()

    def counter(self, name: str, description: str = "") -> Counter:
        with self._lock:
            if name not in self._counters:
                self._counters[name] = Counter(name, description)
            return self._counters[name]

    def gauge(self, name: str, description: str = "") -> Gauge:
        with self._lock:
            if name not in self._gauges:
                self._gauges[name] = Gauge(name, description)
            return self._gauges[name]

    def histogram(self, name: str, description: str = "", **kwargs: Any) -> Histogram:
        with self._lock:
            if name not in self._histograms:
                self._histograms[name] = Histogram(name, description, **kwargs)
            return self._histograms[name]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "counters": {n: c.value for n, c in self._counters.items()},
                "gauges": {n: g.value for n, g in self._gauges.items()},
                "histograms": {n: h.snapshot() for n, h in self._histograms.items()},
            }

    def reset_all(self) -> None:
        with self._lock:
            for c in self._counters.values():
                c.reset()
            for g in self._gauges.values():
                g.reset()
            for h in self._histograms.values():
                h.reset()


# Global default registry
registry = MetricsRegistry()

# Pre-defined application metrics
ssh_commands_total = registry.counter("ssh_commands_total", "Total SSH commands executed")
ssh_failures_total = registry.counter("ssh_failures_total", "Total SSH command failures")
ssh_latency = registry.histogram("ssh_latency_seconds", "SSH command latency")
api_requests_total = registry.counter("api_requests_total", "Total API requests")
api_errors_total = registry.counter("api_errors_total", "Total API errors")
api_latency = registry.histogram("api_latency_seconds", "API request latency")
benchmark_runs_total = registry.counter("benchmark_runs_total", "Total benchmark runs started")
benchmark_failures_total = registry.counter("benchmark_failures_total", "Total benchmark failures")
data_fetch_latency = registry.histogram("data_fetch_latency_seconds", "Data layer fetch latency")
active_callbacks = registry.gauge("active_callbacks", "Number of currently executing callbacks")
cache_hits = registry.counter("cache_hits_total", "Cache hits")
cache_misses = registry.counter("cache_misses_total", "Cache misses")

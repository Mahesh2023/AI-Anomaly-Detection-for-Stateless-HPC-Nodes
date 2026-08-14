"""
Base collector interface and collection engine.

All concrete telemetry collectors subclass :class:`BaseCollector` and
implement :meth:`collect`.  The :class:`CollectionEngine` orchestrates
parallel collection from all registered collectors.
"""
from __future__ import annotations

import abc
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from telemetry.registry import Collector, MetricDef

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Metric sample (one timestamped observation)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MetricSample:
    """Single metric observation ready for Prometheus export."""

    metric: MetricDef
    value: float
    labels: dict[str, str] = field(default_factory=dict)
    timestamp: float = 0.0  # epoch; 0 → use scrape time


# ---------------------------------------------------------------------------
# BaseCollector ABC
# ---------------------------------------------------------------------------

class BaseCollector(abc.ABC):
    """Abstract base for all telemetry collectors."""

    @property
    @abc.abstractmethod
    def collector_type(self) -> Collector:
        """The :class:`Collector` enum this implementation handles."""

    @property
    def name(self) -> str:
        """Human-readable collector name."""
        return self.collector_type.value

    @abc.abstractmethod
    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        """Collect metrics from *target* (e.g. BMC IP, hostname).

        Must return a list of :class:`MetricSample` instances — one per
        observation.  May return an empty list on error.
        """

    def is_available(self) -> bool:  # noqa: PLR6301
        """Return True if this collector can run (dependencies OK)."""
        return True


# ---------------------------------------------------------------------------
# CollectionEngine — orchestrates multiple collectors
# ---------------------------------------------------------------------------

class CollectionEngine:
    """Run multiple collectors in parallel across a set of targets.

    Usage::

        engine = CollectionEngine()
        engine.register(IdracCollector(...))
        engine.register(DcgmCollector(...))
        samples = engine.collect_all(targets=["10.0.0.1", "10.0.0.2"])
    """

    def __init__(self, max_workers: int = 8, timeout: float = 60.0) -> None:
        self._collectors: list[BaseCollector] = []
        self._max_workers = max_workers
        self._timeout = timeout
        self._lock = threading.Lock()
        self._last_samples: list[MetricSample] = []

    # -- registration -------------------------------------------------------

    def register(self, collector: BaseCollector) -> None:
        """Register a collector."""
        with self._lock:
            self._collectors.append(collector)

    @property
    def collectors(self) -> list[BaseCollector]:
        with self._lock:
            return list(self._collectors)

    # -- collection ---------------------------------------------------------

    def collect_all(
        self,
        targets: list[str] | None = None,
        collector_kwargs: dict[str, Any] | None = None,
    ) -> list[MetricSample]:
        """Run every registered collector against every target in parallel.

        Returns a flat list of :class:`MetricSample`.
        """
        targets = targets or []
        kwargs = collector_kwargs or {}
        samples: list[MetricSample] = []
        ts = time.time()

        tasks: list[tuple[BaseCollector, str]] = []
        for coll in self.collectors:
            if not coll.is_available():
                log.debug("Collector %s unavailable — skipped", coll.name)
                continue
            if targets:
                for t in targets:
                    tasks.append((coll, t))
            else:
                # collectors that don't need a target (e.g. Slurm workload)
                tasks.append((coll, ""))

        if not tasks:
            return samples

        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            futures = {
                pool.submit(self._safe_collect, coll, target, kwargs, ts): (coll, target)
                for coll, target in tasks
            }
            for fut in as_completed(futures, timeout=self._timeout):
                coll, target = futures[fut]
                try:
                    result = fut.result()
                    samples.extend(result)
                except Exception:
                    log.exception(
                        "Collector %s failed for target %s", coll.name, target,
                    )

        with self._lock:
            self._last_samples = samples
        return samples

    @property
    def last_samples(self) -> list[MetricSample]:
        """Return the most recent collection result."""
        with self._lock:
            return list(self._last_samples)

    # -- internals ----------------------------------------------------------

    @staticmethod
    def _safe_collect(
        coll: BaseCollector,
        target: str,
        kwargs: dict[str, Any],
        ts: float,
    ) -> list[MetricSample]:
        """Wrap collect() with timestamp injection."""
        try:
            results = coll.collect(target, **kwargs)
            # stamp any sample missing a timestamp
            out: list[MetricSample] = []
            for s in results:
                if s.timestamp == 0.0:
                    s = MetricSample(
                        metric=s.metric,
                        value=s.value,
                        labels=s.labels,
                        timestamp=ts,
                    )
                out.append(s)
            return out
        except Exception:
            log.exception("Collector %s raised for %s", coll.name, target)
            return []

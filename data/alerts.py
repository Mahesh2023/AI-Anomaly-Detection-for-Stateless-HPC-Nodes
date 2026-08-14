"""
data/alerts.py — Threshold-based alerting engine.

Provides an in-memory alert store and cluster/benchmark health checkers
that generate alerts when metrics exceed configured thresholds.
"""

from __future__ import annotations

import enum
import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────
# Alert model
# ─────────────────────────────────────────────────────────────────────────

class AlertLevel(enum.Enum):
    """Severity levels for generated alerts."""
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class Alert:
    """Single alert record."""
    id: str
    level: AlertLevel
    source: str
    message: str
    timestamp: str
    node: str | None = None
    acknowledged: bool = False


# ─────────────────────────────────────────────────────────────────────────
# Thread-safe alert store
# ─────────────────────────────────────────────────────────────────────────

class AlertStore:
    """In-memory, thread-safe alert storage.

    All public methods acquire an ``RLock`` so the store is safe to use
    from Dash callbacks (which may run on different threads).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._alerts: list[Alert] = []

    # ── mutations ─────────────────────────────────────────────────────

    def add(
        self,
        level: AlertLevel,
        source: str,
        message: str,
        node: str | None = None,
    ) -> Alert:
        """Create and store a new alert, returning it."""
        alert = Alert(
            id=uuid.uuid4().hex[:12],
            level=level,
            source=source,
            message=message,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            node=node,
            acknowledged=False,
        )
        with self._lock:
            self._alerts.append(alert)
        return alert

    def acknowledge(self, alert_id: str) -> bool:
        """Mark an alert as acknowledged.  Returns True if found."""
        with self._lock:
            for alert in self._alerts:
                if alert.id == alert_id:
                    alert.acknowledged = True
                    return True
        return False

    def clear_all(self) -> int:
        """Remove every alert.  Returns the count that was removed."""
        with self._lock:
            count = len(self._alerts)
            self._alerts.clear()
            return count

    # ── queries ───────────────────────────────────────────────────────

    def get_active(self) -> list[Alert]:
        """Return unacknowledged alerts (newest first)."""
        with self._lock:
            return [a for a in reversed(self._alerts) if not a.acknowledged]

    def get_all(self, limit: int = 100) -> list[Alert]:
        """Return all alerts newest-first, capped at *limit*."""
        with self._lock:
            return list(reversed(self._alerts))[:limit]

    def count_by_level(self) -> dict[str, int]:
        """Return ``{"CRITICAL": n, "WARNING": n, "INFO": n}``."""
        with self._lock:
            counts: dict[str, int] = {lvl.value: 0 for lvl in AlertLevel}
            for alert in self._alerts:
                if not alert.acknowledged:
                    counts[alert.level.value] += 1
            return counts


# Module-level singleton
alert_store = AlertStore()


# ─────────────────────────────────────────────────────────────────────────
# Cluster health checker
# ─────────────────────────────────────────────────────────────────────────

def check_cluster_alerts(cluster_status: dict[str, Any] | None) -> list[Alert]:
    """Examine *cluster_status* and generate threshold-based alerts.

    Expected shape (from ``data.cluster.get_full_cluster_status()``)::

        {"job": {...}, "nodes": {"node01": {flags, state, basic, cpu, memory, ...}, ...}}

    Returns the list of newly created alerts.
    """
    if not cluster_status:
        return []

    nodes = cluster_status.get("nodes") or {}
    new_alerts: list[Alert] = []

    for name, info in nodes.items():
        flags = info.get("flags") or []
        basic = info.get("basic") or {}
        cpu = info.get("cpu") or {}
        memory = info.get("memory") or {}

        # CRITICAL: GPU error flag
        if "gpu_error" in flags:
            new_alerts.append(alert_store.add(
                AlertLevel.CRITICAL, "cluster",
                f"GPU error detected on {name}", node=name,
            ))

        # CRITICAL: scheduler / slurmd not active
        # Check generic scheduler_active first, fall back to slurmd_active
        sched = basic.get("scheduler_active", "")
        slurmd = basic.get("slurmd_active", "active")
        sched_status = sched or slurmd
        if sched_status not in ("active", "unknown", ""):
            new_alerts.append(alert_store.add(
                AlertLevel.CRITICAL, "cluster",
                f"Scheduler service (slurmd) is {sched_status} on {name}", node=name,
            ))

        # WARNING: network link down
        if "net_link_down" in flags:
            new_alerts.append(alert_store.add(
                AlertLevel.WARNING, "cluster",
                f"Network link down on {name}", node=name,
            ))

        # WARNING: load average > 90 % of CPU count
        try:
            loadavg_str = basic.get("loadavg", "")
            load_1m = float(loadavg_str.split()[0]) if loadavg_str else 0.0
            cpu_count = int(cpu.get("cpus", 0))
            if cpu_count > 0 and load_1m > 0.9 * cpu_count:
                new_alerts.append(alert_store.add(
                    AlertLevel.WARNING, "cluster",
                    f"High load on {name}: {load_1m:.1f} (CPUs: {cpu_count})",
                    node=name,
                ))
        except (ValueError, IndexError):
            pass

        # WARNING: memory usage > 90 %
        try:
            mem_total = float(memory.get("total_gb", 0))
            mem_avail = float(memory.get("available_gb", 0))
            if mem_total > 0:
                usage_pct = (mem_total - mem_avail) / mem_total * 100
                if usage_pct > 90:
                    new_alerts.append(alert_store.add(
                        AlertLevel.WARNING, "cluster",
                        f"Memory usage {usage_pct:.0f}% on {name}",
                        node=name,
                    ))
        except (ValueError, TypeError):
            pass

        # INFO: NTP offset high
        if "ntp_offset_high" in flags:
            new_alerts.append(alert_store.add(
                AlertLevel.INFO, "cluster",
                f"NTP offset high on {name}", node=name,
            ))

    return new_alerts


# ─────────────────────────────────────────────────────────────────────────
# Benchmark alert checker
# ─────────────────────────────────────────────────────────────────────────

def check_benchmark_alerts(
    benchmark_type: str,
    results: list[dict[str, Any]],
) -> list[Alert]:
    """Generate alerts for benchmark results that deviate from baselines.

    *results* should be the list returned by one of the
    ``data.baselines.check_*_results`` helpers — each entry has
    ``node``, ``metric``, ``value``, ``threshold``, ``status``, etc.
    """
    new_alerts: list[Alert] = []
    for r in results:
        if r.get("status") == "FAIL":
            new_alerts.append(alert_store.add(
                AlertLevel.WARNING,
                f"benchmark:{benchmark_type}",
                (
                    f"{r.get('metric', '?')} = {r.get('value', '?')} "
                    f"(expected {r.get('threshold', '?')}) on {r.get('node', '?')}"
                ),
                node=r.get("node"),
            ))
    return new_alerts

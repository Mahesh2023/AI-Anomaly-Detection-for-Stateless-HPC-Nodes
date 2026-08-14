"""
Prometheus text-format export bridge for MARCE telemetry metrics.

Converts :class:`MetricSample` lists into Prometheus text exposition
format lines, ready to be appended to the existing ``grafana/metrics_exporter``
output.

Usage::

    from telemetry.prometheus import render_samples
    lines = render_samples(engine.last_samples)
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from telemetry.registry import MetricType

if TYPE_CHECKING:
    from telemetry.collector import MetricSample

# Prometheus metric-name prefix
_PREFIX = "marce_telemetry"


def render_samples(samples: list[MetricSample]) -> list[str]:
    """Render a list of MetricSamples as Prometheus text exposition lines.

    Returns a list of strings (one per line), including ``# HELP`` and
    ``# TYPE`` declarations.

    Duplicate HELP/TYPE declarations are suppressed.
    """
    lines: list[str] = []
    declared: set[str] = set()

    for s in samples:
        prom_name = _prom_name(s.metric.name)

        if prom_name not in declared:
            declared.add(prom_name)
            lines.append(f"# HELP {prom_name} {s.metric.description}")
            lines.append(f"# TYPE {prom_name} {_prom_type(s.metric.metric_type)}")

        label_str = _label_string(s.labels)
        ts_str = ""
        if s.timestamp:
            ts_str = f" {int(s.timestamp * 1000)}"
        lines.append(f"{prom_name}{label_str} {s.value}{ts_str}")

    return lines


def _prom_name(name: str) -> str:
    """Convert metric name to Prometheus-safe name."""
    return f"{_PREFIX}_{name}"


def _prom_type(mt: MetricType) -> str:
    return {
        MetricType.GAUGE: "gauge",
        MetricType.COUNTER: "counter",
        MetricType.HISTOGRAM: "histogram",
    }.get(mt, "gauge")


def _label_string(labels: dict[str, str]) -> str:
    """Format labels as Prometheus label string ``{k1="v1",k2="v2"}``."""
    if not labels:
        return ""
    pairs = ",".join(
        f'{k}="{_escape(v)}"' for k, v in sorted(labels.items())
    )
    return "{" + pairs + "}"


def _escape(s: str) -> str:
    """Escape label value for Prometheus."""
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

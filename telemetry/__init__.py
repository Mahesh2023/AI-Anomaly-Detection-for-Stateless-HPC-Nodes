"""
MARCE / NERSC telemetry framework.

Provides a metrics registry (151 metrics across 20 categories),
a collector base interface, and concrete collectors for iDRAC Redfish,
DCGM, Omnia, SFM, and PowerScale data sources.
"""
from __future__ import annotations

from telemetry.registry import (
    METRICS,
    Collector,
    MetricCategory,
    MetricDef,
    get_metrics_by_category,
    get_metrics_by_collector,
)

__all__ = [
    "METRICS",
    "Collector",
    "MetricCategory",
    "MetricDef",
    "get_metrics_by_category",
    "get_metrics_by_collector",
]

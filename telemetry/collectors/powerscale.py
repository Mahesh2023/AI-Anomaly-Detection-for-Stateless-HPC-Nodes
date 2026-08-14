"""
Dell PowerScale OneFS storage telemetry collector.

Collects 6 parallel storage system (PSS) metrics from the OneFS REST API.
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, get_metric_by_name

log = logging.getLogger(__name__)


class PowerScaleCollector(BaseCollector):
    """Collect PowerScale storage metrics via OneFS API.

    Parameters
    ----------
    api_get_fn
        Callable ``(base_url, path) -> dict | None``.
    base_url
        OneFS REST API base URL.
    """

    def __init__(
        self,
        base_url: str = "",
        api_get_fn: Any | None = None,
    ) -> None:
        self._base_url = base_url
        self._api_get_fn = api_get_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.POWERSCALE

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        url = target or self._base_url
        if not url:
            return []

        samples: list[MetricSample] = []
        labels = {"target": url}

        # Performance stats
        data = self._get(url, "/platform/1/statistics/current")
        if data is not None:
            stats = {s.get("key"): s.get("value") for s in data.get("stats", [])}
            mapping = {
                "pss_read_bw_gbps": "node.ifs.bytes.in.rate",
                "pss_write_bw_gbps": "node.ifs.bytes.out.rate",
                "pss_nfs_latency_ms": "node.protostats.nfs.latency",
                "pss_nfs_connections": "node.clientstats.active.nfs",
            }
            for name, key in mapping.items():
                m = get_metric_by_name(name)
                if m and key in stats:
                    samples.append(MetricSample(m, float(stats[key]), labels))

            # IOPS (combined in/out)
            m = get_metric_by_name("pss_iops")
            if m:
                ops_in = float(stats.get("node.ifs.ops.in.rate", 0))
                ops_out = float(stats.get("node.ifs.ops.out.rate", 0))
                samples.append(MetricSample(m, ops_in + ops_out, labels))

        # Capacity
        cap_data = self._get(url, "/platform/1/storagepool/storagepools")
        if cap_data is not None:
            m = get_metric_by_name("pss_capacity_used_tb")
            if m:
                total_bytes = sum(
                    p.get("usage", {}).get("used_bytes", 0)
                    for p in cap_data.get("storagepools", [])
                )
                tb = total_bytes / (1024**4)
                samples.append(MetricSample(m, tb, labels))

        return samples

    def _get(self, base_url: str, path: str) -> dict[str, Any] | None:
        if self._api_get_fn is not None:
            return self._api_get_fn(base_url, path)
        return None

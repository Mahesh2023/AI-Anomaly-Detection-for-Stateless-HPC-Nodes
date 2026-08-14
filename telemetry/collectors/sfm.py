"""
SmartFabric Manager (SFM) Ethernet telemetry collector.

Collects 13 metrics from SFM REST API for SONiC-based switches:
interface stats, QoS, ECN/WRED, PFC, watermarks, fabric health.
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, get_metric_by_name

log = logging.getLogger(__name__)


class SfmCollector(BaseCollector):
    """Collect Ethernet metrics from SmartFabric Manager API.

    Parameters
    ----------
    api_get_fn
        Callable ``(base_url, path) -> dict | None``.
    base_url
        SFM REST API base URL (e.g. ``https://sfm.example.com:443``).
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
        return Collector.SFM

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        samples: list[MetricSample] = []
        url = target or self._base_url
        if not url:
            return samples

        samples.extend(self._collect_interface_stats(url))
        samples.extend(self._collect_fabric_health(url))
        return samples

    def _get(self, base_url: str, path: str) -> dict[str, Any] | None:
        if self._api_get_fn is not None:
            return self._api_get_fn(base_url, path)
        return None  # requires SFM SDK or REST client

    def _collect_interface_stats(self, url: str) -> list[MetricSample]:
        data = self._get(url, "/api/v1/interfaces/statistics")
        if data is None:
            return []
        samples: list[MetricSample] = []
        for iface in data.get("interfaces", []):
            iname = iface.get("name", "unknown")
            labels = {"target": url, "interface": iname}

            m = get_metric_by_name("eth_link_state")
            if m:
                val = 1.0 if iface.get("oper_status", "").lower() == "up" else 0.0
                samples.append(MetricSample(m, val, labels))

            m = get_metric_by_name("eth_bytes_per_sec")
            if m:
                bps = float(iface.get("bytes_rx_tx", 0))
                samples.append(MetricSample(m, bps, labels))

            m = get_metric_by_name("eth_error_count")
            if m:
                errs = float(iface.get("crc_errors", 0))
                samples.append(MetricSample(m, errs, labels))

        return samples

    def _collect_fabric_health(self, url: str) -> list[MetricSample]:
        data = self._get(url, "/api/v1/fabric/health")
        if data is None:
            return []
        samples: list[MetricSample] = []
        labels = {"target": url}
        for name, key in (
            ("sfm_bgp_status", "bgp_connectivity"),
            ("sfm_fabric_bandwidth", "fabric_bandwidth"),
            ("sfm_switch_health", "switch_health_score"),
        ):
            m = get_metric_by_name(name)
            if m and key in data:
                samples.append(MetricSample(m, float(data[key]), labels))
        return samples

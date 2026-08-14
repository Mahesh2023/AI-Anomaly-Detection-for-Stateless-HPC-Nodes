"""
Dell OpenManage Enterprise (OME) telemetry collector.

Covers rack/system power (Power Manager), CDU/cooling, and device health.
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, get_metric_by_name

log = logging.getLogger(__name__)


class OmeCollector(BaseCollector):
    """Collect rack-level, cooling, and device health from OME REST API.

    Parameters
    ----------
    api_get_fn
        Callable ``(base_url, path) -> dict | None``.
    base_url
        OME REST API base URL.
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
        return Collector.OME

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        samples: list[MetricSample] = []
        url = target or self._base_url
        if not url:
            return samples

        samples.extend(self._collect_power(url))
        samples.extend(self._collect_cooling(url))
        samples.extend(self._collect_health(url))
        return samples

    def _get(self, base_url: str, path: str) -> dict[str, Any] | None:
        if self._api_get_fn is not None:
            return self._api_get_fn(base_url, path)
        return None

    # -- power -----------------------------------------------------------

    def _collect_power(self, url: str) -> list[MetricSample]:
        data = self._get(url, "/api/PowerService/PowerMonitoring")
        if data is None:
            return []
        samples: list[MetricSample] = []
        labels = {"target": url}
        for name, key in (
            ("rack_power_watts", "rack_power"),
            ("system_power_watts", "system_power"),
        ):
            m = get_metric_by_name(name)
            if m and key in data:
                samples.append(MetricSample(m, float(data[key]), labels))

        # Power excursion events
        m = get_metric_by_name("power_excursion_event")
        if m:
            count = float(data.get("power_budget_exceeded_count", 0))
            samples.append(MetricSample(m, count, labels))

        return samples

    # -- cooling / CDU ---------------------------------------------------

    def _collect_cooling(self, url: str) -> list[MetricSample]:
        data = self._get(url, "/api/CDU/EnvironmentData")
        if data is None:
            return []
        samples: list[MetricSample] = []
        labels = {"target": url}
        mapping = {
            "coolant_inlet_temp_c": "inlet_temperature",
            "coolant_outlet_temp_c": "outlet_temperature",
            "coolant_flow_lpm": "flow_rate",
            "pump_rpm": "pump_speed",
            "dew_point_c": "dew_point",
            "room_temperature_c": "room_temperature",
            "room_humidity_pct": "room_humidity",
        }
        for name, key in mapping.items():
            m = get_metric_by_name(name)
            if m and key in data:
                samples.append(MetricSample(m, float(data[key]), labels))

        # Leak detection
        m = get_metric_by_name("leak_detected")
        if m:
            val = 1.0 if data.get("leak_detected", False) else 0.0
            samples.append(MetricSample(m, val, labels))

        return samples

    # -- device health ---------------------------------------------------

    def _collect_health(self, url: str) -> list[MetricSample]:
        data = self._get(url, "/api/DeviceService/Devices")
        if data is None:
            return []
        samples: list[MetricSample] = []
        # OME device health
        m = get_metric_by_name("ome_device_health")
        if m:
            devices = data.get("value", [])
            for d in devices:
                status = d.get("DeviceHealth", "Unknown")
                val = {"Normal": 0, "Warning": 1, "Critical": 2}.get(status, 3)
                samples.append(MetricSample(
                    m, float(val),
                    {"target": url, "device": d.get("DeviceName", "unknown")},
                ))

        # Firmware compliance
        m = get_metric_by_name("ome_fw_compliance")
        if m:
            fc_data = self._get(url, "/api/Firmware/Compliance")
            if fc_data:
                compliant = float(fc_data.get("compliant_count", 0))
                total = float(fc_data.get("total_count", 1))
                pct = (compliant / total * 100) if total > 0 else 0.0
                samples.append(MetricSample(m, pct, {"target": url}))

        return samples

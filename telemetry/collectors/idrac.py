"""
iDRAC Redfish Telemetry collector.

Collects ~60 metrics from Dell iDRAC via the Redfish Telemetry Service
subscription model (SSE) or polling.  Reports used:

* SystemUsage — CPU / memory utilization
* CPUMemMetrics — per-CPU frequency, C0 residency, energy, throttle
* PowerMetrics — node power, CPU power, fan/mem/PCIe/storage sub-power
* PowerStatistics — hourly / daily average / max power
* ThermalMetrics — airflow, ITUE, power-to-cool ratio
* ThermalSensor — inlet/exhaust temperature
* GPUMetrics — out-of-band GPU SM activity, occupancy, health
* NICStatistics — link, Rx/Tx, RDMA, FCS errors
* SFPTransceiver — optical Tx/Rx power, temperature
* StorageDiskSMARTData — disk temp, life remaining, errors
* NVMeSMARTData — NVMe wear indicators
* FanSensor — fan RPM
* PSUMetrics — PSU temperature, fan
* Sensor — voltage, amperage
* MemoryMetrics — ECC, life, parity
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, MetricCategory, get_metrics_by_collector

log = logging.getLogger(__name__)

# Telemetry report → Redfish URI path segment
_REPORT_PATHS: dict[str, str] = {
    "SystemUsage": "/redfish/v1/TelemetryService/MetricReports/SystemUsage",
    "CPUMemMetrics": "/redfish/v1/TelemetryService/MetricReports/CPUMemMetrics",
    "PowerMetrics": "/redfish/v1/TelemetryService/MetricReports/PowerMetrics",
    "PowerStatistics": "/redfish/v1/TelemetryService/MetricReports/PowerStatistics",
    "ThermalMetrics": "/redfish/v1/TelemetryService/MetricReports/ThermalMetrics",
    "ThermalSensor": "/redfish/v1/TelemetryService/MetricReports/ThermalSensor",
    "GPUMetrics": "/redfish/v1/TelemetryService/MetricReports/GPUMetrics",
    "NICStatistics": "/redfish/v1/TelemetryService/MetricReports/NICStatistics",
    "SFPTransceiver": "/redfish/v1/TelemetryService/MetricReports/SFPTransceiver",
    "StorageDiskSMARTData": (
        "/redfish/v1/TelemetryService/MetricReports/StorageDiskSMARTData"
    ),
    "NVMeSMARTData": "/redfish/v1/TelemetryService/MetricReports/NVMeSMARTData",
    "FanSensor": "/redfish/v1/TelemetryService/MetricReports/FanSensor",
    "PSUMetrics": "/redfish/v1/TelemetryService/MetricReports/PSUMetrics",
    "Sensor": "/redfish/v1/TelemetryService/MetricReports/Sensor",
    "MemoryMetrics": "/redfish/v1/TelemetryService/MetricReports/MemoryMetrics",
    "AggregationMetrics": (
        "/redfish/v1/TelemetryService/MetricReports/AggregationMetrics"
    ),
    "CPUSensor": "/redfish/v1/TelemetryService/MetricReports/CPUSensor",
    "MemorySensor": "/redfish/v1/TelemetryService/MetricReports/MemorySensor",
    "NICSensor": "/redfish/v1/TelemetryService/MetricReports/NICSensor",
    "StorageSensor": "/redfish/v1/TelemetryService/MetricReports/StorageSensor",
}

# Cache of {(source_field, source_report) → MetricDef} for O(1) lookup.
_METRIC_INDEX: dict[tuple[str, str], Any] = {}


def _build_index() -> None:
    """Build (source_field, source_report) → MetricDef lookup once."""
    if _METRIC_INDEX:
        return
    for m in get_metrics_by_collector(Collector.IDRAC):
        for sf in m.source_field.split(","):
            _METRIC_INDEX[(sf.strip(), m.source_report)] = m


class IdracCollector(BaseCollector):
    """Collect iDRAC Redfish Telemetry metrics.

    Parameters
    ----------
    user, password
        iDRAC credentials.
    redfish_get_fn
        Optional callable ``(bmc_ip, path) -> dict | None`` for testing.
    """

    def __init__(
        self,
        user: str = "root",
        password: str = "calvin",
        redfish_get_fn: Any | None = None,
    ) -> None:
        self._user = user
        self._password = password
        self._redfish_get_fn = redfish_get_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.IDRAC

    # ------------------------------------------------------------------
    # Core collect
    # ------------------------------------------------------------------

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        """Collect all iDRAC telemetry from *target* (BMC IP)."""
        _build_index()
        samples: list[MetricSample] = []
        for report_name, path in _REPORT_PATHS.items():
            try:
                data = self._get(target, path)
                if data is None:
                    continue
                samples.extend(self._parse_report(report_name, data, target))
            except Exception:
                log.exception(
                    "iDRAC report %s failed for %s", report_name, target,
                )
        return samples

    # ------------------------------------------------------------------
    # Redfish helpers
    # ------------------------------------------------------------------

    def _get(self, bmc_ip: str, path: str) -> dict[str, Any] | None:
        if self._redfish_get_fn is not None:
            return self._redfish_get_fn(bmc_ip, path)
        try:
            from utils import ssh_utils  # late import
            return ssh_utils.redfish_get(bmc_ip, path, self._user, self._password)
        except Exception:
            log.debug("Redfish GET %s%s failed", bmc_ip, path)
            return None

    # ------------------------------------------------------------------
    # Report parsing
    # ------------------------------------------------------------------

    def _parse_report(
        self, report_name: str, data: dict[str, Any], target: str,
    ) -> list[MetricSample]:
        """Parse a Redfish MetricReport response into MetricSamples."""
        samples: list[MetricSample] = []
        values = data.get("MetricValues") or data.get("Entries") or []
        for entry in values:
            metric_id = entry.get("MetricId", "")
            raw_value = entry.get("MetricValue", entry.get("Value", ""))
            odata_id = entry.get("Odata.id", entry.get("MetricProperty", ""))

            key = (metric_id, report_name)
            mdef = _METRIC_INDEX.get(key)
            if mdef is None:
                continue

            try:
                val = float(raw_value)
            except (ValueError, TypeError):
                # Non-numeric (health strings etc.) — encode as 0/1/2/3
                val = _encode_health_string(str(raw_value))

            labels: dict[str, str] = {"target": target}
            # Extract per-device label from FQDD in the OData path
            fqdd = _extract_fqdd(odata_id)
            if fqdd and mdef.per_device and mdef.labels:
                labels[mdef.labels[0]] = fqdd

            samples.append(MetricSample(metric=mdef, value=val, labels=labels))

        return samples


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _extract_fqdd(odata_path: str) -> str:
    """Extract FQDD device identifier from an OData MetricProperty path."""
    # Typical: ...Sensors/SystemBoardInletTemp → SystemBoardInletTemp
    if "/" in odata_path:
        return odata_path.rsplit("/", 1)[-1]
    return odata_path


def _encode_health_string(s: str) -> float:
    """Map iDRAC health strings to numeric codes."""
    mapping = {"ok": 0, "warning": 1, "critical": 2, "unknown": 3}
    return mapping.get(s.lower(), 3)


def get_idrac_categories() -> list[MetricCategory]:
    """Categories this collector covers."""
    cats: set[MetricCategory] = set()
    for m in get_metrics_by_collector(Collector.IDRAC):
        cats.add(m.category)
    return sorted(cats, key=lambda c: c.value)

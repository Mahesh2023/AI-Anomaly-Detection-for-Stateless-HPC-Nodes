"""
InfiniBand telemetry collector.

Collects 6 IB metrics via UFM REST API or LDMS ibnet sampler.
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, get_metric_by_name

log = logging.getLogger(__name__)


class InfiniBandCollector(BaseCollector):
    """Collect InfiniBand metrics from UFM or LDMS.

    Parameters
    ----------
    ssh_run_fn
        Callable ``(host, cmd) -> str`` for ``perfquery`` / ``ibstat`` on compute nodes.
    api_get_fn
        Callable ``(base_url, path) -> dict | None`` for UFM REST.
    """

    def __init__(
        self,
        ssh_run_fn: Any | None = None,
        api_get_fn: Any | None = None,
    ) -> None:
        self._ssh_run_fn = ssh_run_fn
        self._api_get_fn = api_get_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.UFM

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        samples: list[MetricSample] = []

        # Try UFM API first
        if self._api_get_fn is not None:
            samples.extend(self._collect_ufm(target))
        # Fall back to SSH perfquery
        if not samples and self._ssh_run_fn is not None:
            samples.extend(self._collect_perfquery(target))

        return samples

    # -- UFM API ---------------------------------------------------------

    def _collect_ufm(self, target: str) -> list[MetricSample]:
        data = self._api_get_fn(target, "/ufmRest/resources/ports")  # type: ignore[union-attr]
        if data is None:
            return []
        samples: list[MetricSample] = []
        for port in data.get("ports", []):
            pname = port.get("name", "unknown")
            labels = {"target": target, "port": pname}

            m = get_metric_by_name("ib_link_state")
            if m:
                val = 1.0 if port.get("state", "").lower() == "active" else 0.0
                samples.append(MetricSample(m, val, labels))

            m = get_metric_by_name("ib_link_rate_gbps")
            if m and "rate" in port:
                samples.append(MetricSample(m, float(port["rate"]), labels))

        return samples

    # -- perfquery (SSH) -------------------------------------------------

    def _collect_perfquery(self, target: str) -> list[MetricSample]:
        raw = self._run(target, "perfquery 2>/dev/null")
        if raw is None:
            return []
        samples: list[MetricSample] = []
        labels = {"target": target, "port": "1"}

        counters: dict[str, float] = {}
        for line in raw.strip().splitlines():
            if ":" not in line:
                continue
            key, _, val = line.partition(":")
            key = key.strip().rstrip(".")
            try:
                counters[key] = float(val.strip().lstrip("."))
            except ValueError:
                continue

        # Tx/Rx data
        m = get_metric_by_name("ib_data_tx_rx_bytes")
        if m:
            for dkey, direction in (("PortXmitData", "tx"), ("PortRcvData", "rx")):
                if dkey in counters:
                    samples.append(MetricSample(
                        m, counters[dkey] * 4,  # 4-byte words → bytes
                        {**labels, "direction": direction},
                    ))

        # Tx/Rx packets
        m = get_metric_by_name("ib_pkt_tx_rx_count")
        if m:
            for pkey, direction in (("PortXmitPkts", "tx"), ("PortRcvPkts", "rx")):
                if pkey in counters:
                    samples.append(MetricSample(
                        m, counters[pkey],
                        {**labels, "direction": direction},
                    ))

        # Error counters
        m = get_metric_by_name("ib_error_counter")
        if m:
            err_keys = [
                "SymbolErrorCounter", "LinkErrorRecoveryCounter",
                "LinkDownedCounter", "PortRcvErrors",
                "PortRcvRemotePhysicalErrors", "PortXmitDiscards",
            ]
            for ek in err_keys:
                if ek in counters:
                    samples.append(MetricSample(
                        m, counters[ek],
                        {**labels, "counter": ek},
                    ))

        return samples

    def _run(self, host: str, cmd: str) -> str | None:
        if self._ssh_run_fn is not None:
            try:
                return self._ssh_run_fn(host, cmd)
            except Exception:
                return None
        return None

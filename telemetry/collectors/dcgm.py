"""
NVIDIA DCGM GPU telemetry collector.

Collects 15 GPU metrics via ``dcgmi dmon`` (or the DCGM Python bindings if
available).  Falls back to ``nvidia-smi`` for a subset of fields.
"""
from __future__ import annotations

import logging
import shlex
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import Collector, MetricDef, get_metrics_by_collector

log = logging.getLogger(__name__)

# Ordered DCGM field IDs for `dcgmi dmon`
_DCGM_FIELDS = (
    "DCGM_FI_DEV_GPU_UTIL",
    "DCGM_FI_DEV_SM_CLOCK",
    "DCGM_FI_DEV_POWER_USAGE",
    "DCGM_FI_DEV_GPU_TEMP",
    "DCGM_FI_DEV_FB_USED",
    "DCGM_FI_DEV_MEM_CLOCK",
    "DCGM_FI_DEV_ECC_SBE_AGG_TOTAL",
    "DCGM_FI_DEV_ECC_DBE_AGG_TOTAL",
    "DCGM_FI_DEV_PCIE_TX_THROUGHPUT",
    "DCGM_FI_DEV_PCIE_RX_THROUGHPUT",
    "DCGM_FI_DEV_NVLINK_BANDWIDTH_TX_TOTAL",
    "DCGM_FI_DEV_NVLINK_BANDWIDTH_RX_TOTAL",
    "DCGM_FI_PROF_PIPE_TENSOR_ACTIVE",
    "DCGM_FI_DEV_RETIRED_SBE",
    "DCGM_FI_DEV_RETIRED_DBE",
)

# Pre-build field lookup
_FIELD_TO_METRIC: dict[str, MetricDef] = {}


def _build_field_map() -> None:
    if _FIELD_TO_METRIC:
        return
    for m in get_metrics_by_collector(Collector.DCGM):
        _FIELD_TO_METRIC[m.source_field] = m


class DcgmCollector(BaseCollector):
    """Collect GPU metrics via DCGM.

    Parameters
    ----------
    ssh_run_fn
        Callable ``(hostname, cmd) -> str`` to run remote commands.
        If ``None``, tries ``utils.ssh_utils.ssh_run``.
    """

    def __init__(self, ssh_run_fn: Any | None = None) -> None:
        self._ssh_run_fn = ssh_run_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.DCGM

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        _build_field_map()
        samples: list[MetricSample] = []

        # Try DCGM first, fall back to nvidia-smi
        raw = self._run_dcgmi(target)
        if raw is not None:
            samples = self._parse_dcgmi(raw, target)
        else:
            raw_smi = self._run_nvidia_smi(target)
            if raw_smi is not None:
                samples = self._parse_nvidia_smi(raw_smi, target)

        return samples

    # ------------------------------------------------------------------
    # Remote command execution
    # ------------------------------------------------------------------

    def _run(self, host: str, cmd: str) -> str | None:
        if self._ssh_run_fn is not None:
            try:
                return self._ssh_run_fn(host, cmd)
            except Exception:
                return None
        try:
            from utils import ssh_utils
            return ssh_utils.ssh_run(host, cmd)
        except Exception:
            return None

    def _run_dcgmi(self, host: str) -> str | None:
        # Field IDs: 203,100,155,150,252,101,312,313,1011,1012,1009,1010,1004,390,392
        field_ids = "203,100,155,150,252,101,312,313,1011,1012,1009,1010,1004,390,392"
        cmd = f"dcgmi dmon -e {shlex.quote(field_ids)} -c 1"
        return self._run(host, cmd)

    def _run_nvidia_smi(self, host: str) -> str | None:
        query = (
            "utilization.gpu,clocks.sm,power.draw,temperature.gpu,"
            "memory.used,clocks.mem,ecc.errors.corrected.aggregate.total,"
            "ecc.errors.uncorrected.aggregate.total"
        )
        cmd = f"nvidia-smi --query-gpu={shlex.quote(query)} --format=csv,noheader,nounits"
        return self._run(host, cmd)

    # ------------------------------------------------------------------
    # Parsers
    # ------------------------------------------------------------------

    def _parse_dcgmi(self, raw: str, target: str) -> list[MetricSample]:
        """Parse ``dcgmi dmon`` tabular output."""
        samples: list[MetricSample] = []
        lines = raw.strip().splitlines()
        for line in lines:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            gpu_id = parts[0]
            values = parts[1:]
            for i, field_name in enumerate(_DCGM_FIELDS):
                if i >= len(values):
                    break
                mdef = _FIELD_TO_METRIC.get(field_name)
                if mdef is None:
                    continue
                try:
                    val = float(values[i])
                except (ValueError, TypeError):
                    continue
                samples.append(MetricSample(
                    metric=mdef,
                    value=val,
                    labels={"target": target, "gpu": gpu_id},
                ))
        return samples

    def _parse_nvidia_smi(self, raw: str, target: str) -> list[MetricSample]:
        """Parse ``nvidia-smi --query-gpu`` CSV output (fallback)."""
        samples: list[MetricSample] = []
        # Map CSV columns to DCGM field names (partial)
        field_order = (
            "DCGM_FI_DEV_GPU_UTIL",
            "DCGM_FI_DEV_SM_CLOCK",
            "DCGM_FI_DEV_POWER_USAGE",
            "DCGM_FI_DEV_GPU_TEMP",
            "DCGM_FI_DEV_FB_USED",
            "DCGM_FI_DEV_MEM_CLOCK",
            "DCGM_FI_DEV_ECC_SBE_AGG_TOTAL",
            "DCGM_FI_DEV_ECC_DBE_AGG_TOTAL",
        )
        for gpu_idx, line in enumerate(raw.strip().splitlines()):
            parts = [p.strip() for p in line.split(",")]
            for i, field_name in enumerate(field_order):
                if i >= len(parts):
                    break
                mdef = _FIELD_TO_METRIC.get(field_name)
                if mdef is None:
                    continue
                try:
                    val = float(parts[i])
                except (ValueError, TypeError):
                    continue
                samples.append(MetricSample(
                    metric=mdef,
                    value=val,
                    labels={"target": target, "gpu": str(gpu_idx)},
                ))
        return samples

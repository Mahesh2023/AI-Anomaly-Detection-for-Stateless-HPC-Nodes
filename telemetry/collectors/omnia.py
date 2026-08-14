"""
Omnia / Slurm / OS-level telemetry collector.

Covers ~25 metrics from:

* Slurm workload: running/queued/failed jobs, nodes up/down/total
* Kubernetes health: pods, nodes, child nodes, components
* OS-level (psutil-style): blocked procs, CPU system/iowait, net errors,
  hw-corrupted memory, SMART, BeeGFS
* Availability/Audit: unique user logins, dmesg errors
"""
from __future__ import annotations

import logging
from typing import Any

from telemetry.collector import BaseCollector, MetricSample
from telemetry.registry import (
    Collector,
    get_metric_by_name,
)

log = logging.getLogger(__name__)


class OmniaCollector(BaseCollector):
    """Collects Omnia/Slurm/K8s/OS metrics via SSH commands.

    Parameters
    ----------
    ssh_run_fn
        Callable ``(hostname, cmd) -> str`` to run remote commands.
    """

    def __init__(self, ssh_run_fn: Any | None = None) -> None:
        self._ssh_run_fn = ssh_run_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.OMNIA

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        samples: list[MetricSample] = []
        samples.extend(self._collect_slurm(target))
        samples.extend(self._collect_k8s(target))
        samples.extend(self._collect_os(target))
        samples.extend(self._collect_availability(target))
        return samples

    # ------------------------------------------------------------------
    # Helpers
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

    @staticmethod
    def _safe_float(s: str | None) -> float:
        if s is None:
            return 0.0
        try:
            return float(s.strip())
        except (ValueError, TypeError):
            return 0.0

    # ------------------------------------------------------------------
    # Slurm workload metrics
    # ------------------------------------------------------------------

    def _collect_slurm(self, target: str) -> list[MetricSample]:
        samples: list[MetricSample] = []
        labels = {"target": target}

        # squeue counts
        raw = self._run(target, "squeue --noheader -t running | wc -l")
        m = get_metric_by_name("slurm_running_jobs")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        raw = self._run(target, "squeue --noheader -t pending | wc -l")
        m = get_metric_by_name("slurm_queued_jobs")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        # failed jobs (last 24h)
        raw = self._run(
            target,
            "sacct -n -X -S now-1day --state=FAILED | wc -l",
        )
        m = get_metric_by_name("slurm_failed_jobs")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        # sinfo node counts
        raw = self._run(
            target,
            "sinfo --noheader -o '%T' | sort | uniq -c",
        )
        if raw is not None:
            up, down, total = self._parse_sinfo(raw)
            for name, val in (
                ("slurm_nodes_up", up),
                ("slurm_nodes_down", down),
                ("slurm_nodes_total", total),
            ):
                md = get_metric_by_name(name)
                if md:
                    samples.append(MetricSample(md, float(val), labels))

        return samples

    @staticmethod
    def _parse_sinfo(raw: str) -> tuple[int, int, int]:
        """Parse ``sinfo --noheader -o '%T' | sort | uniq -c``."""
        up_states = {"idle", "mixed", "completing", "allocated"}
        down_states = {"down", "down*", "drained", "drained*", "draining",
                       "fail", "failing", "maint", "not_responding"}
        up = down = 0
        for line in raw.strip().splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            count = int(parts[0])
            state = parts[1].lower().rstrip("*")
            if state in up_states:
                up += count
            elif state in down_states:
                down += count
        return up, down, up + down

    # ------------------------------------------------------------------
    # Kubernetes health
    # ------------------------------------------------------------------

    def _collect_k8s(self, target: str) -> list[MetricSample]:
        samples: list[MetricSample] = []
        labels = {"target": target}

        # Pods status: 1=Pass(all running), 0=Fail
        raw = self._run(
            target,
            "kubectl get pods --all-namespaces --no-headers 2>/dev/null"
            " | awk '{print $4}' | sort | uniq -c",
        )
        m = get_metric_by_name("k8s_pods_status")
        if m and raw is not None:
            val = 1.0 if self._k8s_all_running(raw) else 0.0
            samples.append(MetricSample(m, val, labels))

        # Nodes status: 1=Pass(all Ready), 0=Fail
        raw = self._run(
            target,
            "kubectl get nodes --no-headers 2>/dev/null"
            " | awk '{print $2}'",
        )
        m = get_metric_by_name("k8s_nodes_status")
        if m and raw is not None:
            val = 1.0 if all(
                s.strip().lower() == "ready"
                for s in raw.strip().splitlines()
                if s.strip()
            ) else 0.0
            samples.append(MetricSample(m, val, labels))

        # Child node
        m = get_metric_by_name("k8s_child_node_status")
        if m and raw is not None:
            ready_count = sum(
                1 for s in raw.strip().splitlines()
                if s.strip().lower() == "ready"
            )
            samples.append(MetricSample(m, float(ready_count), labels))

        # Components health
        raw = self._run(target, "kubectl get --raw=/livez 2>/dev/null")
        m = get_metric_by_name("k8s_components_health")
        if m and raw is not None:
            val = 1.0 if "ok" in raw.lower() else 0.0
            samples.append(MetricSample(m, val, labels))

        return samples

    @staticmethod
    def _k8s_all_running(raw: str) -> bool:
        for line in raw.strip().splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            status = parts[1].lower()
            if status not in ("running", "completed", "succeeded"):
                return False
        return True

    # ------------------------------------------------------------------
    # OS-level metrics
    # ------------------------------------------------------------------

    def _collect_os(self, target: str) -> list[MetricSample]:
        samples: list[MetricSample] = []
        labels = {"target": target}

        # Blocked processes
        raw = self._run(target, "cat /proc/stat | grep procs_blocked | awk '{print $2}'")
        m = get_metric_by_name("blocked_processes")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        # CPU system / iowait from /proc/stat
        raw = self._run(target, "head -1 /proc/stat")
        if raw is not None:
            parts = raw.split()
            if len(parts) >= 6:
                sys_val = self._safe_float(parts[3])
                iow_val = self._safe_float(parts[5])
                for name, val in (
                    ("cpu_system_sec", sys_val),
                    ("cpu_iowait_sec", iow_val),
                ):
                    md = get_metric_by_name(name)
                    if md:
                        samples.append(MetricSample(md, val, labels))

        # Net errors
        raw = self._run(
            target,
            "cat /proc/net/dev | tail -n +3 | awk '{erx+=$4; etx+=$12} END {print erx, etx}'",
        )
        if raw is not None:
            parts = raw.split()
            if len(parts) >= 2:
                for name, idx in (("net_errors_recv", 0), ("net_errors_sent", 1)):
                    md = get_metric_by_name(name)
                    if md:
                        samples.append(MetricSample(md, self._safe_float(parts[idx]), labels))

        # Hardware corrupted memory
        raw = self._run(
            target,
            "grep HardwareCorrupted /proc/meminfo 2>/dev/null | awk '{print $2}'",
        )
        m = get_metric_by_name("hw_corrupted_memory_kb")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        # SMART disk health
        raw = self._run(
            target,
            "smartctl -H /dev/sda 2>/dev/null | grep -i 'overall-health' | awk -F: '{print $2}'",
        )
        m = get_metric_by_name("smart_disk_health")
        if m and raw is not None:
            val = 1.0 if "passed" in raw.lower() else 0.0
            samples.append(MetricSample(m, val, labels))

        # BeeGFS status
        raw = self._run(target, "beegfs-ctl --listnodes --nodetype=client 2>/dev/null | wc -l")
        m = get_metric_by_name("beegfs_status")
        if m and raw is not None:
            val = 1.0 if self._safe_float(raw) > 0 else 0.0
            samples.append(MetricSample(m, val, labels))

        return samples

    # ------------------------------------------------------------------
    # Availability / Audit
    # ------------------------------------------------------------------

    def _collect_availability(self, target: str) -> list[MetricSample]:
        samples: list[MetricSample] = []
        labels = {"target": target}

        # dmesg errors
        raw = self._run(target, "dmesg --level=err,crit,alert,emerg 2>/dev/null | wc -l")
        m = get_metric_by_name("dmesg_errors")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        # Unique user logins
        raw = self._run(target, "who | awk '{print $1}' | sort -u | wc -l")
        m = get_metric_by_name("unique_user_login")
        if m and raw is not None:
            samples.append(MetricSample(m, self._safe_float(raw), labels))

        return samples


class SlurmJobCollector(BaseCollector):
    """Collects per-job-level metrics from Slurm sacct.

    Unlike :class:`OmniaCollector` which gathers aggregate workload
    counts, this collector retrieves per-job detail (runtime, CPU time,
    max RSS, GPU count, startup delay).
    """

    def __init__(self, ssh_run_fn: Any | None = None) -> None:
        self._ssh_run_fn = ssh_run_fn

    @property
    def collector_type(self) -> Collector:
        return Collector.SLURM

    def collect(self, target: str, **kwargs: Any) -> list[MetricSample]:
        samples: list[MetricSample] = []
        raw = self._run(
            target,
            "sacct -n -X -S now-1hour "
            "--format=JobID,Elapsed,Submit,Start,CPUTimeRAW,MaxRSS,ReqTRES,State "
            "--parsable2",
        )
        if raw is None:
            return samples

        for line in raw.strip().splitlines():
            parts = line.split("|")
            if len(parts) < 8:
                continue
            job_id = parts[0]
            labels = {"target": target, "job_id": job_id}

            # Elapsed → seconds
            elapsed_sec = self._elapsed_to_seconds(parts[1])
            m = get_metric_by_name("job_runtime_sec")
            if m:
                samples.append(MetricSample(m, elapsed_sec, labels))

            # Startup time (Start - Submit)
            startup = self._startup_seconds(parts[2], parts[3])
            m = get_metric_by_name("job_startup_time_sec")
            if m and startup >= 0:
                samples.append(MetricSample(m, startup, labels))

            # CPU time
            m = get_metric_by_name("job_cpu_time_sec")
            if m:
                samples.append(MetricSample(m, self._safe_float(parts[4]), labels))

            # MaxRSS
            m = get_metric_by_name("job_max_rss_kb")
            if m:
                rss = self._parse_memory(parts[5])
                samples.append(MetricSample(m, rss, labels))

            # GPU count from ReqTRES
            m = get_metric_by_name("job_gpu_count")
            if m:
                gpu_n = self._parse_gpu_tres(parts[6])
                samples.append(MetricSample(m, gpu_n, labels))

            # Job interruption (failed/cancelled/timeout)
            state = parts[7].lower()
            m = get_metric_by_name("job_interrupt_count")
            if m and state in ("failed", "cancelled", "timeout"):
                samples.append(MetricSample(m, 1.0, labels))

        return samples

    # helpers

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

    @staticmethod
    def _safe_float(s: str | None) -> float:
        if not s:
            return 0.0
        try:
            return float(s.strip())
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _elapsed_to_seconds(s: str) -> float:
        """Parse Slurm elapsed format ``[D-]HH:MM:SS`` → seconds."""
        try:
            days = 0
            if "-" in s:
                d, s = s.split("-", 1)
                days = int(d)
            parts = s.split(":")
            h, m, sec = int(parts[0]), int(parts[1]), int(parts[2])
            return float(days * 86400 + h * 3600 + m * 60 + sec)
        except Exception:
            return 0.0

    @staticmethod
    def _startup_seconds(submit: str, start: str) -> float:
        """Compute seconds between submit and start timestamps."""
        try:
            from datetime import datetime
            fmt = "%Y-%m-%dT%H:%M:%S"
            t0 = datetime.strptime(submit, fmt)  # noqa: DTZ007
            t1 = datetime.strptime(start, fmt)  # noqa: DTZ007
            return max(0.0, (t1 - t0).total_seconds())
        except Exception:
            return -1.0

    @staticmethod
    def _parse_memory(s: str) -> float:
        """Parse Slurm memory string like ``1234K`` → KB."""
        if not s:
            return 0.0
        s = s.strip()
        try:
            if s.endswith("K"):
                return float(s[:-1])
            if s.endswith("M"):
                return float(s[:-1]) * 1024
            if s.endswith("G"):
                return float(s[:-1]) * 1024 * 1024
            return float(s)
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _parse_gpu_tres(tres: str) -> float:
        """Extract gres/gpu count from ReqTRES field."""
        for part in tres.split(","):
            if "gres/gpu" in part.lower():
                try:
                    return float(part.split("=")[1])
                except (IndexError, ValueError):
                    return 1.0
        return 0.0

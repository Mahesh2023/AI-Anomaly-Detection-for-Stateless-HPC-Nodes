"""SLURM cluster provider.

Wraps all existing SLURM functionality from ``benchmarks/_slurm.py`` and
``ssh_utils.py`` into the :class:`ClusterProvider` interface, making SLURM
one of several interchangeable HPC back-ends.
"""
from __future__ import annotations

import logging
import re
import shlex
import time
from typing import Any

from providers.base import (
    ClusterProvider,
    ClusterType,
    CommandResult,
    GPUInfo,
    JobInfo,
    JobState,
    NodeInfo,
    NodeState,
    ResourcePool,
)

logger = logging.getLogger(__name__)

# ── State mapping tables ─────────────────────────────────────────────────

_SLURM_NODE_STATE_MAP: dict[str, NodeState] = {
    "idle": NodeState.IDLE,
    "idle~": NodeState.IDLE,
    "idle*": NodeState.IDLE,
    "alloc": NodeState.ALLOCATED,
    "allocated": NodeState.ALLOCATED,
    "mix": NodeState.MIXED,
    "mixed": NodeState.MIXED,
    "down": NodeState.DOWN,
    "down*": NodeState.DOWN,
    "drain": NodeState.DRAINING,
    "drng": NodeState.DRAINING,
    "drained": NodeState.DRAINED,
    "comp": NodeState.ALLOCATED,
    "completing": NodeState.ALLOCATED,
}

_SLURM_JOB_STATE_MAP: dict[str, JobState] = {
    "PENDING": JobState.PENDING,
    "RUNNING": JobState.RUNNING,
    "COMPLETED": JobState.COMPLETED,
    "FAILED": JobState.FAILED,
    "CANCELLED": JobState.CANCELLED,
    "CANCELLED+": JobState.CANCELLED,
    "TIMEOUT": JobState.TIMEOUT,
    "NODE_FAIL": JobState.FAILED,
    "CONFIGURING": JobState.PENDING,
    "COMPLETING": JobState.RUNNING,
    "SUSPENDED": JobState.PENDING,
    "PREEMPTED": JobState.CANCELLED,
}


def _map_node_state(raw: str) -> NodeState:
    """Map a raw SLURM node state string to :class:`NodeState`."""
    normalised = raw.strip().lower().rstrip("*~#!$")
    return _SLURM_NODE_STATE_MAP.get(normalised, NodeState.UNKNOWN)


def _map_job_state(raw: str) -> JobState:
    """Map a raw SLURM job state string to :class:`JobState`."""
    # Handle states like "CANCELLED by 1000" → "CANCELLED"
    key = raw.strip().split()[0].upper() if raw else ""
    return _SLURM_JOB_STATE_MAP.get(key, JobState.UNKNOWN)


class SlurmProvider(ClusterProvider):
    """SLURM-based cluster provider.

    Delegates to ``ssh_utils.ssh_run`` / ``ssh_utils.ssh_run_parallel``
    for remote execution and wraps all ``benchmarks/_slurm`` helpers into
    the abstract :class:`ClusterProvider` interface.
    """

    def __init__(
        self,
        controller: str | None = None,
        remote_dir: str | None = None,
        ssh_timeout: int | None = None,
        poll_interval: int | None = None,
        max_queue_min: int | None = None,
    ) -> None:
        from settings import (
            SLURM_CONTROLLER,
            SLURM_MAX_QUEUE_MIN,
            SLURM_POLL_INTERVAL,
            SLURM_REMOTE_DIR,
            SSH_TIMEOUT,
        )

        self._controller: str = controller or SLURM_CONTROLLER
        self._remote_dir: str = remote_dir or SLURM_REMOTE_DIR
        self._ssh_timeout: int = ssh_timeout if ssh_timeout is not None else SSH_TIMEOUT
        self._poll_interval: int = poll_interval if poll_interval is not None else SLURM_POLL_INTERVAL
        self._max_queue_min: int = max_queue_min if max_queue_min is not None else SLURM_MAX_QUEUE_MIN

    # ── Provider identity ────────────────────────────────────────────────

    @property
    def cluster_type(self) -> ClusterType:
        return ClusterType.SLURM

    @property
    def name(self) -> str:
        return f"SLURM ({self._controller})"

    # ── Internal SSH helpers ─────────────────────────────────────────────

    def _ssh(
        self,
        cmd: str,
        host: str | None = None,
        timeout: int | None = None,
        quiet: bool = False,
    ) -> tuple[int, str, str]:
        """Run a command via SSH on the controller (or specified host).

        Uses the per-host circuit breaker to fail fast when the
        controller is unreachable, preventing cascading timeouts that
        freeze the dashboard callback queue.
        """
        from ssh_utils import ssh_run

        return ssh_run(
            cmd,
            host=host or self._controller,
            timeout=min(timeout or self._ssh_timeout, 15),
            quiet=quiet,
            use_circuit_breaker=True,
        )

    def _ssh_on_node(
        self,
        node: str,
        cmd: str,
        timeout: int = 30,
        quiet: bool = False,
    ) -> tuple[int, str, str]:
        """Run a command on a specific cluster node via the controller."""
        from ssh_utils import ssh_run_on_node

        return ssh_run_on_node(
            node, cmd, via=self._controller, timeout=timeout, quiet=quiet,
        )

    def _ssh_parallel(
        self,
        node_cmds: list[tuple[str, str]],
        max_workers: int = 8,
        timeout: int = 30,
    ) -> dict[str, tuple[int, str, str]]:
        """Run commands across multiple nodes in parallel."""
        from ssh_utils import ssh_run_parallel

        return ssh_run_parallel(
            node_cmds, via=self._controller,
            max_workers=max_workers, timeout=timeout,
        )

    # ── Node Operations ──────────────────────────────────────────────────

    def get_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        """Get all nodes via ``sinfo``, optionally filtered by partition."""
        fmt = "%N|%T|%c|%m|%G|%P"
        cmd = f"sinfo -N -h -o '{fmt}'"
        if partition:
            cmd += f" -p {shlex.quote(partition)}"

        rc, out, err = self._ssh(cmd, quiet=True)
        if rc != 0:
            logger.error("sinfo failed: %s", err or out)
            return []

        nodes: list[NodeInfo] = []
        seen: set[str] = set()
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) < 6:
                continue
            name = parts[0].strip()
            if name in seen:
                continue
            seen.add(name)

            state_raw = parts[1].strip()
            cpus = int(parts[2]) if parts[2].strip().isdigit() else 0
            mem_mb = int(parts[3]) if parts[3].strip().isdigit() else 0
            gres = parts[4].strip()
            part = parts[5].strip().rstrip("*")

            # Parse GPU count from GRES (e.g. "gpu:a100:4" or "gpu:4")
            gpus = 0
            if gres and "gpu" in gres.lower():
                m = re.search(r"gpu(?::[^:]+)?:(\d+)", gres)
                if m:
                    gpus = int(m.group(1))

            nodes.append(NodeInfo(
                name=name,
                state=_map_node_state(state_raw),
                cpus=cpus,
                memory_mb=mem_mb,
                gpus=gpus,
                partition=part,
                extra={"raw_state": state_raw, "gres": gres},
            ))

        return nodes

    def get_node(self, node_name: str) -> NodeInfo | None:
        """Get detailed information for a single node."""
        rc, out, err = self._ssh(
            f"scontrol show node {shlex.quote(node_name)}", quiet=True,
        )
        if rc != 0:
            return None

        # Parse scontrol key=value output
        kv: dict[str, str] = {}
        for line in out.splitlines():
            for token in line.split():
                if "=" in token:
                    k, _, v = token.partition("=")
                    kv[k] = v

        state_raw = kv.get("State", "UNKNOWN")
        cpus = int(kv.get("CPUTot", "0") or "0")
        mem_mb = int(kv.get("RealMemory", "0") or "0")
        part = kv.get("Partitions", "")
        gres = kv.get("Gres", "(null)")

        gpus = 0
        if gres and "gpu" in gres.lower():
            m = re.search(r"gpu(?::[^:]+)?:(\d+)", gres)
            if m:
                gpus = int(m.group(1))

        addrs: list[str] = []
        if kv.get("NodeAddr"):
            addrs.append(kv["NodeAddr"])
        if kv.get("NodeHostName"):
            addrs.append(kv["NodeHostName"])

        return NodeInfo(
            name=node_name,
            state=_map_node_state(state_raw),
            cpus=cpus,
            memory_mb=mem_mb,
            gpus=gpus,
            partition=part,
            addresses=addrs,
            extra={"raw_state": state_raw, "gres": gres, "scontrol": kv},
        )

    def get_idle_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        """Get nodes in the idle state, wrapping ``_slurm.get_idle_nodes``."""
        cmd = "sinfo -h -t idle -N -o '%N|%c|%m|%G|%P'"
        if partition:
            cmd += f" -p {shlex.quote(partition)}"

        rc, out, err = self._ssh(cmd, quiet=True)
        if rc != 0:
            logger.error("sinfo (idle) failed: %s", err or out)
            return []

        nodes: list[NodeInfo] = []
        seen: set[str] = set()
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) < 5:
                continue
            name = parts[0].strip()
            if name in seen:
                continue
            seen.add(name)

            cpus = int(parts[1]) if parts[1].strip().isdigit() else 0
            mem_mb = int(parts[2]) if parts[2].strip().isdigit() else 0
            gres = parts[3].strip()
            part = parts[4].strip().rstrip("*")

            gpus = 0
            if gres and "gpu" in gres.lower():
                m = re.search(r"gpu(?::[^:]+)?:(\d+)", gres)
                if m:
                    gpus = int(m.group(1))

            nodes.append(NodeInfo(
                name=name,
                state=NodeState.IDLE,
                cpus=cpus,
                memory_mb=mem_mb,
                gpus=gpus,
                partition=part,
            ))

        return sorted(nodes, key=lambda n: n.name)

    def get_node_count(
        self, partition: str | None = None, state: NodeState | None = None,
    ) -> int:
        """Count nodes, optionally filtered by partition and/or state."""
        cmd = "sinfo -h -N -o '%N'"
        if partition:
            cmd += f" -p {shlex.quote(partition)}"
        if state is not None:
            # Map normalised state back to SLURM state filter
            slurm_state = {
                NodeState.IDLE: "idle",
                NodeState.ALLOCATED: "alloc",
                NodeState.MIXED: "mix",
                NodeState.DOWN: "down",
                NodeState.DRAINING: "drain",
                NodeState.DRAINED: "drained",
            }.get(state)
            if slurm_state:
                cmd += f" -t {slurm_state}"

        rc, out, err = self._ssh(cmd, quiet=True)
        if rc != 0:
            return 0
        unique = {n.strip() for n in out.splitlines() if n.strip()}
        return len(unique)

    # ── Resource Pool Operations ─────────────────────────────────────────

    def get_resource_pools(self) -> list[ResourcePool]:
        """Get all SLURM partitions as resource pools."""
        rc, out, err = self._ssh(
            "sinfo -h -o '%P|%a|%D|%C|%G'", quiet=True,
        )
        if rc != 0:
            logger.error("sinfo (partitions) failed: %s", err or out)
            return []

        pools: list[ResourcePool] = []
        seen: set[str] = set()
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) < 5:
                continue
            raw_name = parts[0].strip()
            is_default = raw_name.endswith("*")
            name = raw_name.rstrip("*")
            if name in seen:
                continue
            seen.add(name)

            avail = parts[1].strip()
            total_nodes = int(parts[2]) if parts[2].strip().isdigit() else 0

            # CPU field: "A/I/O/T" format (Allocated/Idle/Other/Total)
            cpus_field = parts[3].strip()
            total_cpus = 0
            if "/" in cpus_field:
                cpu_parts = cpus_field.split("/")
                if len(cpu_parts) >= 4 and cpu_parts[3].isdigit():
                    total_cpus = int(cpu_parts[3])

            # GPU from GRES
            gres = parts[4].strip()
            total_gpus = 0
            if gres and "gpu" in gres.lower():
                m = re.search(r"gpu(?::[^:]+)?:(\d+)", gres)
                if m:
                    total_gpus = int(m.group(1)) * total_nodes

            # Count available (idle) nodes for this partition
            idle_count = self.get_node_count(partition=name, state=NodeState.IDLE)

            pools.append(ResourcePool(
                name=name,
                total_nodes=total_nodes,
                available_nodes=idle_count,
                total_cpus=total_cpus,
                total_gpus=total_gpus,
                is_default=is_default,
                extra={"avail": avail, "gres": gres},
            ))

        return pools

    def get_default_pool(self) -> ResourcePool | None:
        """Get the default SLURM partition, wrapping ``_slurm.get_default_partition``."""
        rc, out, err = self._ssh('sinfo -h -o "%P"', quiet=True)
        if rc != 0:
            return None

        parts = [p.strip() for p in out.splitlines() if p.strip()]
        default_name: str | None = None
        for p in parts:
            if p.endswith("*"):
                default_name = p.rstrip("*")
                break
        if default_name is None and parts:
            default_name = parts[0].rstrip("*")
        if default_name is None:
            return None

        # Find full pool info
        pools = self.get_resource_pools()
        for pool in pools:
            if pool.name == default_name:
                return pool

        # Fallback: return a minimal ResourcePool
        return ResourcePool(name=default_name, is_default=True)

    # ── Job Operations ───────────────────────────────────────────────────

    def submit_job(
        self,
        script: str,
        name: str = "",
        partition: str | None = None,
        nodes: int = 1,
        **kwargs: Any,
    ) -> str:
        """Submit a SLURM job via ``sbatch``. Returns the job ID string.

        Args:
            script: Path to the job script on the remote host, OR the
                    script content to submit via ``sbatch --wrap``.
            name: Optional job name (``--job-name``).
            partition: Target partition (``-p``).
            nodes: Number of nodes to request (``-N``).
            **kwargs: Extra sbatch flags as key-value pairs. Keys are
                      long-option names without the ``--`` prefix
                      (e.g. ``time="01:00:00"``).
        """
        cmd_parts = ["sbatch"]
        if name:
            cmd_parts.append(f"--job-name={shlex.quote(name)}")
        if partition:
            cmd_parts.append(f"-p {shlex.quote(partition)}")
        if nodes > 1:
            cmd_parts.append(f"-N {nodes}")
        for key, value in kwargs.items():
            flag = key.replace("_", "-")
            cmd_parts.append(f"--{flag}={shlex.quote(str(value))}")

        # If the script looks like a path, submit it; otherwise use --wrap
        if "/" in script or script.endswith(".sh") or script.endswith(".sbatch"):
            cmd_parts.append(shlex.quote(script))
        else:
            cmd_parts.append(f"--wrap={shlex.quote(script)}")

        cmd = " ".join(cmd_parts)
        rc, out, err = self._ssh(cmd)
        if rc != 0:
            raise RuntimeError(f"sbatch failed (rc={rc}):\n{err or out}")

        # Parse job ID from "Submitted batch job 12345"
        m = re.search(r"Submitted batch job (\d+)", out)
        if not m:
            raise RuntimeError(f"Could not parse job ID from sbatch output:\n{out}")
        job_id = m.group(1)
        logger.info("Submitted SLURM job %s", job_id)
        return job_id

    def get_job(self, job_id: str) -> JobInfo | None:
        """Get job information via ``scontrol show job`` and ``sacct``."""
        rc, out, err = self._ssh(
            f"scontrol show job {shlex.quote(job_id)}", quiet=True,
        )

        if rc == 0 and out.strip():
            # Parse scontrol key=value output
            kv: dict[str, str] = {}
            for line in out.splitlines():
                for token in line.split():
                    if "=" in token:
                        k, _, v = token.partition("=")
                        kv[k] = v

            return JobInfo(
                job_id=job_id,
                name=kv.get("JobName", ""),
                state=_map_job_state(kv.get("JobState", "UNKNOWN")),
                node=kv.get("BatchHost", kv.get("NodeList", "")),
                partition=kv.get("Partition", ""),
                submit_time=kv.get("SubmitTime", ""),
                start_time=kv.get("StartTime", ""),
                end_time=kv.get("EndTime", ""),
                exit_code=self._parse_exit_code(kv.get("ExitCode", "")),
                extra={"scontrol": kv},
            )

        # Job may have left the queue — try sacct
        rc2, out2, err2 = self._ssh(
            f"sacct -j {shlex.quote(job_id)} "
            f"--format=JobID,JobName,State,NodeList,Partition,Submit,Start,End,ExitCode "
            f"--noheader --parsable2",
            quiet=True,
        )
        if rc2 != 0 or not out2.strip():
            return None

        # Take the first line (main job, not steps)
        for sacct_line in out2.splitlines():
            fields = sacct_line.strip().split("|")
            if len(fields) < 9:
                continue
            # Skip job steps (e.g. "12345.batch", "12345.0")
            if "." in fields[0]:
                continue
            return JobInfo(
                job_id=fields[0],
                name=fields[1],
                state=_map_job_state(fields[2]),
                node=fields[3],
                partition=fields[4],
                submit_time=fields[5],
                start_time=fields[6],
                end_time=fields[7],
                exit_code=self._parse_exit_code(fields[8]),
                extra={"source": "sacct"},
            )
        return None

    @staticmethod
    def _parse_exit_code(raw: str) -> int | None:
        """Parse SLURM exit code like '0:0' → 0."""
        if not raw:
            return None
        try:
            return int(raw.split(":")[0])
        except (ValueError, IndexError):
            return None

    def cancel_job(self, job_id: str) -> bool:
        """Cancel a SLURM job via ``scancel``."""
        rc, out, err = self._ssh(
            f"scancel {shlex.quote(job_id)}", quiet=True,
        )
        if rc != 0:
            logger.warning("scancel %s failed: %s", job_id, err or out)
            return False
        logger.info("Cancelled SLURM job %s", job_id)
        return True

    def wait_for_job(
        self,
        job_id: str,
        timeout: float = 1200.0,
        poll_interval: float = 5.0,
    ) -> JobInfo:
        """Wait for a SLURM job to complete.

        Mirrors the logic in ``benchmarks/_slurm.wait_for_completion``
        but returns a :class:`JobInfo` instead of raising on failure.
        """
        _TERMINAL_FAIL = {"FAILED", "CANCELLED", "NODE_FAIL", "TIMEOUT"}
        poll = poll_interval or self._poll_interval
        max_pending_sec = self._max_queue_min * 60
        start = time.time()

        while True:
            elapsed = time.time() - start
            if elapsed > timeout:
                self.cancel_job(job_id)
                raise TimeoutError(
                    f"Job {job_id} did not finish within {timeout}s — cancelled"
                )

            rc, out, _ = self._ssh(
                f'squeue -j {job_id} -h -o "%i %T %M %R" || true',
                quiet=True,
            )
            line = out.strip()

            if not line:
                # Job left the queue — check final state via sacct
                job = self.get_job(job_id)
                if job is None:
                    job = JobInfo(job_id=job_id, state=JobState.COMPLETED)
                if job.state in (JobState.FAILED, JobState.CANCELLED, JobState.TIMEOUT):
                    raise RuntimeError(
                        f"Job {job_id} ended with state: {job.state.value}"
                    )
                logger.info("Job %s finished (%s)", job_id, job.state.value)
                return job

            parts = line.split(None, 3)
            state = parts[1] if len(parts) > 1 else "UNKNOWN"

            if state in ("PENDING", "CONFIGURING") and elapsed > max_pending_sec:
                self.cancel_job(job_id)
                raise TimeoutError(
                    f"Job {job_id} stuck in {state} > {self._max_queue_min} min — cancelled"
                )

            time.sleep(poll)

    def get_job_output(self, job_id: str) -> tuple[str, str]:
        """Get stdout and stderr of a completed SLURM job.

        Attempts to read the default SLURM output files
        (``slurm-<jobid>.out``) from the remote working directory.
        """
        stdout = ""
        stderr = ""

        # Try standard slurm output file
        rc, out, _ = self._ssh(
            f"cat {self._remote_dir}/slurm-{job_id}.out 2>/dev/null || true",
            quiet=True,
        )
        if rc == 0:
            stdout = out

        # Try stderr file if separate
        rc2, err_out, _ = self._ssh(
            f"cat {self._remote_dir}/slurm-{job_id}.err 2>/dev/null || true",
            quiet=True,
        )
        if rc2 == 0:
            stderr = err_out

        return stdout, stderr

    # ── Remote Execution ─────────────────────────────────────────────────

    def run_command(
        self,
        command: str,
        node: str | None = None,
        timeout: float = 30.0,
    ) -> CommandResult:
        """Run a command on the head node or a specific node."""
        t0 = time.time()
        if node:
            rc, out, err = self._ssh_on_node(
                node, command, timeout=int(timeout), quiet=False,
            )
        else:
            rc, out, err = self._ssh(
                command, timeout=int(timeout), quiet=False,
            )
        duration = time.time() - t0
        return CommandResult(
            exit_code=rc,
            stdout=out,
            stderr=err,
            host=node or self._controller,
            duration=duration,
        )

    def run_command_on_nodes(
        self,
        command: str,
        nodes: list[str],
        timeout: float = 30.0,
    ) -> dict[str, CommandResult]:
        """Run a command on multiple nodes in parallel."""
        t0 = time.time()
        raw = self._ssh_parallel(
            [(n, command) for n in nodes],
            timeout=int(timeout),
        )
        results: dict[str, CommandResult] = {}
        for node, (rc, out, err) in raw.items():
            results[node] = CommandResult(
                exit_code=rc,
                stdout=out,
                stderr=err,
                host=node,
                duration=time.time() - t0,
            )
        return results

    # ── File Operations ──────────────────────────────────────────────────

    def upload_file(
        self,
        local_path: str,
        remote_path: str,
        node: str | None = None,
    ) -> bool:
        """Upload a file to the cluster via SCP.

        Wraps ``benchmarks/_slurm.upload_script`` logic.
        """
        from benchmarks._slurm import dos2unix, run_local

        try:
            dos2unix(local_path)
        except FileNotFoundError:
            logger.error("Local file not found: %s", local_path)
            return False

        target = node or self._controller
        rc, _, err = run_local(["scp", local_path, f"{target}:{remote_path}"])
        if rc != 0:
            logger.error("SCP upload failed: %s", err)
            return False

        # chmod +x if it looks like a script
        if remote_path.endswith((".sh", ".sbatch")):
            self._ssh(f"chmod 755 {shlex.quote(remote_path)}", host=target, quiet=True)

        return True

    def download_file(
        self,
        remote_path: str,
        local_path: str,
        node: str | None = None,
    ) -> bool:
        """Download a file from the cluster via SCP.

        Wraps ``ssh_utils.scp_from``.
        """
        from ssh_utils import scp_from

        host = node or self._controller
        try:
            scp_from(
                host, remote_path, local_path,
                via=self._controller if node else None,
            )
            return True
        except RuntimeError:
            logger.error("SCP download failed: %s:%s", host, remote_path)
            return False

    # ── Health / Status ──────────────────────────────────────────────────

    def is_healthy(self) -> bool:
        """Check if the SLURM controller is reachable and sinfo works."""
        rc, out, _ = self._ssh("sinfo --version", quiet=True)
        return rc == 0 and "slurm" in out.lower()

    def get_cluster_info(self) -> dict[str, Any]:
        """Get SLURM cluster metadata."""
        info: dict[str, Any] = {
            "type": self.cluster_type.value,
            "controller": self._controller,
            "remote_dir": self._remote_dir,
        }

        # SLURM version
        rc, out, _ = self._ssh("sinfo --version", quiet=True)
        if rc == 0:
            info["slurm_version"] = out.strip()

        # Cluster name from scontrol
        rc2, out2, _ = self._ssh(
            "scontrol show config | grep ClusterName", quiet=True,
        )
        if rc2 == 0:
            m = re.search(r"ClusterName\s*=\s*(\S+)", out2)
            if m:
                info["cluster_name"] = m.group(1)

        # Node count
        rc3, out3, _ = self._ssh("sinfo -h -N -o '%N' | sort -u | wc -l", quiet=True)
        if rc3 == 0 and out3.strip().isdigit():
            info["total_nodes"] = int(out3.strip())

        return info

    # ── Enriched Operations (BCM-inspired) ───────────────────────────────

    def drain_node(self, node_name: str, reason: str = "") -> bool:
        """Drain a SLURM node via ``scontrol``."""
        reason = reason or "Drained via provider API"
        cmd = (
            f"scontrol update NodeName={shlex.quote(node_name)} "
            f"State=DRAIN Reason={shlex.quote(reason)}"
        )
        rc, out, err = self._ssh(cmd, quiet=True)
        if rc != 0:
            logger.error("drain_node(%s) failed: %s", node_name, err or out)
            return False
        logger.info("Drained node %s: %s", node_name, reason)
        return True

    def resume_node(self, node_name: str) -> bool:
        """Resume a drained SLURM node via ``scontrol``."""
        cmd = (
            f"scontrol update NodeName={shlex.quote(node_name)} "
            f"State=RESUME"
        )
        rc, out, err = self._ssh(cmd, quiet=True)
        if rc != 0:
            logger.error("resume_node(%s) failed: %s", node_name, err or out)
            return False
        logger.info("Resumed node %s", node_name)
        return True

    def get_gpu_info(self, node: str | None = None) -> list[GPUInfo]:
        """Query per-GPU telemetry via ``nvidia-smi`` on a node."""
        cmd = (
            "nvidia-smi "
            "--query-gpu=index,name,memory.total,memory.used,"
            "utilization.gpu,temperature.gpu,power.draw,power.limit,"
            "driver_version,pci.bus_id,ecc.errors.corrected.aggregate.total "
            "--format=csv,noheader,nounits"
        )
        if node:
            rc, out, err = self._ssh_on_node(node, cmd, timeout=15, quiet=True)
        else:
            rc, out, err = self._ssh(cmd, timeout=15, quiet=True)

        if rc != 0 or not out.strip():
            return []

        gpus: list[GPUInfo] = []
        for line in out.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 9:
                continue
            try:
                gpus.append(GPUInfo(
                    index=int(parts[0]),
                    name=parts[1],
                    memory_total_mb=int(parts[2]) if parts[2] not in ("[N/A]", "") else 0,
                    memory_used_mb=int(parts[3]) if parts[3] not in ("[N/A]", "") else 0,
                    utilization_percent=float(parts[4]) if parts[4] not in ("[N/A]", "") else 0.0,
                    temperature_c=float(parts[5]) if parts[5] not in ("[N/A]", "") else 0.0,
                    power_draw_w=float(parts[6]) if parts[6] not in ("[N/A]", "") else 0.0,
                    power_limit_w=float(parts[7]) if parts[7] not in ("[N/A]", "") else 0.0,
                    driver_version=parts[8],
                    pci_bus_id=parts[9] if len(parts) > 9 else "",
                    ecc_errors=int(parts[10]) if len(parts) > 10 and parts[10] not in ("[N/A]", "") else 0,
                ))
            except (ValueError, IndexError) as exc:
                logger.debug("Skipping unparseable nvidia-smi line: %s (%s)", line, exc)
        return gpus

"""
Shared SLURM / SSH / SCP helpers used by all benchmark launchers.

Previously duplicated across submit_stream.py, submit_hpl.py,
submit_stress_test.py, and submit_healthcheck.py.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

try:
    from settings import SLURM_CONTROLLER, SLURM_REMOTE_DIR, SSH_TIMEOUT
    REMOTE_HOST: str = SLURM_CONTROLLER
    REMOTE_DIR: str = SLURM_REMOTE_DIR
except ImportError:
    _controller = os.environ.get("HPC_SLURM_CONTROLLER", "")
    if not _controller:
        logger.warning(
            "settings.SLURM_CONTROLLER not found and HPC_SLURM_CONTROLLER env var "
            "is not set; SLURM commands will fail until a controller is configured"
        )
    REMOTE_HOST = _controller
    REMOTE_DIR = "/root/slurm_jobs"
    SSH_TIMEOUT = 60
POLL_EVERY_SEC: int = 5
MAX_QUEUE_MIN: int = 20


# ── Local / SSH command execution ────────────────────────────────────────

def run_local(cmd: str | list[str], quiet: bool = False, timeout: int = 300) -> tuple[int, str, str]:
    """Run a command locally, returning (rc, stdout, stderr)."""
    printable: str = cmd if isinstance(cmd, str) else " ".join(cmd)
    if not quiet:
        logger.debug("[local] %s", printable)
    try:
        res = subprocess.run(
            cmd if isinstance(cmd, list) else shlex.split(cmd),
            capture_output=True, text=True, timeout=timeout,
        )
        return res.returncode, res.stdout, res.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"Command timed out after {timeout}s: {printable}"


def run_ssh(remote_cmd: str, host: str = REMOTE_HOST, timeout: int | None = None,
            quiet: bool = False, retries: int = 2, backoff: int = 2) -> tuple[int, str, str]:
    """Run *remote_cmd* on *host* via SSH with retry."""
    if timeout is None:
        timeout = SSH_TIMEOUT
    wrapped: str = f'bash -lc {shlex.quote(remote_cmd)}'
    cmd: list[str] = [
        "ssh", "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=15",
        "-o", "StrictHostKeyChecking=no",
        host, wrapped,
    ]
    if not quiet:
        printable: str = " ".join(cmd)
        logger.debug("[ssh] %s", printable)
    last_err: str = ""
    for attempt in range(retries + 1):
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if res.returncode == 0 or attempt == retries:
                if res.returncode == 0:
                    logger.debug("[ssh] command succeeded (attempt %d/%d)",
                                 attempt + 1, retries + 1)
                else:
                    logger.warning("[ssh] command failed after %d attempts: rc=%d",
                                   retries + 1, res.returncode)
                return res.returncode, res.stdout, res.stderr
            last_err = res.stderr
        except subprocess.TimeoutExpired:
            last_err = f"SSH timed out after {timeout}s"
        if attempt < retries:
            wait: int = backoff ** attempt
            logger.debug("SSH retry %d/%d in %ds: %s", attempt + 1, retries, wait, last_err)
            time.sleep(wait)
    return -1, "", last_err


def scp_from_node(node: str, remote_path: str, local_path: str | Path) -> None:
    """SCP a file from *node* to *local_path*."""
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = [
        "scp",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "BatchMode=yes",
        f"{node}:{remote_path}", str(local_path),
    ]
    rc, out, err = run_local(cmd)
    if rc != 0:
        raise RuntimeError(f"SCP failed for {node}:{remote_path} -> {local_path}\n{err}")


# ── SLURM helpers ────────────────────────────────────────────────────────

def parse_job_id(output: str) -> str:
    """Extract the numeric job ID from sbatch output."""
    m = re.search(r"Submitted batch job (\d+)", output)
    if not m:
        raise RuntimeError(f"Could not parse job ID from:\n{output}")
    return m.group(1)


def dos2unix(path: str | Path) -> None:
    """Convert Windows line-endings to Unix."""
    p: Path = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"{path} not found")
    content: bytes = p.read_bytes()
    p.write_bytes(content.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))


def get_default_partition(host: str = REMOTE_HOST) -> str | None:
    """Return the default (or first) SLURM partition name."""
    rc, out, err = run_ssh('sinfo -h -o "%P"', host=host)
    if rc != 0:
        raise RuntimeError(f"Failed to query partitions:\n{err}")
    parts: list[str] = [p.strip() for p in out.splitlines() if p.strip()]
    for p in parts:
        if p.endswith("*"):
            return p.rstrip("*")
    return parts[0].rstrip("*") if parts else None


def get_idle_node_count(partition: str, host: str = REMOTE_HOST, cap: int | None = None) -> int:
    """Return number of idle nodes in *partition*."""
    rc, out, err = run_ssh(
        f"sinfo -h -p {shlex.quote(partition)} -t idle -N -o %N",
        host=host,
    )
    if rc != 0:
        raise RuntimeError(f"sinfo failed:\n{err or out}")
    nodes: list[str] = sorted(set(n.strip() for n in out.splitlines() if n.strip()))
    count: int = len(nodes)
    return min(count, cap) if cap else count


def get_idle_nodes(partition: str, host: str = REMOTE_HOST) -> list[str]:
    """Return sorted list of idle node hostnames in *partition*."""
    rc, out, err = run_ssh(
        f"sinfo -h -p {shlex.quote(partition)} -t idle -N -o %N",
        host=host,
    )
    if rc != 0:
        raise RuntimeError(f"sinfo (idle nodes) failed:\n{err or out}")
    return sorted(set(n.strip() for n in out.splitlines() if n.strip()))


def get_batch_host(job_id: str, host: str = REMOTE_HOST) -> str:
    """Return the BatchHost for a completed SLURM job."""
    rc, out, err = run_ssh(f"scontrol show job {job_id}", host=host)
    for line in out.splitlines():
        if "BatchHost=" in line:
            return line.split("BatchHost=")[1].split()[0]
    raise RuntimeError(f"Could not detect BatchHost for job {job_id}")


def wait_for_completion(job_id: str, label: str = "JOB", host: str = REMOTE_HOST,
                        poll_sec: int = POLL_EVERY_SEC, max_queue_min: int = MAX_QUEUE_MIN) -> None:
    """Poll squeue until *job_id* disappears (i.e. finishes)."""
    _TERMINAL_FAIL_STATES: set[str] = {"FAILED", "CANCELLED", "NODE_FAIL", "TIMEOUT"}
    start: float = time.time()
    while True:
        rc, out, _ = run_ssh(
            f'squeue -j {job_id} -h -o "%i %T %M %R" || true',
            host=host,
        )
        line: str = out.strip()
        if not line:
            # Job left the queue – check sacct for terminal failure states
            rc2, sacct_out, _ = run_ssh(
                f"sacct -j {job_id} --format=State --noheader --parsable2",
                host=host, quiet=True,
            )
            if rc2 == 0:
                states: set[str] = {s.strip() for s in sacct_out.splitlines() if s.strip()}
                failed: set[str] = states & _TERMINAL_FAIL_STATES
                if failed:
                    raise RuntimeError(
                        f"Job {job_id} ended with state(s): {', '.join(sorted(failed))}"
                    )
            logger.info("[%s %s] Finished", label, job_id)
            return
        parts: list[str] = line.split(None, 3)
        state: str = parts[1] if len(parts) > 1 else "UNKNOWN"
        elapsed: str = parts[2] if len(parts) > 2 else "-"
        reason: str = parts[3] if len(parts) > 3 else "-"
        logger.debug("[%s %s] State=%s Elapsed=%s Reason=%s", label, job_id, state, elapsed, reason)
        if state in ("PENDING", "CONFIGURING") and (time.time() - start) / 60.0 > max_queue_min:
            run_ssh(f"scancel {job_id}", host=host, quiet=True)
            raise TimeoutError(
                f"Job stuck in {state} > {max_queue_min} min – cancelled via scancel"
            )
        time.sleep(poll_sec)


def upload_script(local_script: str | Path, host: str = REMOTE_HOST,
                  remote_dir: str = REMOTE_DIR) -> str:
    """dos2unix, scp upload, chmod +x. Returns remote path."""
    dos2unix(str(local_script))
    remote_path: str = f"{remote_dir}/{Path(local_script).name}"
    logger.info("Uploading script %s -> %s:%s", local_script, host, remote_path)
    rc, out, err = run_local(
        ["scp", str(local_script), f"{host}:{remote_path}"]
    )
    if rc != 0:
        raise RuntimeError(f"SCP upload failed for {local_script}:\n{err}")
    run_ssh(f"chmod 755 {shlex.quote(remote_path)}", host=host)
    logger.debug("Script uploaded and chmod'd: %s", remote_path)
    return remote_path


def ensure_remote_dir(host: str = REMOTE_HOST, remote_dir: str = REMOTE_DIR) -> None:
    """Create the remote working directory if needed."""
    rc, out, err = run_ssh(
        f"mkdir -p {shlex.quote(remote_dir)} && echo OK",
        host=host,
    )
    if rc != 0 or "OK" not in out:
        raise RuntimeError(f"Failed to prepare remote dir {remote_dir}:\n{err or out}")


def save_result_json(benchmark_type: str, job_id: str, data: dict[str, Any],
                     outputs_dir: str | Path | None = None) -> Path:
    """Save benchmark result JSON and update latest symlink.

    Args:
        benchmark_type: e.g. "stress", "stream", "hpl", "health"
        job_id: SLURM job ID string
        data: dict to serialize
        outputs_dir: Path to outputs dir (defaults to settings.OUTPUTS_DIR)

    Returns:
        Path to the written file
    """
    import shutil

    from settings import OUTPUTS_DIR

    out_dir: Path = Path(outputs_dir) if outputs_dir else OUTPUTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    filename: str = f"{benchmark_type}_{job_id}.json"
    filepath: Path = out_dir / filename
    filepath.write_text(json.dumps(data, indent=2, default=str))
    logger.debug("Wrote %d bytes to %s", filepath.stat().st_size, filepath)

    # Update latest pointer
    latest: Path = out_dir / f"latest_{benchmark_type}.json"
    shutil.copy2(filepath, latest)

    logger.info("Saved %s result: %s", benchmark_type, filepath)
    return filepath

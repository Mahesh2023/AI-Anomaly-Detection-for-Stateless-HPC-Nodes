"""
Shared helpers for NVIDIA HPC-Benchmarks container operations.

This module targets the official nvcr.io/nvidia/hpc-benchmarks container
image and provides utilities for detecting container runtimes, building
SLURM job scripts, submitting jobs, fetching outputs, and persisting
benchmark results as JSON.

Supports both pyxis/enroot (``--container-image``) and Apptainer/Singularity
(``apptainer exec --nv``) container runtimes, and provides RoCE/RDMA
environment helpers for high-speed interconnects (UCX, NCCL, NVSHMEM).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from settings import NVIDIA_HPC_IMAGE, OUTPUTS_DIR  # noqa: F401 — re-exported

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_batch_host,
    get_default_partition,
    parse_job_id,
    run_ssh,
    scp_from_node,
    wait_for_completion,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# NVIDIA_HPC_IMAGE is imported from settings and re-exported for other benchmark modules.

LOCAL_OUT_DIR = OUTPUTS_DIR

# Container runtimes that use the ``apptainer exec`` / ``singularity exec``
# invocation pattern (as opposed to the pyxis ``--container-image`` flag).
_APPTAINER_RUNTIMES = frozenset({"apptainer", "singularity"})

# ---------------------------------------------------------------------------
# RoCE / RDMA environment helpers
# ---------------------------------------------------------------------------

# Default RoCE/RDMA environment variables based on Belton cluster best practices.
# These configure UCX, NCCL, and NVSHMEM for RDMA over Converged Ethernet.
_DEFAULT_ROCE_ENV: dict[str, str] = {
    # UCX
    "UCX_NET_DEVICES": "mlx5_1:1",
    "UCX_IB_GID_INDEX": "1",
    "UCX_TLS": "rc_mlx5,dc_mlx5,ud_mlx5,sm,self,cuda_copy,cuda_ipc",
    "UCX_SOCKADDR_TLS_PRIORITY": "rdmacm,tcp",
    "UCX_MAX_RNDV_RAILS": "1",
    "UCX_LOG_LEVEL": "info",
    "UCX_VFS_ENABLE": "n",
    "UCX_WARN_UNUSED_ENV_VARS": "n",
    # NCCL
    "NCCL_IB_HCA": "mlx5_1",
    "NCCL_IB_GID_INDEX": "1",
    "NCCL_DEBUG": "INFO",
    "NCCL_DEBUG_SUBSYS": "NET,INIT,IB",
    # NVSHMEM
    "NVSHMEM_IB_DEVICES": "mlx5_1",
    "NVSHMEM_IB_GID_INDEX": "1",
    # CUDA
    "CUDA_VISIBLE_DEVICES": "0,1,2,3",
}


def build_roce_env(overrides=None, ib_device=None, gid_index=None,
                   gpu_devices=None):
    """Build RoCE/RDMA environment variable dict.

    Parameters
    ----------
    overrides : dict or None
        Key-value pairs that override any defaults.
    ib_device : str or None
        IB HCA device name (e.g. ``"mlx5_1"``).  Sets UCX_NET_DEVICES,
        NCCL_IB_HCA, and NVSHMEM_IB_DEVICES.
    gid_index : str or int or None
        GID index for RoCE v2 (e.g. ``1``).
    gpu_devices : str or None
        CUDA_VISIBLE_DEVICES string (e.g. ``"0,1,2,3"``).

    Returns
    -------
    dict[str, str]
        Environment variables ready to be exported.
    """
    env = dict(_DEFAULT_ROCE_ENV)
    if ib_device is not None:
        env["UCX_NET_DEVICES"] = f"{ib_device}:1"
        env["NCCL_IB_HCA"] = ib_device
        env["NVSHMEM_IB_DEVICES"] = ib_device
    if gid_index is not None:
        gid = str(gid_index)
        env["UCX_IB_GID_INDEX"] = gid
        env["NCCL_IB_GID_INDEX"] = gid
        env["NVSHMEM_IB_GID_INDEX"] = gid
    if gpu_devices is not None:
        env["CUDA_VISIBLE_DEVICES"] = gpu_devices
    if overrides:
        env.update(overrides)
    return env


def format_env_exports(env):
    """Format an env dict as bash ``export`` statements.

    >>> format_env_exports({"FOO": "bar"})
    'export FOO="bar"'
    """
    return "\n".join(f'export {k}="{v}"' for k, v in sorted(env.items()))


# ---------------------------------------------------------------------------
# Runtime / hardware detection
# ---------------------------------------------------------------------------


def detect_container_runtime():
    """Detect the first available container runtime on the SLURM controller.

    Detection order: pyxis/enroot, apptainer, singularity, podman, docker.
    Returns one of: ``"enroot"``, ``"apptainer"``, ``"singularity"``,
    ``"podman"``, ``"docker"``.
    """
    # Check for pyxis plugin first (implies enroot)
    rc, out, _ = run_ssh(
        "srun --help 2>&1 | grep -q -- --container-image && echo yes || echo no",
        quiet=True,
    )
    if out.strip() == "yes":
        logger.info("Detected Pyxis SLURM plugin (enroot)")
        return "enroot"

    for rt in ("enroot", "apptainer", "singularity", "podman", "docker"):
        rc, out, _ = run_ssh(f"command -v {rt} >/dev/null 2>&1 && echo found || echo missing",
                             quiet=True)
        if out.strip() == "found":
            logger.info("Detected container runtime: %s", rt)
            return rt

    logger.warning("No container runtime detected, defaulting to pyxis/enroot")
    return "enroot"


def detect_arch():
    """Return the CPU architecture of the SLURM controller node."""
    rc, out, _ = run_ssh("uname -m", quiet=True)
    arch = out.strip() if rc == 0 and out.strip() else "aarch64"
    logger.info("Detected architecture: %s", arch)
    return arch


def get_gpu_count_per_node():
    """Detect number of GPUs on a cluster node via nvidia-smi. Defaults to 4."""
    rc, out, _ = run_ssh("nvidia-smi -L 2>/dev/null | wc -l", quiet=True)
    try:
        count = int(out.strip())
        return max(count, 1)
    except (ValueError, TypeError):
        return 4


# ---------------------------------------------------------------------------
# SLURM command builders
# ---------------------------------------------------------------------------


def build_srun_prefix(nodes=1, ntasks_per_node=None, gpus_per_node=None,
                      container_image=None, extra_args=None,
                      container_runtime=None, bind_mounts=None):
    """Build an srun command prefix for containerised SLURM jobs.

    Parameters
    ----------
    container_runtime : str or None
        ``"enroot"`` uses ``--container-image`` (pyxis).
        ``"apptainer"`` / ``"singularity"`` wraps the command with
        ``apptainer exec --nv``.  ``None`` uses pyxis-style.
    bind_mounts : list[str] or None
        Bind-mount specs for Apptainer/Singularity (e.g.
        ``["/host/path:/container/path"]``).
    """
    if ntasks_per_node is None and gpus_per_node is not None:
        ntasks_per_node = gpus_per_node

    parts = ["srun", f"-N {nodes}"]
    if ntasks_per_node is not None:
        parts.append(f"--ntasks-per-node={ntasks_per_node}")
    if gpus_per_node is not None:
        parts.append(f"--gres=gpu:{gpus_per_node}")
    parts.append("--mpi=pmix")
    if extra_args:
        if isinstance(extra_args, list):
            parts += extra_args
        else:
            parts.append(extra_args)

    is_apptainer = container_runtime in _APPTAINER_RUNTIMES
    if is_apptainer and container_image:
        # Apptainer / Singularity: append ``<runtime> exec --nv`` after srun
        rt_cmd = container_runtime or "apptainer"
        appt_parts = [rt_cmd, "exec", "--nv"]
        if bind_mounts:
            for bm in bind_mounts:
                appt_parts += ["-B", bm]
        appt_parts.append(container_image)
        parts.append(" ".join(appt_parts))
    elif container_image:
        # Pyxis / enroot: use SLURM plugin flag
        parts.insert(-0, "--cpu-bind=none")
        parts.append(f"--container-image={container_image}")

    return " ".join(parts)


def build_sbatch_script(job_name, nodes, ntasks_per_node, command,
                        container_image=None, partition=None,
                        time_limit="01:00:00", gpus_per_node=None,
                        env_vars=None, extra_sbatch=None,
                        container_runtime=None, roce_env=False):
    """Generate a complete sbatch submission script.

    Parameters
    ----------
    container_runtime : str or None
        When ``"apptainer"`` / ``"singularity"``, the container image is
        **not** added as an ``#SBATCH --container-image`` directive; instead
        the user command is expected to invoke Apptainer directly.
    roce_env : bool or dict
        If ``True``, prepend default RoCE/RDMA environment exports.
        If a dict, use it as overrides for ``build_roce_env()``.
    """
    if partition is None:
        partition = get_default_partition()

    is_apptainer = container_runtime in _APPTAINER_RUNTIMES

    lines = ["#!/bin/bash"]
    lines.append(f"#SBATCH --job-name={job_name}")
    lines.append(f"#SBATCH -N {nodes}")
    lines.append(f"#SBATCH --ntasks-per-node={ntasks_per_node}")
    lines.append(f"#SBATCH --time={time_limit}")
    if partition:
        lines.append(f"#SBATCH --partition={partition}")
    if gpus_per_node is not None:
        lines.append(f"#SBATCH --gpus-per-node={gpus_per_node}")
    lines.append(f"#SBATCH --output={REMOTE_DIR}/slurm-%j.out")
    lines.append(f"#SBATCH --error={REMOTE_DIR}/slurm-%j.err")
    lines.append("#SBATCH --exclusive")
    # Only add container-image directive for pyxis/enroot runtimes
    if container_image and not is_apptainer:
        lines.append(f"#SBATCH --container-image={container_image}")
    if extra_sbatch:
        for s in extra_sbatch:
            lines.append(f"#SBATCH {s}")
    lines.append("")
    lines.append("set -euo pipefail")
    lines.append("")

    # RoCE/RDMA environment block
    if roce_env:
        overrides = roce_env if isinstance(roce_env, dict) else None
        renv = build_roce_env(overrides=overrides)
        lines.append("# ===== RoCE / RDMA environment =====")
        lines.append(format_env_exports(renv))
        lines.append("")

    if env_vars:
        for k, v in env_vars.items():
            lines.append(f'export {k}="{v}"')
        lines.append("")
    lines.append(f'echo "=== NVIDIA Benchmark: {job_name} ==="')
    lines.append('echo "Nodes: $SLURM_JOB_NUM_NODES  Tasks: $SLURM_NTASKS"')
    lines.append('echo "Start: $(date -u +%Y-%m-%dT%H:%M:%SZ)"')
    lines.append('echo "---"')
    lines.append("")
    lines.append(command)
    lines.append("")
    lines.append('echo "---"')
    lines.append('echo "End: $(date -u +%Y-%m-%dT%H:%M:%SZ)"')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Job lifecycle helpers
# ---------------------------------------------------------------------------


def upload_sbatch_script(script_content, remote_name):
    """Write script to SLURM controller and return its remote path."""
    ensure_remote_dir()
    remote_path = f"{REMOTE_DIR}/{remote_name}"
    delimiter = "_NVIDIA_BENCH_EOF_"
    rc, _, err = run_ssh(
        f"cat > {remote_path} << '{delimiter}'\n{script_content}\n{delimiter}",
        timeout=15,
    )
    if rc != 0:
        raise RuntimeError(f"Failed to upload {remote_name}: {err}")
    run_ssh(f"chmod +x {remote_path}", quiet=True)
    return remote_path


def submit_and_wait(remote_script, label="NVIDIA"):
    """Submit an sbatch script and block until the job completes. Returns job_id."""
    rc, out, err = run_ssh(f"sbatch {remote_script}")
    if rc != 0:
        raise RuntimeError(f"sbatch failed: {err}\n{out}")
    job_id = parse_job_id(out)
    logger.info("[%s] Submitted job %s", label, job_id)
    wait_for_completion(job_id, label=label, poll_sec=5)
    logger.info("[%s] Job %s completed", label, job_id)
    return job_id


def fetch_job_output(job_id, label="nvidia"):
    """Fetch stdout/stderr for a completed job. Returns (stdout_text, stderr_text)."""
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    node = get_batch_host(job_id)

    stdout_remote = f"{REMOTE_DIR}/slurm-{job_id}.out"
    stderr_remote = f"{REMOTE_DIR}/slurm-{job_id}.err"
    local_stdout = LOCAL_OUT_DIR / f"{label}_job{job_id}.out"
    local_stderr = LOCAL_OUT_DIR / f"{label}_job{job_id}.err"

    stdout_text, stderr_text = "", ""
    try:
        scp_from_node(node, stdout_remote, str(local_stdout))
        stdout_text = local_stdout.read_text(errors="replace")
        logger.info("[%s] Fetched stdout -> %s", label, local_stdout)
    except Exception as e:
        logger.error("[%s] Failed to fetch stdout: %s", label, e)
    try:
        scp_from_node(node, stderr_remote, str(local_stderr))
        stderr_text = local_stderr.read_text(errors="replace")
    except Exception:
        pass
    return stdout_text, stderr_text


# ---------------------------------------------------------------------------
# Result persistence
# ---------------------------------------------------------------------------


def save_benchmark_json(data, prefix, job_id=None):
    """Save benchmark results as JSON. Returns the file path."""
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = f"_job{job_id}" if job_id else f"_{ts}"
    fname = f"{prefix}{suffix}.json"
    path = LOCAL_OUT_DIR / fname
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")
    # Also write latest
    latest = LOCAL_OUT_DIR / f"latest_{prefix}.json"
    latest.write_text(json.dumps(data, indent=2, default=str) + "\n")
    logger.info("Saved %s", path)
    return str(path)

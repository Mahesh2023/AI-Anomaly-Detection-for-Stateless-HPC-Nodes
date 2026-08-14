"""NVIDIA HPL-MxP (Mixed-Precision Linpack) via hpc-benchmarks container.

Uses hpl-mxp.sh (GPU) or hpl-mxp-aarch64.sh (CPU-only).
"""
from __future__ import annotations

import math
import re

from ._slurm import get_default_partition, get_idle_node_count, run_ssh
from .nvidia_common import (
    NVIDIA_HPC_IMAGE,
    build_sbatch_script,
    build_srun_prefix,
    detect_arch,
    fetch_job_output,
    get_gpu_count_per_node,
    save_benchmark_json,
    submit_and_wait,
    upload_sbatch_script,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_GPU_MEM_GIB = {
    "gb200": 192.0,   # NVIDIA GB200 Blackwell (Belton cluster)
    "gh200": 96.0,    # NVIDIA GH200 Grace Hopper
    "b200": 192.0,    # B200 standalone
    "h200": 141.0,    # H200
    "h100": 80.0,
    "a100": 80.0,
}


def _compute_grid(total):
    """Near-square P x Q grid where P <= Q and P*Q == total."""
    p = int(math.isqrt(total))
    while p >= 1:
        if total % p == 0:
            return p, total // p
        p -= 1
    return 1, total


def _auto_problem_size(total_gpus, mem_per_gpu_gib=80.0, nb=2048):
    """Estimate largest N fitting ~80% of aggregate GPU memory."""
    total_bytes = total_gpus * mem_per_gpu_gib * (1024 ** 3) * 0.80
    n = int(math.sqrt(total_bytes / 8.0))
    n = (n // nb) * nb
    return max(n, nb)


def _detect_gpu_mem_gib(arch):
    """Guess per-GPU memory from architecture string."""
    lower = arch.lower()
    for key, mem in _GPU_MEM_GIB.items():
        if key in lower:
            return mem
    # Try nvidia-smi as fallback
    try:
        rc, out, _ = run_ssh(
            "nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits "
            "2>/dev/null | head -1", quiet=True)
        if rc == 0 and out.strip():
            return float(out.strip()) / 1024.0  # MiB -> GiB
    except Exception:
        pass
    return 80.0


# ---------------------------------------------------------------------------
# Output parser
# ---------------------------------------------------------------------------

def parse_hpl_mxp_output(text):
    """Parse HPL-MxP output.

    Returns dict with: n, nb, nprow, npcol, gflops, residual_check, raw_output.
    """
    result = {
        "n": None, "nb": None, "nprow": None, "npcol": None,
        "gflops": None, "residual_check": "UNKNOWN",
        "raw_output": text[:2000] if text else "",
    }

    # Gflop/s
    m = re.search(r"([\d.]+(?:[eE][+-]?\d+)?)\s*(?:Gflop/s|GFLOP/s|Gflops)", text)
    if m:
        result["gflops"] = float(m.group(1))

    # Problem parameters
    m = re.search(r"\bN\s*[=:]\s*(\d+)", text)
    if m:
        result["n"] = int(m.group(1))
    m = re.search(r"\bNB\s*[=:]\s*(\d+)", text)
    if m:
        result["nb"] = int(m.group(1))

    # Process grid
    m = re.search(r"P\s*[=:]\s*(\d+)\s+Q\s*[=:]\s*(\d+)", text)
    if m:
        result["nprow"], result["npcol"] = int(m.group(1)), int(m.group(2))
    else:
        mr = re.search(r"nprow\s*[=:]\s*(\d+)", text, re.IGNORECASE)
        mc = re.search(r"npcol\s*[=:]\s*(\d+)", text, re.IGNORECASE)
        if mr:
            result["nprow"] = int(mr.group(1))
        if mc:
            result["npcol"] = int(mc.group(1))

    if re.search(r"\bPASSED\b", text):
        result["residual_check"] = "PASSED"
    elif re.search(r"\bFAILED\b", text):
        result["residual_check"] = "FAILED"

    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_nvidia_hplmxp(nodes=None, gpus_per_node=None, n=None, nb=2048,
                      container_image=None, time_limit="01:00:00"):
    """Run NVIDIA HPL-MxP benchmark. Returns parsed results dict."""
    partition = get_default_partition()
    arch = detect_arch()

    if nodes is None:
        nodes = max(get_idle_node_count(partition), 1)
    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()

    image = container_image or NVIDIA_HPC_IMAGE
    has_gpu = gpus_per_node > 0
    total_gpus = nodes * (gpus_per_node if has_gpu else 1)

    nprow, npcol = _compute_grid(total_gpus)

    if n is None:
        mem = _detect_gpu_mem_gib(arch) if has_gpu else 64.0
        n = _auto_problem_size(total_gpus, mem, nb)

    if has_gpu:
        gpu_aff = ":".join(str(i) for i in range(gpus_per_node))
        bench_cmd = (
            f"./hpl-mxp.sh --n {n} --nb {nb}"
            f" --nprow {nprow} --npcol {npcol} --nporder row"
            f" --gpu-affinity {gpu_aff}"
        )
        ntasks_per_node = gpus_per_node
    else:
        bench_cmd = (
            f"./hpl-mxp-aarch64.sh --n {n} --nb {nb}"
            f" --nprow {nprow} --npcol {npcol} --nporder row"
        )
        ntasks_per_node = 1

    srun = build_srun_prefix(
        nodes=nodes, ntasks_per_node=ntasks_per_node,
        gpus_per_node=gpus_per_node if has_gpu else None,
        container_image=image,
    )
    command = f"{srun} {bench_cmd}"

    script = build_sbatch_script(
        job_name="nvidia-hpl-mxp", nodes=nodes,
        ntasks_per_node=ntasks_per_node, command=command,
        partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node if has_gpu else None,
    )

    remote = upload_sbatch_script(script, "nvidia_hplmxp.sbatch")
    job_id = submit_and_wait(remote, label="HPL-MxP")
    stdout, _ = fetch_job_output(job_id, label="hplmxp")

    results = parse_hpl_mxp_output(stdout)
    results.update({
        "benchmark": "nvidia_hplmxp", "job_id": job_id,
        "nodes": nodes, "gpus_per_node": gpus_per_node,
        "total_gpus": total_gpus, "container_image": image,
        "arch": arch, "n_requested": n, "nb_requested": nb,
    })
    save_benchmark_json(results, prefix="nvidia_hplmxp", job_id=job_id)
    return results

"""NVIDIA HPCG Benchmark via the official hpc-benchmarks container.

Runs HPCG using hpcg.sh (GPU) or hpcg-aarch64.sh (CPU-only).
"""
from __future__ import annotations

import re

from ._slurm import get_default_partition, get_idle_node_count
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
# Output parser
# ---------------------------------------------------------------------------

def parse_hpcg_output(text):
    """Parse HPCG output for GFLOP/s, validity, and dimensions.

    Returns dict with: gflops, valid, nx, ny, nz, raw_output.
    """
    result = {
        "gflops": None, "valid": False,
        "nx": None, "ny": None, "nz": None,
        "raw_output": text[:2000] if text else "",
    }

    # Validity
    if re.search(r"HPCG result is VALID", text, re.IGNORECASE) or re.search(r"Final Summary.*VALID", text, re.IGNORECASE):
        result["valid"] = True

    # GFLOP/s
    m = re.search(r"GFLOP/s\s+rating\s*(?:of)?\s*=\s*([\d.]+(?:[eE][+-]?\d+)?)", text)
    if m:
        result["gflops"] = float(m.group(1))
    else:
        m = re.search(r"(?:HPCG|Rating)\s*[=:]\s*([\d.]+(?:[eE][+-]?\d+)?)\s*(?:Gflop|GFLOP)", text)
        if m:
            result["gflops"] = float(m.group(1))

    # Dimensions
    m = re.search(r"(?:Local\s+)?(?:nx|dimensions?)\s*[=:]\s*(\d+)\s+(\d+)\s+(\d+)", text)
    if m:
        result["nx"], result["ny"], result["nz"] = int(m.group(1)), int(m.group(2)), int(m.group(3))

    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_nvidia_hpcg(nodes=None, gpus_per_node=None, nx=256, ny=256, nz=256,
                    runtime_sec=60, container_image=None, time_limit="01:00:00"):
    """Run NVIDIA HPCG benchmark. Returns parsed results dict.

    Parameters
    ----------
    nodes, gpus_per_node : auto-detected when None.
    nx, ny, nz : local problem dimensions per process (default 256^3).
    runtime_sec : minimum runtime in seconds (--rt flag).
    """
    partition = get_default_partition()
    arch = detect_arch()

    if nodes is None:
        nodes = max(get_idle_node_count(partition), 1)
    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()

    image = container_image or NVIDIA_HPC_IMAGE
    has_gpu = gpus_per_node > 0
    common_args = f"--nx {nx} --ny {ny} --nz {nz} --rt {runtime_sec}"

    if has_gpu:
        bench_cmd = f"./hpcg.sh {common_args} --b 1"
        ntasks_per_node = gpus_per_node
    else:
        bench_cmd = f"./hpcg-aarch64.sh {common_args}"
        ntasks_per_node = 1

    srun = build_srun_prefix(
        nodes=nodes, ntasks_per_node=ntasks_per_node,
        gpus_per_node=gpus_per_node if has_gpu else None,
        container_image=image,
    )
    command = f"{srun} {bench_cmd}"

    script = build_sbatch_script(
        job_name="nvidia-hpcg", nodes=nodes,
        ntasks_per_node=ntasks_per_node, command=command,
        partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node if has_gpu else None,
    )

    remote = upload_sbatch_script(script, "nvidia_hpcg.sbatch")
    job_id = submit_and_wait(remote, label="HPCG")
    stdout, _ = fetch_job_output(job_id, label="hpcg")

    results = parse_hpcg_output(stdout)
    results.update({
        "benchmark": "nvidia_hpcg", "job_id": job_id,
        "nodes": nodes, "gpus_per_node": gpus_per_node,
        "container_image": image, "arch": arch,
        "nx_requested": nx, "ny_requested": ny, "nz_requested": nz,
        "runtime_sec_requested": runtime_sec,
    })
    save_benchmark_json(results, prefix="nvidia_hpcg", job_id=job_id)
    return results

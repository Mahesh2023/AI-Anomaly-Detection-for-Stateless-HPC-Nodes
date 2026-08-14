"""NVIDIA NCCL Tests via the official hpc-benchmarks container.

Wraps microbenchmarks/nccl_tests.sh for GPU collective communication
performance testing. Reports algorithm bandwidth and bus bandwidth.
"""
from __future__ import annotations

import re

from ._slurm import get_default_partition, get_idle_node_count
from .nvidia_common import (
    NVIDIA_HPC_IMAGE,
    build_sbatch_script,
    build_srun_prefix,
    fetch_job_output,
    get_gpu_count_per_node,
    save_benchmark_json,
    submit_and_wait,
    upload_sbatch_script,
)

# ---------------------------------------------------------------------------
# Supported NCCL operations
# ---------------------------------------------------------------------------

NCCL_OPS = [
    "allreduce", "allgather", "alltoall", "broadcast",
    "reduce", "reduce_scatter", "sendrecv", "gather", "scatter",
]


# ---------------------------------------------------------------------------
# Output parser
# ---------------------------------------------------------------------------

def parse_nccl_output(text):
    """Parse NCCL test tabular output for algbw and busbw.

    Returns dict with: data_points [{size, algbw_gbps, busbw_gbps}], raw_output.
    """
    data_points = []

    # NCCL output columns:
    #   size  count  type  redop  root  time  algbw  busbw  error ...
    row_re = re.compile(
        r"^\s*(\d+)\s+"           # size (bytes)
        r"\d+\s+"                 # count
        r"\S+\s+"                 # type
        r"\S+\s+"                 # redop
        r"\S+\s+"                 # root
        r"[\d.]+\s+"              # time (us)
        r"([\d.]+)\s+"            # algbw (GB/s)
        r"([\d.]+)",              # busbw (GB/s)
        re.MULTILINE,
    )
    for m in row_re.finditer(text):
        data_points.append({
            "size": int(m.group(1)),
            "algbw_gbps": float(m.group(2)),
            "busbw_gbps": float(m.group(3)),
        })

    return {
        "data_points": data_points,
        "raw_output": text[:2000] if text else "",
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_nvidia_nccl(operation="allreduce", nodes=2, gpus_per_node=None,
                    test_params=None, container_image=None,
                    time_limit="00:30:00"):
    """Run an NCCL performance test inside the NVIDIA container.

    Parameters
    ----------
    operation : str
        NCCL collective to benchmark (e.g. "allreduce", "sendrecv").
    nodes : int
        Number of Slurm nodes.
    gpus_per_node : int or None
        GPUs per node. Auto-detected when None.
    test_params : str or None
        Extra parameters for the NCCL test binary.
        Default: "-b 8 -e 128M -f 2 -g 1"
    """
    operation = operation.lower().strip()
    if operation not in NCCL_OPS:
        raise ValueError(f"Unknown NCCL operation '{operation}'. Supported: {NCCL_OPS}")

    partition = get_default_partition()
    image = container_image or NVIDIA_HPC_IMAGE

    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()
    if gpus_per_node < 1:
        raise RuntimeError("NCCL tests require GPUs but none detected.")

    available = get_idle_node_count(partition)
    if nodes > available:
        nodes = max(available, 1)

    if test_params is None:
        test_params = "-b 8 -e 128M -f 2 -g 1"

    ntasks_per_node = gpus_per_node

    srun = build_srun_prefix(
        nodes=nodes, ntasks_per_node=ntasks_per_node,
        gpus_per_node=gpus_per_node, container_image=image,
    )
    command = (
        f'{srun} ./microbenchmarks/nccl_tests.sh'
        f' --op {operation} --test-params "{test_params}"'
    )

    script = build_sbatch_script(
        job_name=f"nvidia-nccl-{operation}", nodes=nodes,
        ntasks_per_node=ntasks_per_node, command=command,
        partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node,
    )

    remote = upload_sbatch_script(script, f"nvidia_nccl_{operation}.sbatch")
    job_id = submit_and_wait(remote, label=f"NCCL-{operation}")
    stdout, _ = fetch_job_output(job_id, label=f"nccl_{operation}")

    results = parse_nccl_output(stdout)
    results.update({
        "operation": operation,
        "benchmark": f"nvidia_nccl_{operation}", "job_id": job_id,
        "nodes": nodes, "gpus_per_node": gpus_per_node,
        "container_image": image, "test_params": test_params,
    })
    save_benchmark_json(results, prefix=f"nvidia_nccl_{operation}", job_id=job_id)
    return results

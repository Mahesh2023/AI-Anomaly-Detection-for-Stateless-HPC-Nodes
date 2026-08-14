"""NVIDIA OSU MPI Benchmarks via the official hpc-benchmarks container.

Wraps microbenchmarks/osu_mpi_tests.sh for collective and point-to-point
MPI operations.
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
# Supported operations
# ---------------------------------------------------------------------------

OSU_OPS_COLLECTIVE = [
    "allreduce", "allgather", "alltoall", "bcast",
    "reduce", "barrier", "scatter", "gather",
]
OSU_OPS_PT2PT = ["latency", "bw", "bibw", "mbw-mr", "multi-lat"]
_ALL_OPS = OSU_OPS_COLLECTIVE + OSU_OPS_PT2PT


# ---------------------------------------------------------------------------
# Output parser
# ---------------------------------------------------------------------------

def parse_osu_output(text, operation="allreduce"):
    """Parse OSU tabular output (size + latency_us or bandwidth_mbps).

    Returns dict with: operation, data_points, raw_output.
    """
    is_bw = operation in ("bw", "bibw", "mbw-mr")
    data_points = []

    numeric_re = re.compile(
        r"^\s*(\d+)\s+([\d.]+(?:[eE][+-]?\d+)?)\s*$", re.MULTILINE
    )
    for m in numeric_re.finditer(text):
        size = int(m.group(1))
        value = float(m.group(2))
        if is_bw:
            data_points.append({"size": size, "bandwidth_mbps": value})
        else:
            data_points.append({"size": size, "latency_us": value})

    return {
        "operation": operation,
        "data_points": data_points,
        "raw_output": text[:2000] if text else "",
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_nvidia_osu(operation="allreduce", nodes=2, ntasks_per_node=None,
                   test_params=None, container_image=None,
                   time_limit="00:30:00"):
    """Run an OSU MPI micro-benchmark inside the NVIDIA container.

    Parameters
    ----------
    operation : str
        Name of the OSU operation (e.g. "allreduce", "latency").
    nodes : int
        Number of Slurm nodes.
    ntasks_per_node : int or None
        MPI ranks per node.  Auto-detected when None.
    test_params : str or None
        Extra parameters for the OSU test binary.
    """
    operation = operation.lower().strip()
    if operation not in _ALL_OPS:
        raise ValueError(f"Unknown OSU operation '{operation}'. Supported: {_ALL_OPS}")

    is_pt2pt = operation in OSU_OPS_PT2PT
    partition = get_default_partition()
    image = container_image or NVIDIA_HPC_IMAGE

    available = get_idle_node_count(partition)
    if nodes > available:
        nodes = max(available, 1)

    if is_pt2pt:
        # Point-to-point requires exactly 2 MPI processes
        ntasks_per_node_actual = 1
        nodes = min(nodes, 2)
    else:
        if ntasks_per_node is None:
            ntasks_per_node = get_gpu_count_per_node() or 1
        ntasks_per_node_actual = ntasks_per_node

    if test_params is None:
        test_params = "-m 1024:1048576" if not is_pt2pt else ""

    srun = build_srun_prefix(
        nodes=nodes, ntasks_per_node=ntasks_per_node_actual,
        container_image=image,
    )
    tp_arg = f' --test-params "{test_params}"' if test_params else ""
    command = f"{srun} ./microbenchmarks/osu_mpi_tests.sh --op {operation}{tp_arg}"

    script = build_sbatch_script(
        job_name=f"nvidia-osu-{operation}", nodes=nodes,
        ntasks_per_node=ntasks_per_node_actual, command=command,
        partition=partition, time_limit=time_limit,
    )

    remote = upload_sbatch_script(script, f"nvidia_osu_{operation}.sbatch")
    job_id = submit_and_wait(remote, label=f"OSU-{operation}")
    stdout, _ = fetch_job_output(job_id, label=f"osu_{operation}")

    results = parse_osu_output(stdout, operation)
    results.update({
        "benchmark": f"nvidia_osu_{operation}", "job_id": job_id,
        "nodes": nodes, "ntasks_per_node": ntasks_per_node_actual,
        "container_image": image, "test_params": test_params,
    })
    save_benchmark_json(results, prefix=f"nvidia_osu_{operation}", job_id=job_id)
    return results

"""NVIDIA STREAM Benchmark via official hpc-benchmarks container.

Measures sustainable memory bandwidth on GPU (stream-gpu-test.sh)
and Grace CPU (stream-cpu-test.sh).
"""
from __future__ import annotations

import re

from ._slurm import get_default_partition, run_ssh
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
# Defaults per NVIDIA documentation
# ---------------------------------------------------------------------------
_GPU_NUM_ELEMENTS = 1_308_622_848   # ~5 GB per GPU
_CPU_NUM_ELEMENTS = 120_000_000
_GRACE_CPU_THREADS = 144


# ---------------------------------------------------------------------------
# Output parser
# ---------------------------------------------------------------------------

_KERNEL_RE = re.compile(
    r"^(Copy|Scale|Add|Triad)\s*:\s+([\d.]+)\s*(MB/s|GB/s)?",
    re.MULTILINE | re.IGNORECASE,
)


def parse_stream_output(text):
    """Parse STREAM benchmark stdout.

    Returns dict with copy_mbps, scale_mbps, add_mbps, triad_mbps,
    best_rate, raw_output.  All bandwidth values are in MB/s.
    """
    result = {
        "copy_mbps": None, "scale_mbps": None,
        "add_mbps": None, "triad_mbps": None,
        "best_rate": None, "raw_output": text[:2000] if text else "",
    }

    for m in _KERNEL_RE.finditer(text):
        kernel = m.group(1).lower()
        value = float(m.group(2))
        unit = (m.group(3) or "").upper()
        if unit == "GB/S":
            value *= 1000.0
        key = f"{kernel}_mbps"
        if result.get(key) is None or value > result[key]:
            result[key] = value

    # Derive best rate from the four kernels
    rates = [v for v in [result["copy_mbps"], result["scale_mbps"],
                         result["add_mbps"], result["triad_mbps"]] if v is not None]
    if rates:
        result["best_rate"] = max(rates)

    return result


# ---------------------------------------------------------------------------
# GPU STREAM
# ---------------------------------------------------------------------------

def run_nvidia_stream_gpu(nodes=1, gpus_per_node=None, num_elements=None,
                          container_image=None, time_limit="00:30:00"):
    """Launch STREAM GPU benchmark. Returns parsed results dict."""
    partition = get_default_partition()
    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()
    n_elements = num_elements or _GPU_NUM_ELEMENTS
    image = container_image or NVIDIA_HPC_IMAGE

    # One srun per GPU device
    srun_lines = []
    for dev in range(gpus_per_node):
        srun = build_srun_prefix(
            nodes=1, ntasks_per_node=1, gpus_per_node=1,
            container_image=image,
        )
        srun_lines.append(
            f'{srun} ./stream-gpu-test.sh --d {dev} --n {n_elements} --t CSAT &'
        )
    srun_lines.append("wait")
    command = "\n".join(srun_lines)

    script = build_sbatch_script(
        job_name="nvidia-stream-gpu", nodes=nodes,
        ntasks_per_node=gpus_per_node, command=command,
        partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node,
    )

    remote = upload_sbatch_script(script, "nvidia_stream_gpu.sbatch")
    job_id = submit_and_wait(remote, label="STREAM-GPU")
    stdout, _ = fetch_job_output(job_id, label="stream_gpu")
    parsed = parse_stream_output(stdout)

    parsed.update({
        "benchmark": "nvidia_stream_gpu", "job_id": job_id,
        "nodes": nodes, "gpus_per_node": gpus_per_node,
        "num_elements": n_elements, "container_image": image,
    })
    save_benchmark_json(parsed, prefix="nvidia_stream_gpu", job_id=job_id)
    return parsed


# ---------------------------------------------------------------------------
# CPU STREAM (Grace)
# ---------------------------------------------------------------------------

def run_nvidia_stream_cpu(nodes=1, num_threads=None, num_elements=None,
                          container_image=None, time_limit="00:30:00"):
    """Launch STREAM CPU benchmark for Grace CPUs. Returns parsed results dict."""
    partition = get_default_partition()
    n_elements = num_elements or _CPU_NUM_ELEMENTS
    image = container_image or NVIDIA_HPC_IMAGE

    if num_threads is None:
        rc, out, _ = run_ssh("nproc", quiet=True)
        try:
            num_threads = int(out.strip())
        except (ValueError, TypeError):
            num_threads = _GRACE_CPU_THREADS

    srun = build_srun_prefix(
        nodes=nodes, ntasks_per_node=1, container_image=image,
    )
    command = (
        f'export OMP_NUM_THREADS={num_threads}\n'
        f'{srun} ./stream-cpu-test.sh --t {num_threads} --n {n_elements}'
    )

    script = build_sbatch_script(
        job_name="nvidia-stream-cpu", nodes=nodes,
        ntasks_per_node=1, command=command,
        partition=partition, time_limit=time_limit,
    )

    remote = upload_sbatch_script(script, "nvidia_stream_cpu.sbatch")
    job_id = submit_and_wait(remote, label="STREAM-CPU")
    stdout, _ = fetch_job_output(job_id, label="stream_cpu")
    parsed = parse_stream_output(stdout)

    parsed.update({
        "benchmark": "nvidia_stream_cpu", "job_id": job_id,
        "nodes": nodes, "num_threads": num_threads,
        "num_elements": n_elements, "container_image": image,
    })
    save_benchmark_json(parsed, prefix="nvidia_stream_cpu", job_id=job_id)
    return parsed


# Convenience wrapper
def run_nvidia_stream(mode="gpu", **kwargs):
    """Run GPU or CPU STREAM. mode='gpu' or 'cpu'."""
    if mode == "cpu":
        return run_nvidia_stream_cpu(**kwargs)
    return run_nvidia_stream_gpu(**kwargs)

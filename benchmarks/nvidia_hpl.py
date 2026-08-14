"""NVIDIA HPL Benchmark via official hpc-benchmarks container.

Supports Grace Hopper, Grace Blackwell, and Grace CPU (aarch64).
Uses hpl.sh (GPU) or hpl-aarch64.sh (CPU-only) from the container.

For GPU-HPL the container bundles a per-architecture .dat file (e.g.
``HPL-B200-4GPUs.dat`` for GB200) so an explicit HPL.dat is optional.
For CPU-HPL this module generates a suitable HPL.dat automatically or
accepts a user-provided one, with NUMA-aware CPU/memory affinity based
on the Belton cluster's dual-socket Grace CPU pattern.
"""
from __future__ import annotations

import math
import re
import textwrap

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
# Constants
# ---------------------------------------------------------------------------
DEFAULT_BLOCK_SIZE = 512
DEFAULT_CPU_BLOCK_SIZE = 448          # Tuned for ARM Grace CPU cache
GPU_MEM_UTILISATION = 0.80
_GPU_MEM_GIB = {
    "gb200": 192.0,   # NVIDIA GB200 Blackwell (Belton cluster)
    "gh200": 96.0,    # NVIDIA GH200 Grace Hopper
    "b200": 192.0,    # B200 standalone
    "h200": 141.0,    # H200
    "h100": 80.0,
    "a100": 80.0,
}
DEFAULT_GPU_MEM_GIB = 80.0

# Container-bundled HPL .dat files keyed by GPU family.
_BUILTIN_DAT_FILES = {
    "gb200": "/workspace/hpl-linux-aarch64-gpu/sample-dat/HPL-B200-4GPUs.dat",
    "b200": "/workspace/hpl-linux-aarch64-gpu/sample-dat/HPL-B200-4GPUs.dat",
}

# Default CPU cores per socket on Grace CPUs (Belton cluster).
_GRACE_CORES_PER_SOCKET = 72


# ---------------------------------------------------------------------------
# HPL.dat generation
# ---------------------------------------------------------------------------

def generate_hpl_dat(n, nb=DEFAULT_BLOCK_SIZE, p=1, q=1):
    """Generate an HPL.dat content string in standard Netlib HPL format."""
    return textwrap.dedent(f"""\
        HPLinpack benchmark input file
        Innovative Computing Laboratory, University of Tennessee
        HPL.out      output file name (if any)
        6            device out (6=stdout,7=stderr,file)
        1            # of problems sizes (N)
        {n}          Ns
        1            # of NBs
        {nb}         NBs
        0            PMAP process mapping (0=Row-,1=Column-major)
        1            # of process grids (P x Q)
        {p}          Ps
        {q}          Qs
        16.0         threshold
        1            # of panel fact
        2            PFACTs (0=left, 1=Crout, 2=Right)
        1            # of recursive stopping criterium
        4            NBMINs (>= 1)
        1            # of panels in recursion
        2            NDIVs
        1            # of recursive panel fact.
        1            RFACTs (0=left, 1=Crout, 2=Right)
        1            # of broadcast
        1            BCASTs (0=1rg,1=1rM,2=2rg,3=2rM,4=Lng,5=LnM)
        1            # of lookahead depth
        1            DEPTHs (>=0)
        2            SWAP (0=bin-exch,1=long,2=mix)
        64           swapping threshold
        0            L1 in (0=transposed,1=no-transposed) form
        0            U  in (0=transposed,1=no-transposed) form
        1            Equilibration (0=no,1=yes)
        8            memory alignment in double (> 0)
    """)


# ---------------------------------------------------------------------------
# Result parsing
# ---------------------------------------------------------------------------

def parse_hpl_output(text):
    """Parse HPL stdout for performance results.

    Returns dict with: n, nb, p, q, time_s, gflops, residual_check, raw_output.
    """
    result = {
        "n": None, "nb": None, "p": None, "q": None,
        "time_s": None, "gflops": None,
        "residual_check": "UNKNOWN",
        "raw_output": text[:2000] if text else "",
    }

    # Match WR result lines: WR<variant>  N  NB  P  Q  Time  Gflops
    best_gflops = -1.0
    wr_re = re.compile(
        r"WR\S+\s+(?P<N>\d+)\s+(?P<NB>\d+)\s+(?P<P>\d+)\s+(?P<Q>\d+)\s+"
        r"(?P<Time>[\d.eE+\-]+)\s+(?P<Gflops>[\d.eE+\-]+)"
    )
    for m in wr_re.finditer(text):
        gf = float(m.group("Gflops"))
        if gf > best_gflops:
            best_gflops = gf
            result.update({
                "n": int(m.group("N")), "nb": int(m.group("NB")),
                "p": int(m.group("P")), "q": int(m.group("Q")),
                "time_s": float(m.group("Time")), "gflops": gf,
            })

    if re.search(r"PASSED", text, re.IGNORECASE):
        result["residual_check"] = "PASSED"
    elif re.search(r"FAILED", text, re.IGNORECASE):
        result["residual_check"] = "FAILED"

    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _factor_grid(total_ranks):
    """Near-square P x Q grid where P <= Q and P*Q == total_ranks."""
    p = int(math.isqrt(total_ranks))
    while p >= 1:
        if total_ranks % p == 0:
            return p, total_ranks // p
        p -= 1
    return 1, total_ranks


def _estimate_problem_size(num_gpus, mem_per_gpu_gib=DEFAULT_GPU_MEM_GIB,
                           utilisation=GPU_MEM_UTILISATION, nb=DEFAULT_BLOCK_SIZE):
    """Largest N that fits in ~utilisation of aggregate GPU memory."""
    total_bytes = num_gpus * mem_per_gpu_gib * (1024 ** 3) * utilisation
    n = int(math.sqrt(total_bytes / 8.0))
    n = (n // nb) * nb
    return max(n, nb)


def _guess_gpu_mem_gib(arch):
    """Per-GPU memory estimate based on architecture string."""
    lower = arch.lower()
    for key, mem in _GPU_MEM_GIB.items():
        if key in lower:
            return mem
    return DEFAULT_GPU_MEM_GIB


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def _builtin_dat_for_arch(arch, gpus_per_node):
    """Return the path to a container-bundled .dat file if one exists."""
    lower = arch.lower()
    for key, path in _BUILTIN_DAT_FILES.items():
        if key in lower:
            return path
    return None


def run_nvidia_hpl(nodes=None, gpus_per_node=None, problem_size=None,
                   block_size=DEFAULT_BLOCK_SIZE, time_limit="01:00:00",
                   container_image=None, container_runtime=None,
                   use_builtin_dat=False, roce_env=False,
                   bind_mounts=None):
    """Launch NVIDIA GPU-HPL benchmark on the Slurm cluster.

    All parameters are optional — auto-detected from the cluster when None.

    Parameters
    ----------
    container_runtime : str or None
        ``"apptainer"`` for Apptainer-based clusters (e.g. Belton).
    use_builtin_dat : bool
        If True, use the container-bundled .dat file (e.g.
        ``HPL-B200-4GPUs.dat``) instead of generating one.
    roce_env : bool or dict
        If True, inject default RoCE/RDMA environment.
    bind_mounts : list[str] or None
        Apptainer bind-mount specs.

    Returns dict with performance results.
    """
    partition = get_default_partition()
    arch = detect_arch()

    if nodes is None:
        nodes = max(get_idle_node_count(partition), 1)
    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()

    image = container_image or NVIDIA_HPC_IMAGE
    has_gpu = gpus_per_node > 0
    total_ranks = nodes * gpus_per_node if has_gpu else nodes

    # Try container-bundled .dat first when requested
    builtin_dat = _builtin_dat_for_arch(arch, gpus_per_node) if use_builtin_dat else None

    # Problem sizing (only needed when not using builtin .dat)
    if builtin_dat is None:
        if problem_size is None:
            if has_gpu:
                problem_size = _estimate_problem_size(
                    total_ranks, _guess_gpu_mem_gib(arch), nb=block_size)
            else:
                total_bytes = nodes * 256 * (1024 ** 3) * GPU_MEM_UTILISATION
                problem_size = max(
                    (int(math.sqrt(total_bytes / 8.0)) // block_size) * block_size,
                    block_size,
                )

        p, q = _factor_grid(total_ranks)
        hpl_dat = generate_hpl_dat(n=problem_size, nb=block_size, p=p, q=q)

    # Build the command that runs inside the sbatch script
    if builtin_dat:
        bench_cmd = f"./hpl.sh --dat {builtin_dat}"
    elif has_gpu:
        bench_cmd = "./hpl.sh --dat /workspace/HPL.dat --cpu-affinity --mem-affinity"
    else:
        bench_cmd = "./hpl-aarch64.sh --dat /workspace/HPL.dat"

    srun = build_srun_prefix(
        nodes=nodes,
        ntasks_per_node=gpus_per_node if has_gpu else 1,
        gpus_per_node=gpus_per_node if has_gpu else None,
        container_image=image,
        container_runtime=container_runtime,
        bind_mounts=bind_mounts,
        extra_args=(
            "--container-mounts=/tmp/nvidia_hpl_ws:/workspace"
            if not container_runtime else None
        ),
    )

    if builtin_dat:
        command = f"{srun} bash -lc '{bench_cmd}'"
    else:
        command = textwrap.dedent(f"""\
            mkdir -p /tmp/nvidia_hpl_ws
            cat > /tmp/nvidia_hpl_ws/HPL.dat << 'HPLDAT_EOF'
            {hpl_dat}HPLDAT_EOF
            {srun} bash -c 'cd /workspace && {bench_cmd}'
        """)

    script = build_sbatch_script(
        job_name="nvidia-hpl", nodes=nodes,
        ntasks_per_node=gpus_per_node if has_gpu else 1,
        command=command, partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node if has_gpu else None,
        container_runtime=container_runtime,
        roce_env=roce_env,
    )

    remote = upload_sbatch_script(script, "nvidia_hpl.sbatch")
    job_id = submit_and_wait(remote, label="HPL")
    stdout, _ = fetch_job_output(job_id, label="hpl")

    results = parse_hpl_output(stdout)
    results.update({
        "benchmark": "nvidia_hpl", "container_image": image,
        "arch": arch, "nodes": nodes, "gpus_per_node": gpus_per_node,
        "total_ranks": total_ranks,
        "problem_size_requested": problem_size if not builtin_dat else None,
        "block_size": block_size, "job_id": job_id,
        "container_runtime": container_runtime or "enroot",
        "used_builtin_dat": bool(builtin_dat),
    })
    save_benchmark_json(results, prefix="nvidia_hpl", job_id=job_id)
    return results


# ---------------------------------------------------------------------------
# CPU-HPL with NUMA-aware affinity (Belton pattern)
# ---------------------------------------------------------------------------

def run_nvidia_hpl_cpu(nodes=1, problem_size=None,
                       block_size=DEFAULT_CPU_BLOCK_SIZE,
                       ranks_per_node=2,
                       cores_per_rank=_GRACE_CORES_PER_SOCKET,
                       mem_gb=None,
                       container_image=None, container_runtime=None,
                       roce_env=False, bind_mounts=None,
                       time_limit="02:00:00", hpl_dat_path=None):
    """Launch NVIDIA CPU-HPL benchmark with NUMA-aware affinity.

    Based on the Belton cluster pattern: 2 MPI ranks (one per NUMA socket),
    each with 72 cores, auto-detecting CPU and memory affinity from cgroups.

    Parameters
    ----------
    ranks_per_node : int
        MPI ranks per node (default 2, one per NUMA socket).
    cores_per_rank : int
        CPU cores per rank (default 72 for Grace).
    mem_gb : int or None
        Total memory to request via ``--mem`` (default: auto).
    hpl_dat_path : str or None
        Path to a user-provided HPL.dat on the shared filesystem.
        If None, one is generated and uploaded.

    Returns dict with performance results.
    """
    partition = get_default_partition()
    arch = detect_arch()
    image = container_image or NVIDIA_HPC_IMAGE
    total_ranks = nodes * ranks_per_node

    # Memory request (default ~1600 GB for Belton-class nodes)
    if mem_gb is None:
        # Estimate: 2 sockets × 72 cores × ~11 GB/core ≈ 1600 GB
        mem_gb = ranks_per_node * cores_per_rank * 11

    # Problem sizing
    if problem_size is None and hpl_dat_path is None:
        total_bytes = mem_gb * (1024 ** 3) * GPU_MEM_UTILISATION
        problem_size = max(
            (int(math.sqrt(total_bytes / 8.0)) // block_size) * block_size,
            block_size,
        )

    p, q = _factor_grid(total_ranks)

    # Generate or reference HPL.dat
    if hpl_dat_path:
        dat_flag = f"--dat {hpl_dat_path}"
        upload_dat_cmd = ""
    else:
        hpl_dat = generate_hpl_dat(n=problem_size, nb=block_size, p=p, q=q)
        dat_flag = "--dat /tmp/_hpc_cpu_hpl/HPL.dat"
        upload_dat_cmd = textwrap.dedent(f"""\
            mkdir -p /tmp/_hpc_cpu_hpl
            cat > /tmp/_hpc_cpu_hpl/HPL.dat << 'HPLDAT_EOF'
            {hpl_dat}HPLDAT_EOF
        """)

    # Extra srun flags for NUMA binding
    extra_srun = [
        f"--cpus-per-task={cores_per_rank}",
        "--cpu-bind=cores",
        "--mem-bind=local",
        f"--mem={mem_gb}G",
        "--export=ALL",
    ]

    # Environment: disable HPL warmup loop (Belton pattern)
    env_vars = {"HPL_WARMUP": "0", "WARMUP_END_PROG": "0"}

    # Inner command auto-detects affinity per rank from cgroup
    inner_cmd = textwrap.dedent("""\
        cpus=$(grep Cpus_allowed_list /proc/self/status | awk '{print $2}')
        mems=$(grep Mems_allowed_list /proc/self/status | awk '{print $2}')
        exec /workspace/hpl-aarch64.sh \\
          --cpu-affinity ${cpus}:${cpus} \\
          --mem-affinity ${mems}:${mems} \\
          DAT_FLAG
    """).replace("DAT_FLAG", dat_flag)

    srun = build_srun_prefix(
        nodes=nodes,
        ntasks_per_node=ranks_per_node,
        container_image=image,
        container_runtime=container_runtime,
        bind_mounts=bind_mounts,
        extra_args=extra_srun,
    )

    command = f"{upload_dat_cmd}{srun} bash -lc '{inner_cmd}'"

    script = build_sbatch_script(
        job_name="nvidia-hpl-cpu", nodes=nodes,
        ntasks_per_node=ranks_per_node,
        command=command, partition=partition, time_limit=time_limit,
        env_vars=env_vars,
        container_runtime=container_runtime,
        roce_env=roce_env,
    )

    remote = upload_sbatch_script(script, "nvidia_hpl_cpu.sbatch")
    job_id = submit_and_wait(remote, label="HPL-CPU")
    stdout, _ = fetch_job_output(job_id, label="hpl_cpu")

    results = parse_hpl_output(stdout)
    results.update({
        "benchmark": "nvidia_hpl_cpu", "container_image": image,
        "arch": arch, "nodes": nodes, "ranks_per_node": ranks_per_node,
        "cores_per_rank": cores_per_rank, "total_ranks": total_ranks,
        "problem_size_requested": problem_size,
        "block_size": block_size, "mem_gb": mem_gb,
        "job_id": job_id,
        "container_runtime": container_runtime or "enroot",
    })
    save_benchmark_json(results, prefix="nvidia_hpl_cpu", job_id=job_id)
    return results

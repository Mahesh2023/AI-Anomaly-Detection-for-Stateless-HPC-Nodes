"""NVIDIA HPC Sanity Check via the official hpc-benchmarks container.

Pre-benchmark system validation that checks every component of the HPC
stack — GPUs, drivers, CUDA, UCX, NCCL, RDMA, network devices, and
kernel modules.  Based on the Belton cluster's sanity scripts.

The sanity check runs inside the NVIDIA container and produces a
structured log with pass/fail counts for each subsystem.
"""
from __future__ import annotations

import re
import textwrap

from ._slurm import get_default_partition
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
# Sanity check inner script (runs inside the NVIDIA container)
# ---------------------------------------------------------------------------

_SANITY_INNER = textwrap.dedent(r'''
set -euo pipefail

FAIL_FAST=${FAIL_FAST:-0}
RUN_NCCL_TEST=${RUN_NCCL_TEST:-1}

have() { command -v "$1" >/dev/null 2>&1; }
fail_count=0
fail() { echo "CHECK FAILED: $*"; fail_count=$((fail_count+1)); }

rank=${SLURM_PROCID:-NA}

{
  echo "===== SANITY START (rank=${rank}) $(date -Iseconds) ====="
  echo "Hostname: $(hostname)"
  echo "Container: $(sed -n 's/^PRETTY_NAME=//p' /etc/os-release 2>/dev/null | tr -d '"')"
  echo "Uname: $(uname -a)"
  echo

  echo "---- Environment (UCX/NCCL/NVSHMEM/CUDA) ----"
  env | grep -E '^(UCX_|NCCL_|NVSHMEM_|CUDA_VISIBLE_DEVICES)' | sort || true
  echo

  echo "---- GPU & Driver ----"
  if have nvidia-smi; then
    nvidia-smi -L || true
    nvidia-smi || fail "nvidia-smi failed"
  else
    echo "nvidia-smi: N/A"; fail "nvidia-smi not found"
  fi
  echo "Driver(/proc/driver/nvidia/version):"
  if [ -r /proc/driver/nvidia/version ]; then
    cat /proc/driver/nvidia/version
  else
    echo "N/A"; fail "/proc/driver/nvidia/version not readable"
  fi
  echo

  echo "---- CUDA Toolkit ----"
  if have nvcc; then
    nvcc --version || fail "nvcc exists but --version failed"
  else
    echo "nvcc: N/A"
  fi
  if have ldconfig; then
    echo "CUDA/comm libs via ldconfig -p:"
    ldconfig -p | grep -E 'libcuda\.so|libcudart|libnccl|libnvshmem|libuct|libucs|libucm|libucp' || true
  fi
  echo

  echo "---- UCX ----"
  if have ucx_info; then
    ucx_info -v || fail "ucx_info -v failed"
    echo
    ucx_info -d | sed -n '1,200p' || fail "ucx_info -d failed"
  else
    echo "ucx_info: N/A"; fail "ucx_info not found"
  fi
  echo

  echo "---- NCCL ----"
  nccl_path=""
  if have ldconfig; then
    nccl_path="$(ldconfig -p 2>/dev/null | awk '/libnccl\.so(\.|$)/{print $NF; exit}')"
  fi
  if [ -n "$nccl_path" ]; then
    echo "NCCL lib path: $nccl_path"
    soname="$(basename "$nccl_path")"
    if echo "$soname" | grep -q '^libnccl\.so\.[0-9]'; then
      echo "NCCL SONAME: $soname"
    fi
  else
    echo "NCCL library not found in ldconfig cache"
  fi

  if [ "${RUN_NCCL_TEST}" = "1" ]; then
    echo
    echo "---- NCCL quick self-test (1 GPU) ----"
    if [ -x /workspace/microbenchmarks/nccl_tests.sh ]; then
      ( cd /workspace/microbenchmarks && \
        NCCL_DEBUG=WARN \
        ./nccl_tests.sh --op allreduce --test-params "-b 8M -e 8M -f 2 -g 1 -n 5" ) \
        || fail "NCCL quick test failed"
    elif have all_reduce_perf; then
      NCCL_DEBUG=WARN all_reduce_perf -b 8M -e 8M -f 2 -g 1 -n 5 \
        || fail "NCCL quick test failed"
    else
      echo "NCCL quick test skipped: no test binary found"
    fi
  fi
  echo

  echo "---- NVSHMEM ----"
  if have nvshmem_info; then
    nvshmem_info || fail "nvshmem_info failed"
  else
    echo "nvshmem_info: N/A"
  fi
  echo

  echo "---- IB/RDMA Devices (verbs) ----"
  if have ibv_devinfo; then
    ibv_devinfo || fail "ibv_devinfo failed"
    echo
    ibv_devinfo -l || true
  else
    echo "ibv_devinfo: N/A"; fail "rdma-core verbs tools missing"
  fi
  echo

  echo "---- Kernel Modules (host kernel view) ----"
  if have lsmod; then
    lsmod | grep -E '(^mlx5|(^ib_)|rdma|nvidia|nv_peer_mem)' || true
    for m in mlx5_core mlx5_ib ib_uverbs nvidia; do
      if ! lsmod | awk '{print $1}' | grep -qx "$m"; then
        echo "module missing (lsmod): $m"
        [ "$FAIL_FAST" = "1" ] && fail "kernel module missing: $m"
      fi
    done
  else
    echo "lsmod: N/A"
  fi
  for m in mlx5_core mlx5_ib ib_uverbs ib_cm rdma_ucm rdma_cm nvidia nv_peer_mem; do
    [ -d "/sys/module/$m" ] && echo "module present (/sys/module): $m"
  done
  echo

  echo "---- PCI view (GPU & Mellanox) ----"
  if have lspci; then
    lspci -nn | grep -iE 'nvidia|mellanox|infiniband' || true
  else
    echo "lspci: N/A"
  fi
  echo

  echo "===== SUMMARY ====="
  if [ "$fail_count" -gt 0 ]; then
    echo "Sanity checks found $fail_count issue(s)."
  else
    echo "Sanity checks: OK (no issues detected)."
  fi
  echo "===== SANITY END (rank=${rank}) $(date -Iseconds) ====="
}

if [ "$FAIL_FAST" = "1" ] && [ "$fail_count" -gt 0 ]; then
  exit 2
fi
''')


# ---------------------------------------------------------------------------
# Output parser
# ---------------------------------------------------------------------------

def parse_sanity_output(text):
    """Parse sanity check output.

    Returns dict with:
      - passed: bool  (True if no issues)
      - fail_count: int
      - hostname: str
      - gpu_count: int
      - gpu_names: list[str]
      - driver_version: str or None
      - ucx_version: str or None
      - nccl_version: str or None
      - nccl_test_passed: bool or None
      - ib_devices: list[str]
      - modules_present: list[str]
      - raw_output: str (truncated)
    """
    result = {
        "passed": False,
        "fail_count": 0,
        "hostname": None,
        "gpu_count": 0,
        "gpu_names": [],
        "driver_version": None,
        "ucx_version": None,
        "nccl_version": None,
        "nccl_test_passed": None,
        "ib_devices": [],
        "modules_present": [],
        "raw_output": text[:3000] if text else "",
    }

    if not text:
        return result

    # Summary line
    m = re.search(r"Sanity checks found (\d+) issue", text)
    if m:
        result["fail_count"] = int(m.group(1))
    elif re.search(r"Sanity checks: OK", text):
        result["fail_count"] = 0
    result["passed"] = result["fail_count"] == 0

    # Hostname
    m = re.search(r"Hostname:\s*(\S+)", text)
    if m:
        result["hostname"] = m.group(1)

    # GPUs (nvidia-smi -L output)
    gpu_names = re.findall(r"GPU \d+:\s*(.+?)(?:\s*\(UUID:.*\))?$", text, re.M)
    result["gpu_names"] = gpu_names
    result["gpu_count"] = len(gpu_names)

    # Driver version
    m = re.search(r"NVRM version:\s*.*Module\s+([\d.]+)", text)
    if m:
        result["driver_version"] = m.group(1)
    else:
        m = re.search(r"Driver Version:\s*([\d.]+)", text)
        if m:
            result["driver_version"] = m.group(1)

    # UCX version
    m = re.search(r"ucx_info.*?version\s+([\d.]+)", text, re.I)
    if m:
        result["ucx_version"] = m.group(1)
    else:
        m = re.search(r"UCX.*?(\d+\.\d+\.\d+)", text)
        if m:
            result["ucx_version"] = m.group(1)

    # NCCL version
    m = re.search(r"NCCL(?:_VERSION)?\s*[=:]\s*([\d.]+)", text)
    if m:
        result["nccl_version"] = m.group(1)
    else:
        m = re.search(r"NCCL SONAME:\s*libnccl\.so\.([\d.]+)", text)
        if m:
            result["nccl_version"] = m.group(1)

    # NCCL test
    if re.search(r"NCCL quick test.*failed", text, re.I):
        result["nccl_test_passed"] = False
    elif (
        re.search(r"Avg bus bandwidth|Out of bounds values|nccl_tests\.sh", text, re.I)
        and not re.search(r"CHECK FAILED.*NCCL", text)
    ):
        # If we see NCCL test output without a fail marker, it passed
        result["nccl_test_passed"] = True

    # IB devices
    result["ib_devices"] = re.findall(r"hca_id:\s*(\S+)", text)

    # Kernel modules
    result["modules_present"] = re.findall(
        r"module present \(/sys/module\):\s*(\S+)", text
    )

    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_nvidia_sanity(nodes=1, gpus_per_node=None,
                      fail_fast=False, run_nccl_test=True,
                      container_image=None, container_runtime=None,
                      roce_env=True, bind_mounts=None,
                      time_limit="00:15:00", target_node=None):
    """Run NVIDIA HPC sanity check.

    Performs comprehensive pre-benchmark validation of GPU, driver, CUDA,
    UCX, NCCL, RDMA, and kernel modules inside the NVIDIA container.

    Parameters
    ----------
    fail_fast : bool
        If True, exit on first failed check.
    run_nccl_test : bool
        If True, run a quick NCCL allreduce self-test (1 GPU, 8 MB).
    target_node : str or None
        Pin to a specific node (e.g. ``"snode1"``).
    roce_env : bool or dict
        If True (default), inject RoCE/RDMA environment.

    Returns dict with parsed sanity results.
    """
    partition = get_default_partition()
    image = container_image or NVIDIA_HPC_IMAGE

    if gpus_per_node is None:
        gpus_per_node = get_gpu_count_per_node()

    extra_srun = []
    if target_node:
        extra_srun.append(f"-w {target_node}")

    # Environment toggles for inner script
    env_exports = (
        f'export FAIL_FAST={"1" if fail_fast else "0"}\n'
        f'export RUN_NCCL_TEST={"1" if run_nccl_test else "0"}\n'
    )

    srun = build_srun_prefix(
        nodes=nodes,
        ntasks_per_node=1,
        gpus_per_node=gpus_per_node,
        container_image=image,
        container_runtime=container_runtime,
        bind_mounts=bind_mounts,
        extra_args=extra_srun or None,
    )

    command = f'{srun} bash -lc \'{env_exports}{_SANITY_INNER}\''

    script = build_sbatch_script(
        job_name="nvidia-sanity", nodes=nodes,
        ntasks_per_node=1, command=command,
        partition=partition, time_limit=time_limit,
        gpus_per_node=gpus_per_node,
        container_runtime=container_runtime,
        roce_env=roce_env,
    )

    remote = upload_sbatch_script(script, "nvidia_sanity.sbatch")
    job_id = submit_and_wait(remote, label="SANITY")
    stdout, _ = fetch_job_output(job_id, label="sanity")

    results = parse_sanity_output(stdout)
    results.update({
        "benchmark": "nvidia_sanity", "job_id": job_id,
        "nodes": nodes, "gpus_per_node": gpus_per_node,
        "container_image": image, "target_node": target_node,
        "fail_fast": fail_fast, "run_nccl_test": run_nccl_test,
        "container_runtime": container_runtime or "enroot",
    })
    save_benchmark_json(results, prefix="nvidia_sanity", job_id=job_id)
    return results

#!/bin/bash
#
# SLURM Stress Test – runs benchmarks on each allocated node
#
#SBATCH --job-name=stress-test
#SBATCH --time=00:30:00
#SBATCH --exclusive
#SBATCH --export=ALL

set -Eeuo pipefail

hr() { printf '%*s\n' 80 | tr ' ' '='; }

ON_ERR() {
  echo "ERR: Job ${SLURM_JOB_ID:-?} failed at line ${BASH_LINENO[0]:-?} (cmd: ${BASH_COMMAND:-?})" >&2
}
trap ON_ERR ERR

OUT_DIR="${REMOTE_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
RAW_LOG="${OUT_DIR}/stress_raw_${SLURM_JOB_ID}.log"
SUMMARY="${OUT_DIR}/stress_${SLURM_JOB_ID}.txt"

mkdir -p "${OUT_DIR}"
: > "${RAW_LOG}"

BATCH_HOST="$(scontrol show job ${SLURM_JOB_ID} | sed -n 's/.*BatchHost=\([^ ]*\).*/\1/p')"
: "${BATCH_HOST:?Failed to detect BatchHost}"

have() { command -v "$1" &>/dev/null; }
ttl_run() { local t="$1"; shift; if have timeout; then timeout --preserve-status "${t}" "$@"; else "$@"; fi; }

emit_section() {
  local node="$1"; shift
  local section="$1"; shift
  echo "<<<BEGIN_NODE ${node}>>>"
  echo "SECTION=${section}"
  cat
  echo "<<<END_NODE ${node}>>>"
}

stress_node() {
  local host="${SLURMD_NODENAME:-$(hostname -s)}"
  local ncpu=$(nproc 2>/dev/null || echo 4)
  local timestamp=$(date -Iseconds)

  # ---- BASIC INFO ----
  {
    echo "node=${host}"
    echo "timestamp=${timestamp}"
    echo "ncpu=${ncpu}"
    echo "mem_total_kb=$(grep MemTotal /proc/meminfo | awk '{print $2}')"
    echo "mem_free_kb=$(grep MemFree /proc/meminfo | awk '{print $2}')"
  } | emit_section "${host}" "STRESS_INFO"

  # ---- CPU BENCHMARK ----
  # Pure-bash: compute prime sieve, measure wall time
  {
    echo "[CPU_BENCH]"
    echo "threads=${ncpu}"
    local start_t=$(date +%s%N)

    # Run parallel CPU-bound tasks (bc pi calculation)
    local pids=()
    for i in $(seq 1 $((ncpu < 16 ? ncpu : 16))); do
      (
        # Compute primes up to 50000 using trial division
        local count=0
        for n in $(seq 2 10000); do
          local is_prime=1
          for d in $(seq 2 $(awk "BEGIN{printf \"%d\", sqrt($n)}" 2>/dev/null || echo $((n/2)))); do
            if [ $((n % d)) -eq 0 ]; then
              is_prime=0
              break
            fi
          done
          [ $is_prime -eq 1 ] && count=$((count+1))
        done
        echo "worker_${i}_primes=${count}"
      ) &
      pids+=($!)
    done
    for pid in "${pids[@]}"; do wait $pid 2>/dev/null || true; done

    local end_t=$(date +%s%N)
    local elapsed_ms=$(( (end_t - start_t) / 1000000 ))
    echo "cpu_elapsed_ms=${elapsed_ms}"
    echo "cpu_score=$(awk "BEGIN{printf \"%.2f\", 1000000 / (${elapsed_ms} + 1)}" 2>/dev/null || echo 0)"

    # Single-core benchmark
    local start_s=$(date +%s%N)
    local c=0
    for n in $(seq 2 5000); do
      local ip=1
      for d in $(seq 2 $((n/2 + 1))); do
        if [ $((n % d)) -eq 0 ]; then ip=0; break; fi
      done
      [ $ip -eq 1 ] && c=$((c+1))
    done
    local end_s=$(date +%s%N)
    local single_ms=$(( (end_s - start_s) / 1000000 ))
    echo "single_core_ms=${single_ms}"
    echo "single_core_primes=${c}"
  } | emit_section "${host}" "CPU_BENCH"

  # ---- MEMORY BENCHMARK ----
  {
    echo "[MEM_BENCH]"
    # Allocate and touch ~512MB using dd
    local start_m=$(date +%s%N)
    dd if=/dev/zero of=/dev/null bs=1M count=512 2>&1 || true
    local end_m=$(date +%s%N)
    local mem_ms=$(( (end_m - start_m) / 1000000 ))
    echo "mem_512mb_throughput_ms=${mem_ms}"

    # /dev/urandom read speed (measures entropy + memory)
    local start_r=$(date +%s%N)
    dd if=/dev/urandom of=/dev/null bs=1M count=64 2>&1 || true
    local end_r=$(date +%s%N)
    local rand_ms=$(( (end_r - start_r) / 1000000 ))
    echo "random_64mb_ms=${rand_ms}"

    # Memory after stress
    echo "mem_free_after_kb=$(grep MemFree /proc/meminfo | awk '{print $2}')"
    echo "mem_avail_after_kb=$(grep MemAvailable /proc/meminfo | awk '{print $2}')"
  } | emit_section "${host}" "MEM_BENCH"

  # ---- DISK BENCHMARK ----
  {
    echo "[DISK_BENCH]"
    local tmpdir="/tmp/stress_${SLURM_JOB_ID}_${host}"
    mkdir -p "${tmpdir}"

    # Sequential write 256MB
    local start_w=$(date +%s%N)
    dd if=/dev/zero of="${tmpdir}/testfile" bs=1M count=256 conv=fdatasync 2>&1 || true
    local end_w=$(date +%s%N)
    local write_ms=$(( (end_w - start_w) / 1000000 ))
    echo "seq_write_256mb_ms=${write_ms}"
    local write_mbps=0
    if [ $write_ms -gt 0 ]; then
      write_mbps=$(awk "BEGIN{printf \"%.1f\", 256 * 1000 / ${write_ms}}" 2>/dev/null || echo 0)
    fi
    echo "seq_write_mbps=${write_mbps}"

    # Sequential read 256MB (from cache)
    echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
    local start_rd=$(date +%s%N)
    dd if="${tmpdir}/testfile" of=/dev/null bs=1M count=256 2>&1 || true
    local end_rd=$(date +%s%N)
    local read_ms=$(( (end_rd - start_rd) / 1000000 ))
    echo "seq_read_256mb_ms=${read_ms}"
    local read_mbps=0
    if [ $read_ms -gt 0 ]; then
      read_mbps=$(awk "BEGIN{printf \"%.1f\", 256 * 1000 / ${read_ms}}" 2>/dev/null || echo 0)
    fi
    echo "seq_read_mbps=${read_mbps}"

    # Random 4K write (1000 ops)
    local start_rw=$(date +%s%N)
    for i in $(seq 1 1000); do
      dd if=/dev/zero of="${tmpdir}/rnd_${i}" bs=4K count=1 2>/dev/null || true
    done
    sync
    local end_rw=$(date +%s%N)
    local rw_ms=$(( (end_rw - start_rw) / 1000000 ))
    echo "random_4k_1000ops_ms=${rw_ms}"
    local iops=0
    if [ $rw_ms -gt 0 ]; then
      iops=$(awk "BEGIN{printf \"%.0f\", 1000 * 1000 / ${rw_ms}}" 2>/dev/null || echo 0)
    fi
    echo "random_4k_iops=${iops}"

    rm -rf "${tmpdir}"
  } | emit_section "${host}" "DISK_BENCH"

  # ---- NETWORK BENCHMARK ----
  {
    echo "[NET_BENCH]"
    # Loopback throughput
    local start_n=$(date +%s%N)
    dd if=/dev/zero bs=1M count=512 2>/dev/null | nc -q1 -l 19876 > /dev/null 2>&1 &
    local lpid=$!
    sleep 0.3
    dd if=/dev/zero bs=1M count=512 2>/dev/null | nc -q1 127.0.0.1 19876 > /dev/null 2>&1 || true
    wait $lpid 2>/dev/null || true
    local end_n=$(date +%s%N)
    local net_ms=$(( (end_n - start_n) / 1000000 ))
    echo "loopback_512mb_ms=${net_ms}"

    # DNS resolution latency
    local start_d=$(date +%s%N)
    getent hosts localhost >/dev/null 2>&1 || true
    local end_d=$(date +%s%N)
    local dns_ms=$(( (end_d - start_d) / 1000000 ))
    echo "dns_resolve_ms=${dns_ms}"

    # Ping latency to gateway (if available)
    local gw=$(ip route show default 2>/dev/null | awk '/default/ {print $3}' | head -1)
    if [ -n "$gw" ]; then
      local ping_out=$(ping -c 3 -W 2 "$gw" 2>/dev/null | tail -1)
      echo "gateway=${gw}"
      echo "ping_stats=${ping_out}"
    fi
  } | emit_section "${host}" "NET_BENCH"

  # ---- GPU BENCHMARK (if available) ----
  if have nvidia-smi; then
    {
      echo "[GPU_BENCH]"
      ttl_run 10 nvidia-smi --query-gpu=index,name,temperature.gpu,utilization.gpu,utilization.memory,memory.total,memory.used,memory.free,power.draw,clocks.current.sm --format=csv,noheader 2>/dev/null || echo "gpu_query_failed"
      echo
      # Simple GPU stress: run a short matrix multiply if python3+numpy available
      if have python3; then
        ttl_run 30 python3 -c "
import time
try:
    import numpy as np
    n = 4096
    a = np.random.randn(n, n).astype('float32')
    b = np.random.randn(n, n).astype('float32')
    t0 = time.time()
    c = a @ b
    elapsed = time.time() - t0
    gflops = 2 * n**3 / elapsed / 1e9
    print(f'matmul_{n}x{n}_seconds={elapsed:.3f}')
    print(f'matmul_gflops={gflops:.1f}')
except ImportError:
    print('numpy_not_available')
" 2>/dev/null || true
      fi
    } | emit_section "${host}" "GPU_BENCH"
  fi

  # ---- SYSTEM LOAD SNAPSHOT ----
  {
    echo "[LOAD_AFTER_STRESS]"
    echo "loadavg=$(cat /proc/loadavg 2>/dev/null | awk '{print $1,$2,$3}')"
    echo "mem_free_kb=$(grep MemFree /proc/meminfo | awk '{print $2}')"
    echo "mem_avail_kb=$(grep MemAvailable /proc/meminfo | awk '{print $2}')"
    if have sensors; then
      echo "[TEMPS_AFTER]"
      sensors 2>/dev/null | grep -i 'core\|package\|temp' || true
    fi
  } | emit_section "${host}" "POST_STRESS"
}

# ----------------------------
# Run stress test on all nodes
# Each line is prefixed with NODEPREFIX:<hostname>: so we can
# de-interleave the output reliably on the batch host.
# ----------------------------
hr
echo "StressTest Job: ${SLURM_JOB_ID}  Partition: ${SLURM_JOB_PARTITION}  BatchHost: ${BATCH_HOST}"
echo "Nodes:"
scontrol show hostnames "${SLURM_NODELIST}" || true
hr

SRUN_RC=0
if ! srun --ntasks-per-node=1 \
          --kill-on-bad-exit=1 \
          bash -lc "$(declare -f have ttl_run emit_section stress_node); stress_node 2>&1 | sed \"s|^|NODEPREFIX:\$(hostname -s):|\"" \
  | tee -a "${RAW_LOG}.tagged"; then
  SRUN_RC=$?
  echo "WARNING: srun returned non-zero (${SRUN_RC})" >&2
fi

# De-interleave: split tagged lines into per-node blocks, write sequentially
python3 -c "
import sys, re
from collections import defaultdict
node_lines = defaultdict(list)
with open('${RAW_LOG}.tagged', 'r', errors='replace') as f:
    for line in f:
        m = re.match(r'^NODEPREFIX:([^:]+):(.*)', line.rstrip('\n'))
        if m:
            node_lines[m.group(1)].append(m.group(2))
with open('${RAW_LOG}', 'w') as out:
    for node in sorted(node_lines):
        for ln in node_lines[node]:
            out.write(ln + '\n')
print(f'De-interleaved {len(node_lines)} nodes into ${RAW_LOG}')
" 2>&1 || echo "WARNING: de-interleave failed, using tagged file"
# Fallback: if python3 failed, strip prefixes naively
if [ ! -s "${RAW_LOG}" ] && [ -s "${RAW_LOG}.tagged" ]; then
  sed 's/^NODEPREFIX:[^:]*://' "${RAW_LOG}.tagged" > "${RAW_LOG}"
fi

# ----------------------------
# Build summary
# ----------------------------
{
  echo "Stress Test Summary for Job ${SLURM_JOB_ID}"
  echo "BatchHost: ${BATCH_HOST}"
  echo "Raw Log: ${RAW_LOG}"
  hr
  echo "Nodes tested: $(scontrol show hostnames ${SLURM_NODELIST} | wc -l)"
  echo "srun exit code: ${SRUN_RC}"
} | tee "${SUMMARY}"

echo "STRESS:END"

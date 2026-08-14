#!/bin/bash
#
# MAX POWER Stress Test — hammers ALL system components simultaneously.
#
# Unlike the regular stress test (sequential benchmarks), this runs
# CPU + Memory + Storage + Network + GPU stressors IN PARALLEL for a
# sustained duration, with periodic thermal/power monitoring.
#
# Supports both SLURM (sbatch) and standalone execution.
#
# Usage (standalone):
#   DURATION=300 ./max_power_stress.sh          # 5 minutes
#   DURATION=60  THREADS=128 ./max_power_stress.sh
#
# SLURM variables used when available:
#   SLURM_JOB_ID, SLURM_NODELIST, SLURM_JOB_PARTITION, REMOTE_DIR
#
#SBATCH --job-name=max-power-stress
#SBATCH --time=00:30:00
#SBATCH --exclusive
#SBATCH --export=ALL

set -Euo pipefail

# ── Configuration ─────────────────────────────────────────────────────────
DURATION="${DURATION:-300}"            # Total test duration in seconds
MONITOR_INTERVAL="${MONITOR_INTERVAL:-5}"   # Seconds between monitor snapshots
THREADS="${THREADS:-$(nproc 2>/dev/null || echo 4)}"
MEM_ALLOC_GB="${MEM_ALLOC_GB:-0}"      # 0 = auto (70% of free RAM)
IO_FILE_SIZE_MB="${IO_FILE_SIZE_MB:-4096}"  # Size of I/O test file
HOST="$(hostname -s)"
OUT_DIR="${REMOTE_DIR:-${SLURM_SUBMIT_DIR:-/tmp}}"
JOB_TAG="${SLURM_JOB_ID:-standalone_$$}"
RESULT_FILE="${OUT_DIR}/maxpower_${JOB_TAG}_${HOST}.json"
RAW_LOG="${OUT_DIR}/maxpower_raw_${JOB_TAG}.log"

have() { command -v "$1" &>/dev/null; }

# ── Auto-detect memory allocation ─────────────────────────────────────────
if [ "$MEM_ALLOC_GB" -eq 0 ] 2>/dev/null; then
    avail_kb=$(grep MemAvailable /proc/meminfo 2>/dev/null | awk '{print $2}')
    avail_gb=$(( ${avail_kb:-0} / 1024 / 1024 ))
    MEM_ALLOC_GB=$(( avail_gb * 70 / 100 ))
    [ "$MEM_ALLOC_GB" -lt 1 ] && MEM_ALLOC_GB=1
fi

echo "================================================================="
echo "  MAX POWER STRESS TEST"
echo "  Host:     ${HOST}"
echo "  Duration: ${DURATION}s"
echo "  Threads:  ${THREADS}"
echo "  MemAlloc: ${MEM_ALLOC_GB} GB (70% of free)"
echo "  IO Size:  ${IO_FILE_SIZE_MB} MB"
echo "  Job:      ${JOB_TAG}"
echo "================================================================="

# ── Monitoring: collect thermal/power/freq snapshots ──────────────────────
MONITOR_LOG="${OUT_DIR}/maxpower_monitor_${JOB_TAG}_${HOST}.csv"

monitor_loop() {
    echo "timestamp,cpu_freq_mhz,cpu_temp_c,gpu_temp_c,gpu_power_w,gpu_util_pct,mem_used_gb,load_1m,load_5m,io_util_pct" > "$MONITOR_LOG"

    local end_time=$(( $(date +%s) + DURATION + 30 ))
    while [ "$(date +%s)" -lt "$end_time" ]; do
        local ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)

        # CPU frequency (average across all cores)
        local freq="0"
        if [ -f /proc/cpuinfo ]; then
            freq=$(awk '/cpu MHz/ {sum+=$NF; n++} END {if(n>0) printf "%.0f", sum/n; else print 0}' /proc/cpuinfo 2>/dev/null || echo 0)
        fi

        # CPU temperature
        local cpu_temp="0"
        if have sensors; then
            cpu_temp=$(sensors 2>/dev/null | awk '/Package id 0:|Tctl:/ {gsub(/[^0-9.]/, "", $NF); print $NF; exit}' || echo 0)
        elif [ -f /sys/class/thermal/thermal_zone0/temp ]; then
            cpu_temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0)
        elif [ -f /sys/class/hwmon/hwmon0/temp1_input ]; then
            cpu_temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/hwmon/hwmon0/temp1_input 2>/dev/null || echo 0)
        fi

        # GPU stats
        local gpu_temp="0" gpu_power="0" gpu_util="0"
        if have nvidia-smi; then
            local gpu_csv
            gpu_csv=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu --format=csv,noheader,nounits 2>/dev/null | head -1)
            if [ -n "$gpu_csv" ]; then
                gpu_temp=$(echo "$gpu_csv" | cut -d',' -f1 | tr -d ' ')
                gpu_power=$(echo "$gpu_csv" | cut -d',' -f2 | tr -d ' ')
                gpu_util=$(echo "$gpu_csv" | cut -d',' -f3 | tr -d ' ')
            fi
        fi

        # Memory used
        local mem_used=$(awk '/MemTotal:/{t=$2} /MemAvailable:/{a=$2} END{printf "%.1f", (t-a)/1024/1024}' /proc/meminfo 2>/dev/null || echo 0)

        # Load average
        local load_1m load_5m
        read -r load_1m load_5m _ < /proc/loadavg 2>/dev/null || { load_1m=0; load_5m=0; }

        # I/O utilization (rough estimate from /proc/diskstats)
        local io_util="0"
        if [ -f /proc/diskstats ]; then
            io_util=$(awk '$3 ~ /^(nvme|sd|vd)/ {io+=$13} END {printf "%.0f", io/10}' /proc/diskstats 2>/dev/null || echo 0)
        fi

        echo "${ts},${freq},${cpu_temp},${gpu_temp},${gpu_power},${gpu_util},${mem_used},${load_1m},${load_5m},${io_util}" >> "$MONITOR_LOG"
        sleep "$MONITOR_INTERVAL"
    done
}

# ── Stressor: CPU — saturate ALL cores with heavy floating-point work ─────
cpu_stressor() {
    echo "[CPU_STRESS] Starting ${THREADS} threads for ${DURATION}s"
    local pids=()
    for i in $(seq 1 "$THREADS"); do
        (
            local end_t=$(( $(date +%s) + DURATION ))
            while [ "$(date +%s)" -lt "$end_t" ]; do
                # Heavy FP: compute primes via trial division
                local n=2
                while [ $n -lt 50000 ] && [ "$(date +%s)" -lt "$end_t" ]; do
                    local d=2 is_p=1
                    while [ $((d*d)) -le $n ]; do
                        [ $((n%d)) -eq 0 ] && { is_p=0; break; }
                        d=$((d+1))
                    done
                    n=$((n+1))
                done
            done
        ) &
        pids+=($!)
    done
    wait "${pids[@]}" 2>/dev/null || true
    echo "[CPU_STRESS] Done"
}

# ── Stressor: Memory — allocate and thrash large memory blocks ────────────
mem_stressor() {
    echo "[MEM_STRESS] Allocating ${MEM_ALLOC_GB}GB, thrashing for ${DURATION}s"
    if have python3; then
        python3 -c "
import time, os, mmap, random

gb = ${MEM_ALLOC_GB}
duration = ${DURATION}
chunk = 1024 * 1024 * 1024  # 1GB chunks
blocks = []

# Allocate
for i in range(gb):
    try:
        b = bytearray(chunk)
        # Touch every page (4KB stride) to force physical allocation
        for j in range(0, len(b), 4096):
            b[j] = i & 0xFF
        blocks.append(b)
    except MemoryError:
        break

allocated = len(blocks)
print(f'[MEM_STRESS] Allocated {allocated}GB, thrashing...')

# Thrash: random read/write across all blocks
end_time = time.time() + duration
ops = 0
while time.time() < end_time:
    bi = random.randint(0, max(0, allocated - 1))
    offset = random.randint(0, chunk - 4096)
    # Write pattern
    for k in range(0, 4096, 8):
        blocks[bi][offset + k] = ops & 0xFF
    # Read pattern (forces cache misses across GB of memory)
    s = 0
    for k in range(0, 4096, 64):
        s += blocks[bi][offset + k]
    ops += 1

del blocks
print(f'[MEM_STRESS] Done. {ops} thrash operations.')
" 2>&1 || echo "[MEM_STRESS] python3 failed, falling back to dd"
    else
        # Fallback: repeated dd to /dev/null
        local end_t=$(( $(date +%s) + DURATION ))
        while [ "$(date +%s)" -lt "$end_t" ]; do
            dd if=/dev/urandom of=/dev/null bs=1M count=256 2>/dev/null
        done
    fi
    echo "[MEM_STRESS] Done"
}

# ── Stressor: Storage I/O — mixed sequential + random I/O ────────────────
io_stressor() {
    echo "[IO_STRESS] ${IO_FILE_SIZE_MB}MB file, mixed workload for ${DURATION}s"
    local tmpdir="/tmp/maxpower_io_${JOB_TAG}_${HOST}"
    mkdir -p "$tmpdir"

    local end_t=$(( $(date +%s) + DURATION ))

    # Parallel I/O workers
    # Worker 1: sequential write/read cycles
    (
        while [ "$(date +%s)" -lt "$end_t" ]; do
            dd if=/dev/zero of="${tmpdir}/seq_file" bs=1M count="$IO_FILE_SIZE_MB" conv=fdatasync 2>/dev/null || true
            sync
            echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
            dd if="${tmpdir}/seq_file" of=/dev/null bs=1M 2>/dev/null || true
            rm -f "${tmpdir}/seq_file"
        done
    ) &
    local pid_seq=$!

    # Worker 2: random 4K writes (simulates database workload)
    (
        local ops=0
        while [ "$(date +%s)" -lt "$end_t" ]; do
            for i in $(seq 1 500); do
                dd if=/dev/urandom of="${tmpdir}/rnd_${i}" bs=4K count=1 2>/dev/null || true
            done
            sync
            rm -f "${tmpdir}"/rnd_*
            ops=$((ops + 500))
        done
        echo "[IO_STRESS] Random 4K ops: ${ops}"
    ) &
    local pid_rnd=$!

    # Worker 3: large file random seeks (if python3 available)
    if have python3; then
        (
            python3 -c "
import os, time, random
tmpdir = '${tmpdir}'
fpath = os.path.join(tmpdir, 'seekfile')
sz = ${IO_FILE_SIZE_MB} * 1024 * 1024
end = time.time() + ${DURATION}
# Create file
with open(fpath, 'wb') as f:
    for _ in range(0, sz, 1048576):
        f.write(os.urandom(1048576))
seeks = 0
with open(fpath, 'r+b') as f:
    while time.time() < end:
        pos = random.randint(0, max(0, sz - 4096))
        f.seek(pos)
        f.read(4096)
        f.seek(pos)
        f.write(os.urandom(4096))
        seeks += 1
os.remove(fpath)
print(f'[IO_STRESS] Random seeks: {seeks}')
" 2>&1 || true
        ) &
        local pid_seek=$!
    fi

    wait $pid_seq $pid_rnd ${pid_seek:-} 2>/dev/null || true
    rm -rf "$tmpdir"
    echo "[IO_STRESS] Done"
}

# ── Stressor: Network — sustained loopback + cross-node if possible ───────
net_stressor() {
    echo "[NET_STRESS] Sustained network load for ${DURATION}s"
    local end_t=$(( $(date +%s) + DURATION ))

    if have iperf3; then
        # Use iperf3 loopback
        iperf3 -s -D -p 18765 2>/dev/null
        (
            while [ "$(date +%s)" -lt "$end_t" ]; do
                iperf3 -c 127.0.0.1 -p 18765 -t 30 -P 4 2>/dev/null || true
            done
        ) &
        local pid_iperf=$!
        wait $pid_iperf 2>/dev/null || true
        pkill -f "iperf3 -s.*18765" 2>/dev/null || true
    else
        # Fallback: dd + nc loopback
        (
            while [ "$(date +%s)" -lt "$end_t" ]; do
                local port=$((19000 + RANDOM % 1000))
                dd if=/dev/zero bs=1M count=256 2>/dev/null | nc -l "$port" > /dev/null 2>&1 &
                local lpid=$!
                sleep 0.2
                dd if=/dev/zero bs=1M count=256 2>/dev/null | nc -q1 127.0.0.1 "$port" > /dev/null 2>&1 || true
                wait $lpid 2>/dev/null || true
            done
        ) &
        local pid_nc=$!
        wait $pid_nc 2>/dev/null || true
    fi
    echo "[NET_STRESS] Done"
}

# ── Stressor: GPU — saturate GPU compute and memory (if available) ────────
gpu_stressor() {
    if ! have nvidia-smi; then
        echo "[GPU_STRESS] No NVIDIA GPU detected, skipping"
        return
    fi

    local gpu_count
    gpu_count=$(nvidia-smi -L 2>/dev/null | wc -l)
    echo "[GPU_STRESS] ${gpu_count} GPU(s) detected, stressing for ${DURATION}s"

    if have python3; then
        python3 -c "
import time, subprocess, os

duration = ${DURATION}
gpu_count = ${gpu_count}
end_time = time.time() + duration

# Try CUDA stress via PyTorch or CuPy
cuda_available = False
try:
    import torch
    if torch.cuda.is_available():
        cuda_available = True
        print(f'[GPU_STRESS] Using PyTorch CUDA on {torch.cuda.device_count()} GPUs')
        devices = [torch.device(f'cuda:{i}') for i in range(min(gpu_count, torch.cuda.device_count()))]
        # Allocate large tensors on each GPU
        tensors = []
        for dev in devices:
            n = 8192  # 8K x 8K matrix ~ 256MB per tensor
            a = torch.randn(n, n, device=dev, dtype=torch.float32)
            b = torch.randn(n, n, device=dev, dtype=torch.float32)
            tensors.append((a, b, dev))
        # Sustained matmul
        ops = 0
        while time.time() < end_time:
            for a, b, dev in tensors:
                c = torch.matmul(a, b)
                ops += 1
            if ops % 10 == 0:
                torch.cuda.synchronize()
        print(f'[GPU_STRESS] PyTorch: {ops} matmul ops')
except ImportError:
    pass

if not cuda_available:
    try:
        import cupy as cp
        print(f'[GPU_STRESS] Using CuPy')
        n = 8192
        a = cp.random.randn(n, n, dtype=cp.float32)
        b = cp.random.randn(n, n, dtype=cp.float32)
        ops = 0
        while time.time() < end_time:
            c = cp.matmul(a, b)
            ops += 1
            if ops % 10 == 0:
                cp.cuda.Stream.null.synchronize()
        print(f'[GPU_STRESS] CuPy: {ops} matmul ops')
    except ImportError:
        # Fallback: nvidia-smi loop (keeps driver busy, light load)
        print('[GPU_STRESS] No CUDA library, using nvidia-smi polling')
        while time.time() < end_time:
            subprocess.run(['nvidia-smi', '-q'], capture_output=True, timeout=10)
            time.sleep(0.5)
" 2>&1 || echo "[GPU_STRESS] python3 CUDA stress failed"
    fi
    echo "[GPU_STRESS] Done"
}

# ── Baseline snapshot ─────────────────────────────────────────────────────
collect_baseline() {
    echo "{"
    echo "  \"host\": \"${HOST}\","
    echo "  \"job_id\": \"${JOB_TAG}\","
    echo "  \"duration_sec\": ${DURATION},"
    echo "  \"threads\": ${THREADS},"
    echo "  \"mem_alloc_gb\": ${MEM_ALLOC_GB},"
    echo "  \"io_size_mb\": ${IO_FILE_SIZE_MB},"
    echo "  \"start_time\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\","

    # CPU info
    local model=$(grep 'model name' /proc/cpuinfo 2>/dev/null | head -1 | cut -d: -f2 | xargs)
    echo "  \"cpu_model\": \"${model}\","
    echo "  \"cpu_threads\": $(nproc 2>/dev/null || echo 0),"

    # Memory
    local mem_total_gb=$(awk '/MemTotal:/ {printf "%.1f", $2/1024/1024}' /proc/meminfo)
    local mem_avail_gb=$(awk '/MemAvailable:/ {printf "%.1f", $2/1024/1024}' /proc/meminfo)
    echo "  \"mem_total_gb\": ${mem_total_gb},"
    echo "  \"mem_available_gb\": ${mem_avail_gb},"

    # CPU temp baseline
    local cpu_temp="0"
    if have sensors; then
        cpu_temp=$(sensors 2>/dev/null | awk '/Package id 0:|Tctl:/ {gsub(/[^0-9.]/, "", $NF); print $NF; exit}' || echo 0)
    elif [ -f /sys/class/thermal/thermal_zone0/temp ]; then
        cpu_temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0)
    fi
    echo "  \"baseline_cpu_temp_c\": ${cpu_temp},"

    # GPU baseline
    local gpu_count=0 gpu_temp_base="0" gpu_power_base="0"
    if have nvidia-smi; then
        gpu_count=$(nvidia-smi -L 2>/dev/null | wc -l)
        local gpu_csv
        gpu_csv=$(nvidia-smi --query-gpu=temperature.gpu,power.draw --format=csv,noheader,nounits 2>/dev/null | head -1)
        if [ -n "$gpu_csv" ]; then
            gpu_temp_base=$(echo "$gpu_csv" | cut -d',' -f1 | tr -d ' ')
            gpu_power_base=$(echo "$gpu_csv" | cut -d',' -f2 | tr -d ' ')
        fi
    fi
    echo "  \"gpu_count\": ${gpu_count},"
    echo "  \"baseline_gpu_temp_c\": ${gpu_temp_base},"
    echo "  \"baseline_gpu_power_w\": ${gpu_power_base},"

    # Load baseline
    local load_1m load_5m load_15m
    read -r load_1m load_5m load_15m _ _ < /proc/loadavg 2>/dev/null || { load_1m=0; load_5m=0; load_15m=0; }
    echo "  \"baseline_load\": [${load_1m}, ${load_5m}, ${load_15m}],"

    echo "  \"status\": \"running\""
    echo "}"
}

# ── Post-stress snapshot ──────────────────────────────────────────────────
collect_results() {
    local start_time="$1"
    local end_time=$(date +%s)
    local actual_dur=$(( end_time - start_time ))

    # Peak values from monitor log
    local peak_cpu_temp="0" peak_gpu_temp="0" peak_gpu_power="0" peak_load="0"
    local avg_freq="0" max_freq="0" min_freq="999999"
    if [ -f "$MONITOR_LOG" ]; then
        # Skip header, process CSV
        peak_cpu_temp=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{if($3+0 > max) max=$3+0} END{print max+0}')
        peak_gpu_temp=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{if($4+0 > max) max=$4+0} END{print max+0}')
        peak_gpu_power=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{if($5+0 > max) max=$5+0} END{print max+0}')
        peak_load=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{if($8+0 > max) max=$8+0} END{print max+0}')
        avg_freq=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{sum+=$2; n++} END{if(n>0) printf "%.0f", sum/n; else print 0}')
        max_freq=$(tail -n +2 "$MONITOR_LOG" | awk -F',' '{if($2+0 > max) max=$2+0} END{printf "%.0f", max+0}')
        min_freq=$(tail -n +2 "$MONITOR_LOG" | awk -F',' 'NR>1{if($2+0 > 0 && $2+0 < min) min=$2+0} END{printf "%.0f", min+0}')
    fi

    # Final temperatures
    local final_cpu_temp="0"
    if have sensors; then
        final_cpu_temp=$(sensors 2>/dev/null | awk '/Package id 0:|Tctl:/ {gsub(/[^0-9.]/, "", $NF); print $NF; exit}' || echo 0)
    elif [ -f /sys/class/thermal/thermal_zone0/temp ]; then
        final_cpu_temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0)
    fi

    local final_gpu_temp="0" final_gpu_power="0"
    if have nvidia-smi; then
        local gpu_csv
        gpu_csv=$(nvidia-smi --query-gpu=temperature.gpu,power.draw --format=csv,noheader,nounits 2>/dev/null | head -1)
        if [ -n "$gpu_csv" ]; then
            final_gpu_temp=$(echo "$gpu_csv" | cut -d',' -f1 | tr -d ' ')
            final_gpu_power=$(echo "$gpu_csv" | cut -d',' -f2 | tr -d ' ')
        fi
    fi

    # Final load + memory
    local load_1m load_5m load_15m
    read -r load_1m load_5m load_15m _ _ < /proc/loadavg 2>/dev/null || { load_1m=0; load_5m=0; load_15m=0; }
    local mem_used=$(awk '/MemTotal:/{t=$2} /MemAvailable:/{a=$2} END{printf "%.1f", (t-a)/1024/1024}' /proc/meminfo 2>/dev/null || echo 0)

    # Detect throttling (frequency drop > 10% from max)
    local throttled="false"
    if [ "$max_freq" -gt 0 ] && [ "$min_freq" -lt 999999 ] && [ "$min_freq" -gt 0 ]; then
        local drop_pct=$(( (max_freq - min_freq) * 100 / max_freq ))
        [ "$drop_pct" -gt 10 ] && throttled="true"
    fi

    cat << ENDJSON
{
  "host": "${HOST}",
  "job_id": "${JOB_TAG}",
  "duration_requested_sec": ${DURATION},
  "duration_actual_sec": ${actual_dur},
  "threads": ${THREADS},
  "mem_alloc_gb": ${MEM_ALLOC_GB},
  "io_size_mb": ${IO_FILE_SIZE_MB},
  "end_time": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "cpu_model": "$(grep 'model name' /proc/cpuinfo 2>/dev/null | head -1 | cut -d: -f2 | xargs)",
  "peak_cpu_temp_c": ${peak_cpu_temp},
  "final_cpu_temp_c": ${final_cpu_temp},
  "peak_gpu_temp_c": ${peak_gpu_temp},
  "final_gpu_temp_c": ${final_gpu_temp},
  "peak_gpu_power_w": ${peak_gpu_power},
  "final_gpu_power_w": ${final_gpu_power},
  "peak_load_1m": ${peak_load},
  "final_load": [${load_1m}, ${load_5m}, ${load_15m}],
  "cpu_freq_avg_mhz": ${avg_freq},
  "cpu_freq_max_mhz": ${max_freq},
  "cpu_freq_min_mhz": ${min_freq},
  "mem_used_gb": ${mem_used},
  "throttle_detected": ${throttled},
  "monitor_log": "${MONITOR_LOG}",
  "status": "completed"
}
ENDJSON
}

# ══════════════════════════════════════════════════════════════════════════
# MAIN: run on this node (called per-node by SLURM srun or standalone)
# ══════════════════════════════════════════════════════════════════════════

run_max_power() {
    mkdir -p "$OUT_DIR"

    echo "<<<MAXPOWER_BEGIN ${HOST}>>>"

    # Baseline
    echo "PHASE=BASELINE"
    collect_baseline | tee "${RESULT_FILE}.baseline"

    # Start monitoring in background
    echo "PHASE=MONITOR_START"
    monitor_loop &
    local monitor_pid=$!

    local start_epoch=$(date +%s)

    # ── Launch ALL stressors simultaneously ────────────────────────
    echo "PHASE=STRESS_START"
    echo "start_time=$(date -u +%Y-%m-%dT%H:%M:%SZ)"

    cpu_stressor &
    local pid_cpu=$!

    mem_stressor &
    local pid_mem=$!

    io_stressor &
    local pid_io=$!

    net_stressor &
    local pid_net=$!

    gpu_stressor &
    local pid_gpu=$!

    echo "[MAIN] All stressors launched: CPU=$pid_cpu MEM=$pid_mem IO=$pid_io NET=$pid_net GPU=$pid_gpu"

    # Wait for all stressors
    local failed=0
    for pid in $pid_cpu $pid_mem $pid_io $pid_net $pid_gpu; do
        wait "$pid" 2>/dev/null || failed=$((failed + 1))
    done

    echo "PHASE=STRESS_DONE"
    echo "stressors_failed=${failed}"

    # Stop monitor
    kill "$monitor_pid" 2>/dev/null || true
    wait "$monitor_pid" 2>/dev/null || true

    # Collect results
    echo "PHASE=RESULTS"
    collect_results "$start_epoch" | tee "$RESULT_FILE"

    echo "<<<MAXPOWER_END ${HOST}>>>"
}

# ── Entry point ───────────────────────────────────────────────────────────

# If running under SLURM with multiple nodes, use srun
if [ -n "${SLURM_JOB_ID:-}" ] && [ "${SLURM_JOB_NUM_NODES:-1}" -gt 1 ]; then
    echo "SLURM multi-node mode: ${SLURM_JOB_NUM_NODES} nodes"
    srun --ntasks-per-node=1 --kill-on-bad-exit=1 \
         bash -lc "$(declare -f have monitor_loop cpu_stressor mem_stressor io_stressor net_stressor gpu_stressor collect_baseline collect_results run_max_power); \
         HOST=\$(hostname -s) OUT_DIR=${OUT_DIR} JOB_TAG=${JOB_TAG} DURATION=${DURATION} THREADS=${THREADS} MEM_ALLOC_GB=${MEM_ALLOC_GB} IO_FILE_SIZE_MB=${IO_FILE_SIZE_MB} MONITOR_INTERVAL=${MONITOR_INTERVAL} RESULT_FILE=${OUT_DIR}/maxpower_${JOB_TAG}_\$(hostname -s).json MONITOR_LOG=${OUT_DIR}/maxpower_monitor_${JOB_TAG}_\$(hostname -s).csv RAW_LOG=${RAW_LOG} run_max_power" \
    2>&1 | tee -a "$RAW_LOG"
else
    # Single node (standalone or single-node SLURM)
    run_max_power 2>&1 | tee -a "$RAW_LOG"
fi

echo ""
echo "================================================================="
echo "  MAX POWER STRESS TEST COMPLETE"
echo "  Results: ${OUT_DIR}/maxpower_${JOB_TAG}_*.json"
echo "  Monitor: ${OUT_DIR}/maxpower_monitor_${JOB_TAG}_*.csv"
echo "  Raw Log: ${RAW_LOG}"
echo "================================================================="

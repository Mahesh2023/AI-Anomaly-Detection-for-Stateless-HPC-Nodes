#!/bin/bash
#
# SLURM Health Check – runs one task per node and aggregates results on the BatchHost
#
#SBATCH --job-name=node-health
#SBATCH --time=01:00:00
#SBATCH --exclusive
#SBATCH --export=ALL
# NOTE: Do NOT hardcode -N or -p here. The launcher sets:
#       -p <partition> -N <node_count> --ntasks-per-node=1 --exclusive
# Logs are also set by the launcher:
#       --chdir=${REMOTE_DIR} --output=${REMOTE_DIR}/slurm-%j.out --error=${REMOTE_DIR}/slurm-%j.err

set -Eeuo pipefail

# ------------- Debug / traps -------------
hr() { printf '%*s\n' 80 | tr ' ' '='; }

SUMMARY=""
RAW_LOG=""
OUT_DIR=""
BATCH_HOST=""
CLUSTER_JSON=""

ON_ERR() {
  echo "ERR: Job ${SLURM_JOB_ID:-?} failed at line ${BASH_LINENO[0]:-?} (cmd: ${BASH_COMMAND:-?})" >&2
}
trap ON_ERR ERR

emit_minimal_summary_json() {
  # Minimal JSON output when parsing didn't happen
  {
    echo "{"
    echo "  \"job_id\": ${SLURM_JOB_ID:-0},"
    echo "  \"partition\": \"${SLURM_JOB_PARTITION:-}\","
    echo "  \"batch_host\": \"${BATCH_HOST:-}\","
    echo "  \"raw_log\": \"${RAW_LOG:-}\","
    echo "  \"totals\": {\"total_nodes\": 0, \"ok\": 0, \"warn_unknown\": 0},"
    echo "  \"nodes\": []"
    echo "}"
  } > "$CLUSTER_JSON" || true
  echo "CHK:EXIT wrote minimal JSON at $CLUSTER_JSON"
}

ON_EXIT() {
  # Always ensure text summary exists
  if [[ -n "$SUMMARY" && ! -s "$SUMMARY" ]]; then
    {
      echo "Health Summary for Job ${SLURM_JOB_ID}"
      echo "BatchHost: ${BATCH_HOST}"
      echo "Raw Log  : ${RAW_LOG}"
      echo "Per-node : ${OUT_DIR}/nodes/<node>.txt"
      hr
      echo "NOTE: Minimal summary written by EXIT trap."
      echo "      The job likely ended before per-node parsing."
    } > "$SUMMARY" || true
    echo "CHK:EXIT wrote minimal summary at $SUMMARY"
  fi

  # Ensure cluster JSON exists (minimal) if not already created
  if [[ -n "$CLUSTER_JSON" && ! -s "$CLUSTER_JSON" ]]; then
    emit_minimal_summary_json
  fi

  # Try to package whatever exists
  if [[ -n "$OUT_DIR" && -n "${SLURM_JOB_ID:-}" ]]; then
    if command -v tar >/dev/null 2>&1; then
      tar -C "${OUT_DIR}" -czf "${OUT_DIR}/health_${SLURM_JOB_ID}.tar.gz" \
          "nodes" "$(basename "${RAW_LOG}")" 2>/dev/null || true
      if [[ -f "${OUT_DIR}/health_${SLURM_JOB_ID}.tar.gz" ]]; then
        echo "CHK:EXIT created ${OUT_DIR}/health_${SLURM_JOB_ID}.tar.gz"
      else
        echo "CHK:EXIT tar attempt did not produce archive (check permissions/paths)"
      fi
    else
      echo "CHK:EXIT 'tar' not found on BatchHost; skipping archive."
    fi
  fi
}
trap ON_EXIT EXIT

echo "CHK:START"

# ----------------------------
# Configuration
# ----------------------------
OUT_DIR="${REMOTE_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
NODES_DIR="${OUT_DIR}/nodes"
RAW_LOG="${OUT_DIR}/health_raw_${SLURM_JOB_ID}.log"
SUMMARY="${OUT_DIR}/result_${SLURM_JOB_ID}.txt"
CLUSTER_JSON="${OUT_DIR}/result_${SLURM_JOB_ID}.json"

mkdir -p "${OUT_DIR}" "${NODES_DIR}"
: > "${RAW_LOG}"
: > "${SUMMARY}"   # create empty so EXIT trap can fill it if needed
: > "${CLUSTER_JSON}"

echo "CHK:PATH out_dir=${OUT_DIR}"

# Batch host
BATCH_HOST="$(scontrol show job ${SLURM_JOB_ID} | sed -n 's/.*BatchHost=\([^ ]*\).*/\1/p')"
: "${BATCH_HOST:?Failed to detect BatchHost}"
echo "CHK:BATCH_HOST ${BATCH_HOST}"

# Helpers
have() { command -v "$1" &>/dev/null; }
ttl_run() { local t="$1"; shift; if have timeout; then timeout --preserve-status "${t}" "$@"; else "$@"; fi; }

emit_section() {
  # Safe markers for bash parsing
  local node="$1"; shift
  local section="$1"; shift
  echo "[[[BEGIN_NODE ${node}]]]"
  echo "SECTION=${section}"
  cat
  echo "[[[END_NODE ${node}]]]"
}

probe_node() {
  local host="${SLURMD_NODENAME:-$(hostname -s)}"
  {
    echo "node=${host}"
    echo "timestamp=$(date -Iseconds)"
    echo "kernel=$(uname -r)"
    echo "os=$(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d '\"')"
    echo "uptime=$(uptime -p 2>/dev/null || uptime)"
    echo "loadavg=$(cat /proc/loadavg 2>/dev/null | awk '{print $1,$2,$3}')"
    echo "slurmd_active=$(systemctl is-active slurmd 2>/dev/null || echo unknown)"
  } | emit_section "${host}" "BASIC"

  if have lscpu; then
    { lscpu; } | emit_section "${host}" "CPU"
  fi

  { 
    echo "[MEMORY]"
    if have free; then free -h; fi
    echo
    echo "[TOPLINES]"
    grep -E 'MemTotal|MemFree|MemAvailable|SwapTotal|SwapFree|HugePages_Total|HugePages_Free|Hugepagesize' /proc/meminfo 2>/dev/null || true
    echo
    if [ -r /sys/kernel/mm/transparent_hugepage/enabled ]; then
      echo "[THP] $(cat /sys/kernel/mm/transparent_hugepage/enabled)"
    fi
    if have numactl; then
      echo
      echo "[NUMA]"
      numactl --hardware
    fi
  } | emit_section "${host}" "MEMORY"

  {
    echo "[FILESYSTEMS]"
    df -hT 2>/dev/null || df -h
    echo
    echo "[BLOCK DEVICES]"
    lsblk -e7 -o NAME,TYPE,SIZE,ROTA,MOUNTPOINT 2>/dev/null || lsblk
    echo
    if have iostat; then
      echo "[IOSTAT (1 sample)]"
      ttl_run 8 iostat -x 1 1 || true
    fi
    if have smartctl; then
      echo
      echo "[SMART SUMMARY]"
      for d in /dev/sd? /dev/nvme?n?; do
        [ -e "$d" ] || continue
        echo "--- $d ---"
        ttl_run 6 smartctl -H "$d" 2>/dev/null || true
      done
    fi
    if have nvme; then
      echo
      echo "[NVME SMART]"
      for n in /dev/nvme?n?; do
        [ -e "$n" ] || continue
        echo "--- $n ---"
        ttl_run 6 nvme smart-log "$n" 2>/dev/null || true
      done
    fi
  } | emit_section "${host}" "STORAGE"

  {
    echo "[IP LINKS]"
    if have ip; then ip -br addr; fi
    echo
    if have ethtool; then
      for iface in $(ls /sys/class/net 2>/dev/null); do
        [ "$iface" = "lo" ] && continue
        echo "--- $iface ---"
        ttl_run 5 ethtool "$iface" 2>/dev/null | sed 's/^/  /' || true
      done
    fi
    echo
    if have ss; then
      echo "[LISTEN SOCKETS (top 10)]"
      ss -lntp 2>/dev/null | head -n 12
    fi
    echo
    if have ibv_devinfo; then
      echo "[RDMA/IB]"
      ibv_devinfo 2>/dev/null || true
    elif have ibstat; then
      echo "[IBSTAT]"
      ibstat 2>/dev/null || true
    fi
  } | emit_section "${host}" "NETWORK"

  if have nvidia-smi; then
    {
      echo "[DRIVER & GPUs]"
      ttl_run 6 nvidia-smi -L || true
      echo
      ttl_run 6 nvidia-smi -a || true
      echo
      echo "[UTIL (1 sample)]"
      ttl_run 6 nvidia-smi --query-gpu=timestamp,index,name,uuid,temperature.gpu,utilization.gpu,utilization.memory,memory.total,memory.used --format=csv,noheader || true
      echo
      echo "[GPU PROCESSES]"
      ttl_run 6 nvidia-smi pmon -c 1 2>/dev/null || true
    } | emit_section "${host}" "GPU"
  fi

  {
    echo "[CLOCK]"
    if have chronyc; then chronyc tracking 2>/dev/null || true; fi
    if have ntpq; then ntpq -p 2>/dev/null || true; fi
  } | emit_section "${host}" "TIME_SYNC"

  {
    echo "[TEMPERATURES]"
    if have sensors; then sensors 2>/dev/null || true; fi
  } | emit_section "${host}" "THERMALS"

  {
    echo "[SLURM]"
    scontrol -V 2>/dev/null || slurmd -V 2>/dev/null || true
    echo
    echo "[RECENT DMSG (errors/warns)]"
    dmesg --time-format iso 2>/dev/null | grep -Ei 'error|fail|fault|gpu|nvme|ib|mlx|xid|reset|link down' | tail -n 50 || true
  } | emit_section "${host}" "SLURM_OS_LOGS"
}

# ----------------------------
# Parallel per-node probe
# ----------------------------
hr
echo "Job: ${SLURM_JOB_ID}  Partition: ${SLURM_JOB_PARTITION}  SubmitHost: ${SLURM_SUBMIT_HOST}  BatchHost: ${BATCH_HOST}"
echo "Nodes allocated:"
scontrol show hostnames "${SLURM_NODELIST}" || true
hr
echo "CHK:BEFORE-SRUN"

# Run one task per node; capture srun RC correctly even with a pipe
SRUN_RC=0
set +e
srun --ntasks-per-node=1 \
     --kill-on-bad-exit=1 \
     bash -lc "$(declare -f have ttl_run emit_section probe_node); probe_node" \
| tee -a "${RAW_LOG}"
SRUN_RC=${PIPESTATUS[0]}
set -e

if (( SRUN_RC != 0 )); then
  echo "WARNING: srun returned non-zero (${SRUN_RC}); see ${RAW_LOG}" >&2
fi
echo "CHK:AFTER-SRUN RC=${SRUN_RC}"

# ----------------------------
# Parse and write per-node files, build summary & JSON
# ----------------------------
declare -A node_status
declare -A node_warns

current_node=""
current_section=""
buf=""
nodes_found=0

re_begin='^\[\[\[BEGIN_NODE[[:space:]]+(.+)\]\]\]$'
re_end='^\[\[\[END_NODE[[:space:]]+(.+)\]\]\]$'

while IFS= read -r line; do
  if [[ "$line" =~ $re_begin ]]; then
    current_node="${BASH_REMMATCH[1]}"
  fi
done <<< ""  # placeholder: ensured variables exist

# Re-run actual parse loop
current_node=""; current_section=""; buf=""
while IFS= read -r line; do
  if [[ "$line" =~ $re_begin ]]; then
    current_node="${BASH_REMATCH[1]}"
    buf=""
    continue
  fi
  if [[ "$line" =~ ^SECTION=(.+)$ ]]; then
    current_section="${BASH_REMATCH[1]}"
    buf+=$'\n'"--- ${current_section} ---"$'\n'
    continue
  fi
  if [[ "$line" =~ $re_end ]]; then
    nodes_found=$((nodes_found+1))
    node_file="${NODES_DIR}/${current_node}.txt"
    {
      echo "Node: ${current_node}"
      echo "Job: ${SLURM_JOB_ID}"
      hr
      printf "%s\n" "${buf}"
    } > "${node_file}"
    status="OK"
    warns=()
    grep -q "slurmd_active=active" "${node_file}" || warns+=("slurmd!=active")
    grep -qi "link down" "${node_file}" && warns+=("net_link_down")
    grep -qiE "(Xid|GPU has fallen off the bus|GPU Error)" "${node_file}" && warns+=("gpu_error")
    grep -qi "SMART overall-health:.*(FAILED|BAD)" "${node_file}" && warns+=("disk_smart")
    grep -qi "TIME_SYNC.*offset.*[1-9][0-9]\." "${node_file}" && warns+=("ntp_offset_high") || true
    if [ ${#warns[@]} -gt 0 ]; then
      status="WARN"
    fi
    node_status["${current_node}"]="${status}"
    node_warns["${current_node}"]="$(IFS=,; echo "${warns[*]}")"
    current_node=""
    current_section=""
    buf=""
    continue
  fi
  buf+="${line}"$'\n'
done < "${RAW_LOG}"

# Build text summary
total=0; ok=0; warn=0
{
  echo "Health Summary for Job ${SLURM_JOB_ID}"
  echo "BatchHost: ${BATCH_HOST}"
  echo "Raw Log  : ${RAW_LOG}"
  echo "Per-node : ${NODES_DIR}/<node>.txt"
  hr
  printf "%-32s  %-6s  %s\n" "NODE" "STATE" "FLAGS"
  hr
  for nf in "${NODES_DIR}"/*.txt; do
    [ -e "$nf" ] || continue
    node="$(basename "$nf" .txt)"
    state="${node_status[$node]:-UNKNOWN}"
    flags="${node_warns[$node]:-}"
    printf "%-32s  %-6s  %s\n" "$node" "$state" "$flags"
    total=$((total+1))
    [ "$state" = "OK" ] && ok=$((ok+1)) || warn=$((warn+1))
  done
  hr
  if [ "$nodes_found" -eq 0 ]; then
    echo "NOTE: No per-node output captured. srun may have failed to launch tasks or allocation was empty."
  fi
  echo "Total nodes: ${total} | OK: ${ok} | WARN/UNKNOWN: ${warn}"
  echo "CHK:SUMMARY-DONE nodes_found=${nodes_found} srun_rc=${SRUN_RC}"
} | tee "${SUMMARY}"

# Build compact JSON on the BatchHost (cluster JSON)
{
  echo "{"
  echo "  \"job_id\": ${SLURM_JOB_ID},"
  echo "  \"partition\": \"${SLURM_JOB_PARTITION}\","
  echo "  \"batch_host\": \"${BATCH_HOST}\","
  echo "  \"raw_log\": \"${RAW_LOG}\","
  echo "  \"totals\": {\"total_nodes\": ${total}, \"ok\": ${ok}, \"warn_unknown\": ${warn}},"
  echo "  \"nodes\": ["
  first=1
  for nf in "${NODES_DIR}"/*.txt; do
    [ -e "$nf" ] || continue
    node="$(basename "$nf" .txt)"
    state="${node_status[$node]:-UNKNOWN}"
    flags="${node_warns[$node]:-}"
    # split flags to array
    IFS=',' read -r -a arr <<< "$flags"
    if [ $first -eq 0 ]; then echo ","; fi
    first=0
    printf '    {"node":"%s","state":"%s","flags":[' "$node" "$state"
    ffirst=1
    for f in "${arr[@]}"; do
      [ -z "$f" ] && continue
      if [ $ffirst -eq 0 ]; then printf ','; fi
      ffirst=0
      printf '"%s"' "$f"
    done
    printf "]}"
  done
  echo
  echo "  ]"
  echo "}"
} > "${CLUSTER_JSON}"
echo "CHK:JSON-WRITE ${CLUSTER_JSON}"

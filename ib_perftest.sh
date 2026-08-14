#!/usr/bin/env bash
# =============================================================================
# IB Perftest — InfiniBand bandwidth & latency benchmark across SLURM nodes
#
# Runs ib_write_bw and ib_read_bw between all pairs of IB-active nodes.
# Designed to be submitted via sbatch from submit_perftest.py.
#
# Output format: structured markers for parser (<<<BEGIN_PAIR ...>>>)
# =============================================================================

set -euo pipefail

DURATION=${PERFTEST_DURATION:-5}
MSG_SIZE=${PERFTEST_MSG_SIZE:-65536}
IB_DEV=${PERFTEST_IB_DEV:-mlx5_0}
IB_PORT=${PERFTEST_IB_PORT:-1}
BASE_PORT=18515

echo "=== IB PERFTEST START ==="
echo "timestamp=$(date -Iseconds)"
echo "duration=$DURATION"
echo "msg_size=$MSG_SIZE"
echo "ib_dev=$IB_DEV"

# Discover IB-active nodes and their IB IPs
declare -A NODE_IB_IP
ACTIVE_NODES=()

HOSTLIST=$(scontrol show hostnames "$SLURM_JOB_NODELIST")
echo "job_nodes=$HOSTLIST"

for node in $HOSTLIST; do
    # Get IB IP from ibp174s0 interface
    ib_ip=$(srun --nodes=1 --nodelist="$node" --ntasks=1 \
        bash -c 'ip -4 addr show ibp174s0 2>/dev/null | grep inet | awk "{print \$2}" | cut -d/ -f1' 2>/dev/null || true)
    ib_ip=$(echo "$ib_ip" | tr -d '[:space:]')

    # Check IB port state
    ib_state=$(srun --nodes=1 --nodelist="$node" --ntasks=1 \
        bash -c "ibstat $IB_DEV 2>/dev/null | grep 'State:' | head -1 | awk '{print \$2}'" 2>/dev/null || true)
    ib_state=$(echo "$ib_state" | tr -d '[:space:]')

    echo "node_discovery: $node ib_ip=$ib_ip ib_state=$ib_state"

    if [[ -n "$ib_ip" && "$ib_state" == "Active" ]]; then
        NODE_IB_IP[$node]=$ib_ip
        ACTIVE_NODES+=("$node")
    fi
done

NUM_ACTIVE=${#ACTIVE_NODES[@]}
echo "active_ib_nodes=$NUM_ACTIVE"
echo "active_list=${ACTIVE_NODES[*]}"

if [[ $NUM_ACTIVE -lt 2 ]]; then
    echo "ERROR: Need at least 2 IB-active nodes for perftest, found $NUM_ACTIVE"
    echo "=== IB PERFTEST END ==="
    exit 1
fi

# Run pairwise bandwidth tests
PAIR_IDX=0
for ((i=0; i<NUM_ACTIVE; i++)); do
    for ((j=i+1; j<NUM_ACTIVE; j++)); do
        SERVER=${ACTIVE_NODES[$i]}
        CLIENT=${ACTIVE_NODES[$j]}
        SERVER_IP=${NODE_IB_IP[$SERVER]}
        PORT=$((BASE_PORT + PAIR_IDX))
        PAIR_IDX=$((PAIR_IDX + 1))

        echo ""
        echo "<<<BEGIN_PAIR ${SERVER} ${CLIENT}>>>"
        echo "server=$SERVER"
        echo "client=$CLIENT"
        echo "server_ib_ip=$SERVER_IP"
        echo "port=$PORT"

        # --- ib_write_bw ---
        echo "test=ib_write_bw"
        # Start server in background
        srun --nodes=1 --nodelist="$SERVER" --ntasks=1 \
            ib_write_bw -d "$IB_DEV" -p "$PORT" -s "$MSG_SIZE" -D "$DURATION" --report_gbits -F 2>/dev/null &
        SERVER_PID=$!
        sleep 2

        # Run client
        BW_OUT=$(srun --nodes=1 --nodelist="$CLIENT" --ntasks=1 \
            ib_write_bw -d "$IB_DEV" -p "$PORT" -s "$MSG_SIZE" -D "$DURATION" --report_gbits -F "$SERVER_IP" 2>/dev/null || echo "FAILED")
        wait $SERVER_PID 2>/dev/null || true

        echo "ib_write_bw_output_start"
        echo "$BW_OUT"
        echo "ib_write_bw_output_end"

        # --- ib_read_bw ---
        PORT2=$((PORT + 1000))
        echo "test=ib_read_bw"
        srun --nodes=1 --nodelist="$SERVER" --ntasks=1 \
            ib_read_bw -d "$IB_DEV" -p "$PORT2" -s "$MSG_SIZE" -D "$DURATION" --report_gbits -F 2>/dev/null &
        SERVER_PID=$!
        sleep 2

        RD_OUT=$(srun --nodes=1 --nodelist="$CLIENT" --ntasks=1 \
            ib_read_bw -d "$IB_DEV" -p "$PORT2" -s "$MSG_SIZE" -D "$DURATION" --report_gbits -F "$SERVER_IP" 2>/dev/null || echo "FAILED")
        wait $SERVER_PID 2>/dev/null || true

        echo "ib_read_bw_output_start"
        echo "$RD_OUT"
        echo "ib_read_bw_output_end"

        echo "<<<END_PAIR ${SERVER} ${CLIENT}>>>"
    done
done

echo ""
echo "=== IB PERFTEST END ==="

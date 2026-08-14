"""
IB Perftest Launcher — ClusterShell Edition.

Runs ib_write_bw and ib_read_bw directly on cluster nodes via SSH
using ClusterShell. No SLURM required.

Discovery: probes all known nodes for active IB ports.
Execution: server-client pairs, server starts first, client connects after delay.
Output: same JSON format as the SLURM-based version for dashboard compatibility.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

try:
    from ClusterShell.Event import EventHandler
    from ClusterShell.Task import task_self
    from ClusterShell.Worker.Ssh import WorkerSsh
    HAS_CLUSTERSHELL = True
except ImportError:
    HAS_CLUSTERSHELL = False
    # Provide a stub so class definitions don't fail at import time.
    class EventHandler:  # noqa: F811
        pass

from settings import IB_DEVICE, OUTPUTS_DIR
from ssh_utils import (
    SLURM_CONTROLLER,
    get_node_ib_status,
    get_slurm_nodes,
    ssh_run_on_node,
    ssh_run_parallel,
)

LOCAL_OUT_DIR = OUTPUTS_DIR
CONTROLLER = SLURM_CONTROLLER
IB_DEV = IB_DEVICE
DEFAULT_PORT = 18515
DEFAULT_MSG_SIZE = 65536
DEFAULT_DURATION = 5
SERVER_STARTUP_DELAY = 2  # seconds to wait for server before starting client


# =========================================
# NODE DISCOVERY
# =========================================

def _discover_via_clustershell(nodes):
    """Discover nodes with active IB ports via ClusterShell (direct SSH)."""
    if not HAS_CLUSTERSHELL:
        return [], []

    nodeset = ",".join(nodes)
    results = {}
    lock = threading.Lock()

    class DiscoveryHandler(EventHandler):
        def ev_read(self, worker, node, sname, msg):
            decoded = msg.decode("utf-8", errors="replace")
            with lock:
                results.setdefault(node, []).append(decoded)

    try:
        task = task_self()
        handler = DiscoveryHandler()
        cmd = (
            f"ibstat {IB_DEV} 2>/dev/null | grep -E 'State|Rate' | head -4; "
            f"echo '---IP---'; hostname -I | awk '{{print $1}}'"
        )
        worker = WorkerSsh(nodes=nodeset, handler=handler, command=cmd, timeout=15)
        task.schedule(worker)
        task.resume()
    except Exception as e:
        logger.error("  [ClusterShell] Discovery failed: %s", e)
        return [], []

    active_nodes = []
    node_info = []
    for node in sorted(results):
        lines = results[node]
        ip = ""
        state = "Down"
        rate = "0"
        for line in lines:
            if "---IP---" in line:
                continue
            if "State:" in line:
                state = line.split("State:")[1].strip()
            elif "Rate:" in line:
                rate = line.split("Rate:")[1].strip()
            elif re.match(r"^\d+\.\d+\.\d+\.\d+", line.strip()):
                ip = line.strip()

        is_active = state == "Active"
        info = {
            "node": node, "ip": ip, "ib_state": state,
            "ib_rate": rate, "ib_dev": IB_DEV, "active": is_active,
        }
        node_info.append(info)
        if is_active:
            active_nodes.append(node)
        status = "ACTIVE" if is_active else "DOWN"
        logger.debug("  node_discovery: %s ip=%s IB=%s rate=%s [%s]", node, ip, state, rate, status)

    return active_nodes, node_info


def _discover_via_ssh_utils(nodes):
    """Discover nodes with active IB ports via ssh_utils (jump-host SSH)."""
    if not nodes:
        try:
            slurm_nodes = get_slurm_nodes()
            if slurm_nodes:
                nodes = slurm_nodes
                logger.info("  [ssh_utils] Got %d nodes from SLURM", len(nodes))
        except Exception as e:
            logger.error("  [ssh_utils] Could not get SLURM nodes: %s", e)

    if not nodes:
        logger.warning("  [ssh_utils] No nodes to check — SLURM returned nothing.")
        return [], []

    logger.info("  [ssh_utils] Checking IB status on %d nodes via %s...", len(nodes), SLURM_CONTROLLER)
    ib_map = get_node_ib_status(nodes, ib_dev=IB_DEV)

    active_nodes = []
    node_info = []
    for node in sorted(ib_map):
        ip = ib_map[node]
        is_active = ip is not None
        info = {
            "node": node, "ip": ip or "",
            "ib_state": "Active" if is_active else "Down",
            "ib_rate": "", "ib_dev": IB_DEV, "active": is_active,
        }
        node_info.append(info)
        if is_active:
            active_nodes.append(node)
        status = "ACTIVE" if is_active else "DOWN"
        logger.debug("  node_discovery: %s ip=%s IB=%s [%s]", node, ip or 'N/A', 'Active' if is_active else 'Down', status)

    return active_nodes, node_info


def discover_ib_nodes(node_list=None):
    """Discover nodes with active IB ports. Always resolves node list from SLURM first."""
    nodes = list(node_list) if node_list else []

    if not nodes:
        logger.info("  [discovery] Fetching node list from SLURM (sinfo)...")
        try:
            slurm_nodes = get_slurm_nodes()
            if slurm_nodes:
                nodes = slurm_nodes
                logger.info("  [discovery] SLURM returned %d node(s): %s", len(nodes), nodes)
            else:
                logger.warning("  [discovery] SLURM returned no nodes.")
        except Exception as e:
            logger.error("  [discovery] Could not query SLURM: %s", e)

    if not nodes:
        logger.warning("  [discovery] No nodes available — cannot run IB discovery.")
        return [], []

    if HAS_CLUSTERSHELL:
        logger.info("  [discovery] Trying ClusterShell (direct SSH)...")
        active, info = _discover_via_clustershell(nodes)
        if info:
            return active, info
        logger.info("  [discovery] ClusterShell returned no results, falling back to ssh_utils...")
    else:
        logger.info("  [discovery] ClusterShell not available, using ssh_utils...")

    return _discover_via_ssh_utils(nodes)


# =========================================
# PERFTEST EXECUTION
# =========================================

class PairTestHandler(EventHandler):
    """Handles a single server-client ib_*_bw test pair."""

    def __init__(self, task, client_node, client_cmd, test_name):
        self.task = task
        self.client_node = client_node
        self.client_cmd = client_cmd
        self.test_name = test_name
        self.client_scheduled = False
        self.output_lines = []
        self.return_codes = {}
        self.lock = threading.Lock()

    def ev_read(self, worker, node, sname, msg):
        decoded = msg.decode("utf-8", errors="replace")
        with self.lock:
            self.output_lines.append((node, decoded))

    def ev_timer(self, timer):
        if not self.client_scheduled:
            self.client_scheduled = True
            client_worker = WorkerSsh(
                nodes=self.client_node, handler=self,
                command=self.client_cmd, timeout=120,
            )
            self.task.schedule(client_worker)

    def ev_hup(self, worker, node, rc):
        with self.lock:
            self.return_codes[node] = rc
        if rc != 0:
            logger.warning("    [%s] %s exited with rc=%d", self.test_name, node, rc)

    def get_client_output(self):
        with self.lock:
            return "\n".join(
                line for node, line in self.output_lines
                if node == self.client_node
            )


def _run_bw_test_clustershell(server_node, client_node, server_ip, test_type, msg_size, duration, port):
    """Run a BW test via ClusterShell (direct SSH)."""
    bw_cmd = f"ib_{test_type}_bw"
    server_cmd = (
        f"{bw_cmd} -d {IB_DEV} -p {port} -s {msg_size} "
        f"-D {duration} -F --report_gbits -q 1"
    )
    client_cmd = (
        f"{bw_cmd} -d {IB_DEV} -p {port} -s {msg_size} "
        f"-D {duration} -F --report_gbits -q 1 {server_ip}"
    )

    task = task_self()
    handler = PairTestHandler(task, client_node, client_cmd, f"{bw_cmd}")

    server_worker = WorkerSsh(
        nodes=server_node, handler=handler,
        command=server_cmd, timeout=duration + 30,
    )
    task.schedule(server_worker)
    task.timer(SERVER_STARTUP_DELAY, handler)
    task.resume()

    raw_output = handler.get_client_output()
    return _parse_bw_output(raw_output)


def _run_bw_test_ssh_utils(server_node, client_node, server_ip, test_type, msg_size, duration, port):
    """Run a BW test via ssh_utils (jump-host SSH)."""
    bw_cmd = f"ib_{test_type}_bw"
    server_cmd = (
        f"nohup {bw_cmd} -d {IB_DEV} -p {port} -s {msg_size} "
        f"-D {duration} -F --report_gbits -q 1 "
        f"> /tmp/_perftest_srv_{test_type}_{port}.out 2>&1 & "
        f"echo PID=$!; sleep 0.5"
    )
    client_cmd = (
        f"{bw_cmd} -d {IB_DEV} -p {port} -s {msg_size} "
        f"-D {duration} -F --report_gbits -q 1 {server_ip}"
    )

    rc_s, out_s, _ = ssh_run_on_node(server_node, server_cmd, timeout=10, quiet=True)
    srv_pid = ""
    for line in out_s.splitlines():
        if line.startswith("PID="):
            srv_pid = line.split("=")[1].strip()

    time.sleep(SERVER_STARTUP_DELAY)

    rc_c, out_c, err_c = ssh_run_on_node(client_node, client_cmd, timeout=duration + 15, quiet=True)

    if srv_pid:
        ssh_run_on_node(server_node, f"kill {srv_pid} 2>/dev/null; wait {srv_pid} 2>/dev/null", timeout=5, quiet=True)

    return _parse_bw_output(out_c)


def run_bw_test(server_node, client_node, server_ip, test_type, msg_size, duration, port):
    """Run a single ib_write_bw or ib_read_bw test between two nodes."""
    logger.debug("    %s: %s(server) <-> %s(client) port=%d", test_type, server_node, client_node, port)

    if HAS_CLUSTERSHELL:
        try:
            return _run_bw_test_clustershell(
                server_node, client_node, server_ip, test_type, msg_size, duration, port)
        except Exception as e:
            logger.warning("    [ClusterShell] test failed: %s, falling back to ssh_utils", e)

    return _run_bw_test_ssh_utils(
        server_node, client_node, server_ip, test_type, msg_size, duration, port)


def run_pair_tests(server_node, client_node, server_ip, msg_size, duration):
    """Run write and read bandwidth tests between a server-client pair."""
    logger.info("  Pair: %s <-> %s (server_ip=%s)", server_node, client_node, server_ip)

    write_result = run_bw_test(
        server_node, client_node, server_ip,
        "write", msg_size, duration, DEFAULT_PORT,
    )
    time.sleep(1)
    read_result = run_bw_test(
        server_node, client_node, server_ip,
        "read", msg_size, duration, DEFAULT_PORT + 1,
    )

    w_bw = write_result.get("bandwidth_gbps", "N/A")
    r_bw = read_result.get("bandwidth_gbps", "N/A")
    logger.info("    Result: write=%s Gb/s, read=%s Gb/s", w_bw, r_bw)

    return {
        "server": server_node,
        "client": client_node,
        "server_ib_ip": server_ip,
        "ib_write_bw": write_result,
        "ib_read_bw": read_result,
    }


# =========================================
# OUTPUT PARSING
# =========================================

def _parse_bw_output(text):
    """Parse ib_write_bw / ib_read_bw output to extract bandwidth and latency."""
    result = {"raw": text, "bandwidth_gbps": None, "msg_rate_mpps": None,
              "avg_latency_us": None, "status": "ok"}

    if "FAILED" in text or not text.strip():
        result["status"] = "failed"
        return result

    lines = text.strip().splitlines()
    for line in reversed(lines):
        parts = line.strip().split()
        if len(parts) >= 5:
            try:
                msg_size = int(parts[0])
                bw_avg = float(parts[-2])
                msg_rate = float(parts[-1])
                result["bandwidth_gbps"] = bw_avg
                result["msg_rate_mpps"] = msg_rate
                result["msg_size"] = msg_size
                break
            except (ValueError, IndexError):
                continue

    for line in lines:
        if "t_avg" in line.lower() or "avg" in line.lower():
            parts = line.strip().split()
            for i, p in enumerate(parts):
                if "avg" in p.lower() and i + 1 < len(parts):
                    try:
                        result["avg_latency_us"] = float(parts[i + 1])
                    except ValueError:
                        pass

    return result


# =========================================
# NODE IP LOOKUP
# =========================================

def get_node_ips(nodes):
    """Get IP addresses for a list of nodes."""
    if HAS_CLUSTERSHELL:
        try:
            ips = {}
            lock = threading.Lock()

            class IPHandler(EventHandler):
                def ev_read(self, worker, node, sname, msg):
                    decoded = msg.decode("utf-8", errors="replace").strip()
                    if re.match(r"^\d+\.\d+\.\d+\.\d+", decoded):
                        with lock:
                            ips[node] = decoded

            task = task_self()
            handler = IPHandler()
            worker = WorkerSsh(
                nodes=",".join(nodes), handler=handler,
                command="hostname -I | awk '{print $1}'", timeout=10,
            )
            task.schedule(worker)
            task.resume()
            if ips:
                return ips
            logger.info("  [get_node_ips] ClusterShell returned no IPs, falling back to ssh_utils")
        except Exception as e:
            logger.warning("  [get_node_ips] ClusterShell failed: %s, falling back to ssh_utils", e)

    cmd = "hostname -I | awk '{print $1}'"
    results = ssh_run_parallel([(n, cmd) for n in nodes], max_workers=8, timeout=10)
    ips = {}
    for node, (rc, out, _err) in results.items():
        out = out.strip()
        if rc == 0 and re.match(r"^\d+\.\d+\.\d+\.\d+", out):
            ips[node] = out
    return ips


# =========================================
# MAIN ENTRY POINT
# =========================================

def submit_perftest(partition=None, nodes=None, duration=DEFAULT_DURATION, msg_size=DEFAULT_MSG_SIZE):
    """Run IB perftest across cluster nodes. Returns results dict."""
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    logger.info("[PERFTEST] ClusterShell mode — Duration=%ds, MsgSize=%d", duration, msg_size)
    logger.info("[PERFTEST] Discovering IB-active nodes...")

    node_list = None
    if nodes and isinstance(nodes, str):
        node_list = [n.strip() for n in nodes.split(",") if n.strip()]
    elif nodes and isinstance(nodes, list):
        node_list = nodes

    active_nodes, node_info = discover_ib_nodes(node_list)
    discovery_lines = [f"node_discovery: {n['node']} IB={n['ib_state']} rate={n['ib_rate']}" for n in node_info]

    if len(active_nodes) < 2:
        logger.warning("[PERFTEST] Only %d IB-active node(s) found, need at least 2.", len(active_nodes))
        results = {
            "timestamp": timestamp,
            "duration": str(duration),
            "msg_size": str(msg_size),
            "ib_dev": IB_DEV,
            "active_ib_nodes": len(active_nodes),
            "active_list": active_nodes,
            "pairs": [],
            "node_discovery": discovery_lines,
            "job_id": f"cs_{run_id}",
            "method": "clustershell+ssh_utils",
            "elapsed_seconds": 0,
            "status": "no_active_ib",
            "error": (
                f"Found {len(active_nodes)} IB-active node(s), need at least 2. "
                f"All {len(node_info)} node(s) checked — IB ports are down."
            ),
            "node_details": [
                {"node": n["node"], "ib_state": n["ib_state"], "ip": n.get("ip", "")}
                for n in node_info
            ],
        }
        json_path = LOCAL_OUT_DIR / f"perftest_cs_{run_id}.json"
        with open(json_path, "w") as f:
            json.dump(results, f, indent=2)
        latest_path = LOCAL_OUT_DIR / "latest_perftest.json"
        with open(latest_path, "w") as f:
            json.dump(results, f, indent=2)
        logger.info("[PERFTEST] Diagnostic results saved to %s", json_path)
        return results

    logger.info("[PERFTEST] Active IB nodes: %s (%d nodes)", active_nodes, len(active_nodes))

    node_ips = get_node_ips(active_nodes)
    for n in active_nodes:
        if n not in node_ips:
            logger.warning("  Could not get IP for %s, skipping", n)
    active_nodes = [n for n in active_nodes if n in node_ips]

    if len(active_nodes) < 2:
        logger.warning("[PERFTEST] Not enough nodes with valid IPs after lookup.")
        results = {
            "timestamp": timestamp,
            "duration": str(duration),
            "msg_size": str(msg_size),
            "ib_dev": IB_DEV,
            "active_ib_nodes": len(active_nodes),
            "active_list": active_nodes,
            "pairs": [],
            "node_discovery": discovery_lines,
            "job_id": f"cs_{run_id}",
            "method": "clustershell+ssh_utils",
            "elapsed_seconds": 0,
            "status": "no_valid_ips",
            "error": "IB-active nodes found but could not resolve their IPs.",
        }
        json_path = LOCAL_OUT_DIR / f"perftest_cs_{run_id}.json"
        with open(json_path, "w") as f:
            json.dump(results, f, indent=2)
        latest_path = LOCAL_OUT_DIR / "latest_perftest.json"
        with open(latest_path, "w") as f:
            json.dump(results, f, indent=2)
        return results

    # Run tests between all pairs
    pairs = []
    total_pairs = len(active_nodes) * (len(active_nodes) - 1) // 2
    pair_num = 0

    start_time = time.time()
    for i in range(len(active_nodes)):
        for j in range(i + 1, len(active_nodes)):
            server = active_nodes[i]
            client = active_nodes[j]
            server_ip = node_ips[server]
            pair_num += 1
            logger.info("\n[PERFTEST] Pair %d/%d", pair_num, total_pairs)

            try:
                pair_result = run_pair_tests(server, client, server_ip, msg_size, duration)
                pairs.append(pair_result)
            except Exception as e:
                logger.error("  ERROR testing %s<->%s: %s", server, client, e)
                pairs.append({
                    "server": server, "client": client,
                    "server_ib_ip": server_ip,
                    "ib_write_bw": {"status": "failed", "raw": str(e), "bandwidth_gbps": None},
                    "ib_read_bw": {"status": "failed", "raw": str(e), "bandwidth_gbps": None},
                })

            time.sleep(1)

    elapsed = time.time() - start_time
    logger.info("[PERFTEST] All %d pairs tested in %.1fs", len(pairs), elapsed)

    results = {
        "timestamp": timestamp,
        "duration": str(duration),
        "msg_size": str(msg_size),
        "ib_dev": IB_DEV,
        "active_ib_nodes": len(active_nodes),
        "active_list": active_nodes,
        "pairs": pairs,
        "node_discovery": discovery_lines,
        "job_id": f"cs_{run_id}",
        "method": "clustershell",
        "elapsed_seconds": round(elapsed, 1),
    }

    json_path = LOCAL_OUT_DIR / f"perftest_cs_{run_id}.json"
    with open(json_path, "w") as f:
        json.dump(results, f, indent=2)
    logger.info("[PERFTEST] Results saved to %s", json_path)

    latest_path = LOCAL_OUT_DIR / "latest_perftest.json"
    with open(latest_path, "w") as f:
        json.dump(results, f, indent=2)

    return results


# Backward-compat alias
run_perftest = submit_perftest

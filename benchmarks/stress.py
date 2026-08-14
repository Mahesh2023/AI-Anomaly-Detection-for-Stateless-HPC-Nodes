"""
SLURM Stress Test Launcher.

Submits stress_test.sh to the cluster, polls for completion,
fetches raw logs, and parses results into outputs/stress_<jobid>.json.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_batch_host,
    get_default_partition,
    get_idle_node_count,
    parse_job_id,
    run_ssh,
    scp_from_node,
    upload_script,
    wait_for_completion,
)

# Note: parse_interleaved_log() in benchmarks._parsers provides a shared
# implementation. This module's parser is kept for backward compatibility
# but may be migrated in a future release.

LOCAL_OUT_DIR = OUTPUTS_DIR
STRESS_SCRIPT = Path(__file__).resolve().parent.parent / "stress_test.sh"


# ── Log parser ────────────────────────────────────────────────────────────

def parse_stress_raw_log(raw_text: str) -> dict[str, Any]:
    """Parse stress test raw log into structured JSON.

    Handles heavily interleaved output from concurrent srun by using a
    line-by-line state machine. Each data line is assigned to the most
    recently opened (not yet closed) node.
    """
    re_begin = re.compile(r'^<<<BEGIN_NODE\s+(.+?)>>>$')
    re_end = re.compile(r'^<<<END_NODE\s+(.+?)>>>$')
    re_section = re.compile(r'^SECTION=(.+)$')

    node_sections = {}
    active = {}   # node_name -> current_section_name

    for line in raw_text.splitlines():
        stripped = line.strip()

        m_b = re_begin.match(stripped)
        if m_b:
            node = m_b.group(1).strip()
            active[node] = None
            if node not in node_sections:
                node_sections[node] = {}
            continue

        m_e = re_end.match(stripped)
        if m_e:
            node = m_e.group(1).strip()
            active.pop(node, None)
            continue

        m_s = re_section.match(stripped)
        if m_s:
            sec = m_s.group(1).strip()
            assigned = False
            for node in reversed(list(active.keys())):
                if active[node] is None:
                    active[node] = sec
                    if sec not in node_sections.get(node, {}):
                        node_sections.setdefault(node, {})[sec] = []
                    assigned = True
                    break
            if not assigned and active:
                node = list(active.keys())[-1]
                active[node] = sec
                node_sections.setdefault(node, {})[sec] = []
            continue

        if stripped and active:
            target_node = None
            if stripped.startswith("node="):
                candidate = stripped.split("=", 1)[1].strip()
                if candidate in active:
                    target_node = candidate

            if target_node and active.get(target_node):
                sec = active[target_node]
                node_sections[target_node].setdefault(sec, []).append(stripped)
            else:
                for node in reversed(list(active.keys())):
                    if active[node] is not None:
                        sec = active[node]
                        node_sections[node].setdefault(sec, []).append(stripped)
                        break

    # Build result with parsed key=value
    result_nodes = {}
    for node_name, sections in node_sections.items():
        parsed_sections = {}
        for sec_name, lines in sections.items():
            raw = "\n".join(lines).strip()
            kv = {}
            for ln in lines:
                ln = ln.strip()
                if "=" in ln and not ln.startswith("["):
                    key, _, val = ln.partition("=")
                    key = key.strip()
                    val = val.strip()
                    if key and not key.startswith("#") and not key.startswith("<<<"):
                        kv[key] = val
            parsed_sections[sec_name] = {"raw": raw, "parsed": kv}
        result_nodes[node_name] = parsed_sections

    return result_nodes


# ── Main runner ───────────────────────────────────────────────────────────

def run_stress_test() -> str:
    """Submit and collect stress test results. Returns job_id."""
    ensure_remote_dir()
    remote_script = upload_script(STRESS_SCRIPT)

    partition = get_default_partition()
    if not partition:
        raise RuntimeError("No partition detected")
    node_count = get_idle_node_count(partition)
    if node_count < 1:
        raise RuntimeError(f"No idle nodes in partition '{partition}'")
    logger.info("[stress] Partition=%s, idle nodes=%d", partition, node_count)

    submit_cmd = (
        f"sbatch -p {partition} -N {node_count} --ntasks-per-node=1 --exclusive "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR} --chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/slurm-%j.out --error={REMOTE_DIR}/slurm-%j.err "
        f"{remote_script}"
    )
    rc, out, err = run_ssh(submit_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed:\n{err}\n{out}")

    job_id = parse_job_id(out)
    logger.info("[STRESS %s] Submitted", job_id)
    wait_for_completion(job_id, label="STRESS")

    node = get_batch_host(job_id)
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Fetch raw log
    raw_remote = f"{REMOTE_DIR}/stress_raw_{job_id}.log"
    raw_local = str(LOCAL_OUT_DIR / f"stress_raw_{job_id}.log")
    scp_from_node(node, raw_remote, raw_local)
    logger.info("Fetched raw log -> %s", raw_local)

    # Fetch stdout/stderr
    for suffix in [f"slurm-{job_id}.out", f"slurm-{job_id}.err", f"stress_{job_id}.txt"]:
        try:
            scp_from_node(node, f"{REMOTE_DIR}/{suffix}", str(LOCAL_OUT_DIR / suffix))
        except Exception:
            pass

    # Parse raw log into JSON
    raw_text = Path(raw_local).read_text(errors="replace")
    parsed_nodes = parse_stress_raw_log(raw_text)

    stress_json = {
        "type": "stress_test",
        "job_id": job_id,
        "batch_host": node,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "nodes": parsed_nodes,
        "node_count": len(parsed_nodes),
    }

    json_path = LOCAL_OUT_DIR / f"stress_{job_id}.json"
    json_path.write_text(json.dumps(stress_json, indent=2))
    logger.info("Wrote stress JSON -> %s", json_path)

    latest = LOCAL_OUT_DIR / "latest_stress.json"
    shutil.copy2(str(json_path), str(latest))
    logger.info("Updated latest_stress.json -> job %s", job_id)

    return job_id


# Keep backward-compat alias
run_stress_benchmark = run_stress_test

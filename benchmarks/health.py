"""
Slurm Cluster Health Check Launcher.

Submits a SLURM job that probes every IDLE node, then fetches and parses
all results into outputs/ as JSON for the dashboard to consume.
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

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_batch_host,
    get_default_partition,
    get_idle_nodes,
    parse_job_id,
    run_ssh,
    scp_from_node,
    upload_script,
    wait_for_completion,
)

# Note: parse_interleaved_log() in benchmarks._parsers provides a shared
# implementation. This module's parser is kept for backward compatibility
# but may be migrated in a future release.

LOCAL_OUT_DIR: Path = Path(__file__).resolve().parent.parent / "outputs"
JOB_SCRIPT_LOCAL: Path = Path(__file__).resolve().parent.parent / "job.sh"
MAX_NODES: int | None = None
PRINT_HEAD_LINES: int = 120


# ── Log parser ────────────────────────────────────────────────────────────

def parse_health_raw_log(raw_text: str) -> dict[str, Any]:
    """
    Parse the health raw log with either marker style:
      - [[[BEGIN_NODE <node>]]] ... [[[END_NODE <node>]]]
      - <<<BEGIN_NODE <node>>> ... <<<END_NODE <node>>>
    Returns dict with nodes and sections.
    """
    re_begin: re.Pattern[str] = re.compile(r'^(?:\[\[\[|<<<)BEGIN_NODE\s+(.+?)(?:\]\]\]|>>>)\s*$', re.M)
    re_end: re.Pattern[str]   = re.compile(r'^(?:\[\[\[|<<<)END_NODE\s+(.+?)(?:\]\]\]|>>>)\s*$', re.M)
    re_section: re.Pattern[str] = re.compile(r'^SECTION=(.+)$', re.M)

    job_id: int | None = None
    batch_host: str | None = None
    m_job = re.search(r'\bJob:\s+(\d+)\b', raw_text)
    if m_job:
        job_id = int(m_job.group(1))
    m_bh = re.search(r'\bBatchHost:\s+([^\s]+)', raw_text)
    if m_bh:
        batch_host = m_bh.group(1)

    nodes: list[dict[str, Any]] = []
    pos: int = 0
    while True:
        m_b = re_begin.search(raw_text, pos)
        if not m_b:
            break
        node_name: str = m_b.group(1).strip()
        start: int = m_b.end()
        m_e = re_end.search(raw_text, start)
        if not m_e:
            break
        block: str = raw_text[start:m_e.start()]
        pos = m_e.end()

        # Split sections
        sections: dict[str, str] = {}
        sec_name: str | None = None
        sec_buf: list[str] = []
        for line in block.splitlines():
            ms = re_section.match(line)
            if ms:
                if sec_name is not None:
                    sections[sec_name] = "\n".join(sec_buf).strip()
                sec_name = ms.group(1).strip()
                sec_buf = []
            else:
                sec_buf.append(line)
        if sec_name is not None:
            sections[sec_name] = "\n".join(sec_buf).strip()

        # Parse BASIC k=v
        basic_kv: dict[str, str] = {}
        if "BASIC" in sections:
            for ln in sections["BASIC"].splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    basic_kv[k.strip()] = v.strip()

        # Flags
        flags: list[str] = []
        if basic_kv.get("slurmd_active", "").lower() != "active":
            flags.append("slurmd!=active")
            flags.append("scheduler!=active")
        text_all: str = "\n".join(sections.get(sec, "") for sec in sections)
        if re.search(r'\blink down\b', text_all, re.IGNORECASE):
            flags.append("net_link_down")
        if re.search(r'(Xid|GPU has fallen off the bus|GPU Error)', text_all, re.IGNORECASE):
            flags.append("gpu_error")
        if re.search(r'SMART.*(FAILED|BAD)', text_all, re.IGNORECASE):
            flags.append("disk_smart")
        if re.search(r'offset[^0-9]*([1-9][0-9]\.)', text_all, re.IGNORECASE):
            flags.append("ntp_offset_high")

        node_entry: dict[str, Any] = {
            "node": node_name,
            "sections": {},
            "flags": flags
        }
        if "BASIC" in sections:
            node_entry["sections"]["BASIC"] = {"parsed": basic_kv, "raw": sections["BASIC"]}
        for sec in sections:
            if sec == "BASIC":
                continue
            node_entry["sections"][sec] = {"raw": sections[sec]}
        nodes.append(node_entry)

    totals: dict[str, int] = {
        "total_nodes": len(nodes),
        "ok": sum(1 for n in nodes if not n["flags"]),
        "warn_unknown": sum(1 for n in nodes if n["flags"])
    }

    return {
        "job_id": job_id,
        "batch_host": batch_host,
        "nodes": nodes,
        "totals": totals
    }


# ── Helpers ───────────────────────────────────────────────────────────────

def print_head(local_path: str | Path, n: int = PRINT_HEAD_LINES, label: str | None = None) -> None:
    p: Path = Path(local_path)
    if not p.exists():
        logger.warning("[head] %s not found", local_path)
        return
    label = label or p.name
    logger.debug("HEAD of %s (first %d lines)", label, n)
    try:
        with p.open("r", errors="replace") as f:
            for i, line in enumerate(f, 1):
                logger.debug("%s", line.rstrip())
                if i >= n:
                    break
    except Exception as e:
        logger.error("[head] error reading %s: %s", local_path, e)


# ── Main runner ───────────────────────────────────────────────────────────

def run_healthcheck() -> str:
    """Run a single health check cycle. Returns the job_id on success."""
    ensure_remote_dir()
    remote_job: str = upload_script(JOB_SCRIPT_LOCAL)

    partition: str | None = get_default_partition()
    if not partition:
        raise RuntimeError("No partition detected")
    logger.info("Using partition: %s", partition)

    idle: list[str] = get_idle_nodes(partition)
    node_count: int = min(len(idle), MAX_NODES) if MAX_NODES else len(idle)
    if node_count < 1:
        raise RuntimeError(
            f"No IDLE nodes found in partition '{partition}'. "
            f"Try reducing N or waiting for resources."
        )
    logger.info("Node count requested (idle): %d", node_count)

    submit_cmd: str = (
        f"sbatch "
        f"-p {partition} "
        f"-N {node_count} "
        f"--ntasks-per-node=1 "
        f"--exclusive "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR} "
        f"--chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/slurm-%j.out "
        f"--error={REMOTE_DIR}/slurm-%j.err "
        f"{remote_job}"
    )
    rc, out, err = run_ssh(submit_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed:\n{err}\n{out}")

    job_id: str = parse_job_id(out)
    logger.info("[JOB %s] Submitted", job_id)

    wait_for_completion(job_id, label="JOB", poll_sec=3)

    node: str = get_batch_host(job_id)
    logger.info("[JOB %s] BatchHost: %s", job_id, node)

    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Fetch logs
    log_remote: str = f"{REMOTE_DIR}/slurm-{job_id}.out"
    log_local: str = str(LOCAL_OUT_DIR / f"slurm-{job_id}.out")
    scp_from_node(node, log_remote, log_local)
    logger.info("Fetched stdout -> %s", log_local)

    err_remote: str = f"{REMOTE_DIR}/slurm-{job_id}.err"
    err_local: str = str(LOCAL_OUT_DIR / f"slurm-{job_id}.err")
    try:
        scp_from_node(node, err_remote, err_local)
        logger.info("Fetched stderr -> %s", err_local)
    except Exception as e:
        logger.warning("stderr not found or fetch failed: %s", e)

    # Fetch raw health log for local parsing
    raw_remote: str = f"{REMOTE_DIR}/health_raw_{job_id}.log"
    raw_local: str = str(LOCAL_OUT_DIR / f"health_raw_{job_id}.log")
    try:
        scp_from_node(node, raw_remote, raw_local)
        logger.info("Fetched raw log -> %s", raw_local)
    except Exception as e:
        logger.warning("No raw log or fetch failed: %s", e)

    # Fetch compact JSON produced on cluster
    cluster_json_remote: str = f"{REMOTE_DIR}/result_{job_id}.json"
    cluster_json_local: str = str(LOCAL_OUT_DIR / f"result_{job_id}.json")
    try:
        scp_from_node(node, cluster_json_remote, cluster_json_local)
        logger.info("Fetched cluster JSON -> %s", cluster_json_local)
    except Exception as e:
        logger.warning("No cluster JSON or fetch failed: %s", e)

    # Fetch text summary
    artifact_remote: str = f"{REMOTE_DIR}/result_{job_id}.txt"
    artifact_local: str = str(LOCAL_OUT_DIR / f"result_{job_id}.txt")
    try:
        scp_from_node(node, artifact_remote, artifact_local)
        logger.info("Fetched summary -> %s", artifact_local)
    except Exception as e:
        logger.warning("No summary or fetch failed: %s", e)

    # Fetch tarball
    tar_remote: str = f"{REMOTE_DIR}/health_{job_id}.tar.gz"
    tar_local: str = str(LOCAL_OUT_DIR / f"health_{job_id}.tar.gz")
    try:
        scp_from_node(node, tar_remote, tar_local)
        logger.info("Fetched archive -> %s", tar_local)
    except Exception as e:
        logger.warning("No tarball or fetch failed: %s", e)

    # Produce full JSON locally from raw log
    try:
        raw_path: Path = Path(raw_local)
        if raw_path.exists():
            raw_text: str = raw_path.read_text(errors="replace")
            health_obj: dict[str, Any] = parse_health_raw_log(raw_text)
            health_obj["raw_log_local"] = str(raw_local)
            health_obj["summary_local"] = str(LOCAL_OUT_DIR / f"result_{job_id}.txt")
            health_obj["timestamp"] = datetime.now(timezone.utc).isoformat()
            health_json_local: Path = LOCAL_OUT_DIR / f"health_{job_id}.json"
            health_json_local.write_text(json.dumps(health_obj, indent=2))
            logger.info("Wrote full JSON -> %s", health_json_local)
        else:
            logger.warning("Raw log missing; skipping local JSON parse.")
    except Exception as e:
        logger.error("Failed to parse/write JSON: %s", e)

    # Write a latest.json symlink/copy for dashboard to find easily
    try:
        latest: Path = LOCAL_OUT_DIR / "latest.json"
        health_json_path: Path = LOCAL_OUT_DIR / f"health_{job_id}.json"
        if health_json_path.exists():
            shutil.copy2(str(health_json_path), str(latest))
            logger.info("Updated latest.json -> job %s", job_id)
    except Exception as e:
        logger.error("Failed to update latest.json: %s", e)

    logger.info("Health check job %s complete.", job_id)
    return job_id

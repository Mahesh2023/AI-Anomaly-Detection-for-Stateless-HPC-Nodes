"""
benchmarks/fio.py — FIO Storage I/O Benchmark orchestrator.

Submits fio_benchmark.sh to SLURM, collects results, parses output.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from benchmarks._slurm import (
    REMOTE_DIR,
    dos2unix,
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
from settings import OUTPUTS_DIR

logger = logging.getLogger(__name__)

LOCAL_OUT_DIR = OUTPUTS_DIR
SCRIPT = Path(__file__).resolve().parent.parent / "fio_benchmark.sh"


def run_fio_benchmark() -> str:
    """Submit FIO benchmark to SLURM and return job ID."""
    ensure_remote_dir()
    remote_script = upload_script(SCRIPT)

    partition = get_default_partition()
    if not partition:
        raise RuntimeError("No partition detected")
    node_count = get_idle_node_count(partition)
    if node_count < 1:
        raise RuntimeError(f"No idle nodes in partition '{partition}'")
    logger.info("[FIO] Partition=%s, idle nodes=%d", partition, node_count)

    submit_cmd = (
        f"sbatch -p {partition} -N {node_count} --ntasks-per-node=1 --exclusive "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR} --chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/fio_%j.out --error={REMOTE_DIR}/fio_%j.err "
        f"--time=00:20:00 --job-name=fio_bench "
        f"--wrap='srun {remote_script}'"
    )
    rc, out, err = run_ssh(submit_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed:\n{err}\n{out}")

    job_id = parse_job_id(out)
    logger.info("[FIO %s] Submitted", job_id)
    wait_for_completion(job_id, label="FIO")

    node = get_batch_host(job_id)
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Fetch raw log
    raw_remote = f"{REMOTE_DIR}/fio_{job_id}.out"
    raw_local = str(LOCAL_OUT_DIR / f"fio_raw_{job_id}.log")
    scp_from_node(node, raw_remote, raw_local)
    logger.info("Fetched FIO raw log -> %s", raw_local)

    # Fetch stderr
    for suffix in [f"fio_{job_id}.err"]:
        try:
            scp_from_node(node, f"{REMOTE_DIR}/{suffix}", str(LOCAL_OUT_DIR / suffix))
        except (OSError, RuntimeError):
            logger.debug("Could not fetch FIO stderr log %s", suffix, exc_info=True)

    raw_text = Path(raw_local).read_text(errors="replace")
    dos2unix(raw_local)

    result = parse_fio_log(raw_text)
    result["job_id"] = job_id
    result["batch_host"] = node
    result["timestamp"] = datetime.now(timezone.utc).isoformat()
    result["node_count"] = len(result.get("nodes", {}))
    result["type"] = "fio_benchmark"

    out_file = LOCAL_OUT_DIR / f"fio_{job_id}.json"
    out_file.write_text(json.dumps(result, indent=2))

    latest = LOCAL_OUT_DIR / "latest_fio.json"
    shutil.copy2(str(out_file), str(latest))

    logger.info("FIO results saved: %s (%d nodes)", out_file, result["node_count"])
    return job_id


def parse_fio_log(raw_text: str) -> dict[str, Any]:
    """Parse FIO benchmark output into structured data."""
    nodes = {}
    blocks = re.split(r'<<<BEGIN_NODE>>>', raw_text)

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        node_match = re.search(r'^NODE=(\S+)', block, re.M)
        if not node_match:
            continue
        node_name = node_match.group(1)

        sections = {}
        for sec_name in ["SEQ_WRITE", "SEQ_READ", "RAND_WRITE", "RAND_READ"]:
            pattern = rf'<<<SECTION_{sec_name}>>>(.*?)(?=<<<|$)'
            sec_match = re.search(pattern, block, re.DOTALL)
            if not sec_match:
                continue

            raw = sec_match.group(1).strip()
            parsed = {}
            for line in raw.splitlines():
                if '=' in line:
                    key, _, val = line.partition('=')
                    parsed[key.strip()] = val.strip()

            # Convert bandwidth from KB/s to MB/s
            bw_kbs = parsed.get("bw_kbs", "0")
            try:
                parsed["bw_mbs"] = str(round(float(bw_kbs) / 1024, 2))
            except (ValueError, TypeError):
                parsed["bw_mbs"] = "0"

            sections[sec_name] = {"raw": raw, "parsed": parsed}

        nodes[node_name] = sections

    return {"nodes": nodes}


def load_latest_fio() -> dict[str, Any] | None:
    """Load the latest FIO benchmark result."""
    latest = LOCAL_OUT_DIR / "latest_fio.json"
    if latest.exists():
        try:
            return json.loads(latest.read_text(errors="replace"))
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to read latest FIO result", exc_info=True)
    return None


# Keep backward-compat alias
run_fio = run_fio_benchmark

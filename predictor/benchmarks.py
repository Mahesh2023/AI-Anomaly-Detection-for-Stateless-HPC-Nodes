"""
predictor/benchmarks.py — AI analysis for all HPC benchmark results.

Covers: NVIDIA HPL, STREAM, HPCG, HPL-MxP, OSU, NCCL,
        native STREAM, native HPL, and IB perftest.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from settings import OUTPUTS_DIR

from .llm import query as _query_llm

# ── Summary builders ─────────────────────────────────────────────────────

def _build_nvidia_hpl_summary(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    return (
        f"NVIDIA HPL (Linpack): {data.get('gflops', 'N/A')} GFLOPS, "
        f"N={data.get('n', '?')}, Time={data.get('time_s', '?')}s, "
        f"Residual={data.get('residual_check', '?')}, "
        f"Job={data.get('job_id', '?')}"
    )


def _build_nvidia_stream_summary(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    lines = [f"NVIDIA STREAM (Job={data.get('job_id', '?')}):"]
    for kernel in ("copy", "scale", "add", "triad"):
        val = data.get(f"{kernel}_mbps")
        if val is not None:
            lines.append(f"  {kernel.title()}: {val} MB/s")
    return "\n".join(lines)


def _build_nvidia_hpcg_summary(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    return (
        f"NVIDIA HPCG: {data.get('gflops', 'N/A')} GFLOPS, "
        f"Valid={data.get('valid', '?')}, Job={data.get('job_id', '?')}"
    )


def _build_nvidia_hplmxp_summary(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    return (
        f"NVIDIA HPL-MxP (Mixed Precision): {data.get('gflops', 'N/A')} GFLOPS, "
        f"N={data.get('n', '?')}, Residual={data.get('residual_check', '?')}"
    )


def _build_osu_summary(results: list[dict[str, Any]]) -> str:
    """Summarize all OSU test results."""
    if not results:
        return ""
    lines = ["OSU MPI Benchmarks:"]
    for data in results:
        op = data.get("operation", "?")
        dp = data.get("data_points", [])
        if dp:
            last = dp[-1]
            lat = last.get("latency_us")
            bw = last.get("bandwidth_mbps")
            if lat is not None:
                lines.append(f"  {op}: latency={lat} us (msg_size={last.get('size', '?')})")
            if bw is not None:
                lines.append(f"  {op}: bandwidth={bw} MB/s (msg_size={last.get('size', '?')})")
    return "\n".join(lines)


def _build_nccl_summary(results: list[dict[str, Any]]) -> str:
    """Summarize all NCCL test results."""
    if not results:
        return ""
    lines = ["NCCL Collective Benchmarks:"]
    for data in results:
        op = data.get("operation", "?")
        dp = data.get("data_points", [])
        if dp:
            last = dp[-1]
            busbw = last.get("busbw_gbps")
            if busbw is not None:
                lines.append(f"  {op}: bus_bw={busbw} GB/s (msg_size={last.get('size', '?')})")
    return "\n".join(lines)


def _build_native_stream_summary(data: dict[str, Any] | None) -> str:
    """Summarize native STREAM benchmark results."""
    if not data:
        return ""
    nodes_data = data.get("nodes", data)
    if not isinstance(nodes_data, dict):
        return ""
    lines = [f"Native STREAM Benchmark (Job={data.get('job_id', '?')}):"]
    for node in sorted(nodes_data.keys()):
        cpu = nodes_data[node].get("cpu", {})
        triad = cpu.get("triad_mbs", 0)
        copy = cpu.get("copy_mbs", 0)
        lines.append(f"  {node}: Triad={triad} MB/s, Copy={copy} MB/s")
        gpus = nodes_data[node].get("gpus", [])
        for g in gpus:
            lines.append(f"    GPU {g.get('name', '?')}: Triad={g.get('triad_gbps', 0)} GB/s")
    return "\n".join(lines[:60])


def _build_native_hpl_summary(data: dict[str, Any] | None) -> str:
    """Summarize native HPL benchmark results."""
    if not data:
        return ""
    nodes_data = data.get("nodes", {})
    lines = [f"Native HPL Linpack (Job={data.get('job_id', '?')}):"]
    total_gf = 0
    for node in sorted(nodes_data.keys()):
        gf = nodes_data[node].get("gflops", 0) or 0
        total_gf += gf
        lines.append(f"  {node}: {gf:.2f} GFLOPS (N={nodes_data[node].get('n', '?')})")
    lines.append(f"  Total: {total_gf:.2f} GFLOPS")
    return "\n".join(lines)


def _build_perftest_summary(data: dict[str, Any] | None) -> str:
    """Summarize IB perftest results."""
    if not data or not data.get("pairs"):
        return ""
    pairs = data["pairs"]
    lines = [
        f"IB Network Test ({data.get('active_ib_nodes', '?')} nodes, "
        f"device={data.get('ib_dev', '?')}, msg_size={data.get('msg_size', '?')}B):"
    ]
    for p in pairs:
        wb = p.get("ib_write_bw", {})
        rb = p.get("ib_read_bw", {})
        lines.append(
            f"  {p['server']}<->{p['client']}: "
            f"write={wb.get('bandwidth_gbps', 'N/A')} Gb/s, "
            f"read={rb.get('bandwidth_gbps', 'N/A')} Gb/s"
        )
    return "\n".join(lines)


# ── Data loaders (reads latest JSON files) ───────────────────────────────

def _load_json(path: str | Path) -> dict[str, Any] | None:
    try:
        return json.loads(Path(path).read_text(errors="replace"))
    except Exception:
        return None


def load_all_benchmark_data() -> dict[str, Any]:
    """Gather all available benchmark results from outputs/."""
    results = {}

    # NVIDIA container benchmarks
    for prefix in ("nvidia_hpl", "nvidia_stream_gpu", "nvidia_stream_cpu",
                   "nvidia_hpcg", "nvidia_hplmxp"):
        f = OUTPUTS_DIR / f"latest_{prefix}.json"
        if f.exists():
            results[prefix] = _load_json(f)

    # OSU results (may be multiple operations)
    osu_results = []
    for f in sorted(OUTPUTS_DIR.glob("latest_nvidia_osu_*.json")):
        d = _load_json(f)
        if d:
            osu_results.append(d)
    if osu_results:
        results["osu"] = osu_results

    # NCCL results
    nccl_results = []
    for f in sorted(OUTPUTS_DIR.glob("latest_nvidia_nccl_*.json")):
        d = _load_json(f)
        if d:
            nccl_results.append(d)
    if nccl_results:
        results["nccl"] = nccl_results

    # Native STREAM
    stream_files = sorted(OUTPUTS_DIR.glob("stream_*.json"), reverse=True)
    stream_files = [f for f in stream_files if not f.name.startswith("stream_raw_")]
    if stream_files:
        results["native_stream"] = _load_json(stream_files[0])

    # Native HPL
    hpl_files = sorted(OUTPUTS_DIR.glob("hpl_*.json"), reverse=True)
    if hpl_files:
        results["native_hpl"] = _load_json(hpl_files[0])

    # IB perftest
    perftest_files = sorted(OUTPUTS_DIR.glob("perftest_*.json"), reverse=True)
    perftest_files = [f for f in perftest_files if not f.name.startswith("perftest_raw_")]
    if perftest_files:
        results["perftest"] = _load_json(perftest_files[0])

    return results


# ── Rule-based benchmark analysis ────────────────────────────────────────

def analyze_benchmarks_structured(bench_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Rule-based analysis of all benchmark results.
    Returns dict with findings, scores, and per-benchmark summaries.
    """
    if bench_data is None:
        bench_data = load_all_benchmark_data()

    findings = []
    summaries = {}
    overall_score = 100
    benchmark_count = 0

    # NVIDIA HPL
    hpl = bench_data.get("nvidia_hpl")
    if hpl:
        benchmark_count += 1
        gflops = hpl.get("gflops", 0) or 0
        residual = hpl.get("residual_check", "")
        summaries["nvidia_hpl"] = {
            "gflops": gflops, "residual": residual,
            "status": "pass" if residual == "PASSED" else "fail",
        }
        if residual and residual != "PASSED":
            findings.append({
                "benchmark": "NVIDIA HPL", "severity": "high",
                "msg": "HPL residual check FAILED — numerical instability detected",
            })
            overall_score -= 20

    # NVIDIA STREAM
    for key in ("nvidia_stream_gpu", "nvidia_stream_cpu"):
        stream = bench_data.get(key)
        if stream:
            benchmark_count += 1
            triad = stream.get("triad_mbps", 0) or 0
            tag = "GPU" if "gpu" in key else "CPU"
            summaries[key] = {"triad_mbps": triad, "tag": tag}

    # NVIDIA HPCG
    hpcg = bench_data.get("nvidia_hpcg")
    if hpcg:
        benchmark_count += 1
        gflops = hpcg.get("gflops", 0) or 0
        valid = hpcg.get("valid", False)
        summaries["nvidia_hpcg"] = {"gflops": gflops, "valid": valid}
        if not valid:
            findings.append({
                "benchmark": "NVIDIA HPCG", "severity": "medium",
                "msg": "HPCG result marked as invalid",
            })
            overall_score -= 10

    # NVIDIA HPL-MxP
    hplmxp = bench_data.get("nvidia_hplmxp")
    if hplmxp:
        benchmark_count += 1
        summaries["nvidia_hplmxp"] = {
            "gflops": hplmxp.get("gflops", 0),
            "residual": hplmxp.get("residual_check", ""),
        }

    # OSU MPI
    osu = bench_data.get("osu", [])
    if osu:
        benchmark_count += 1
        for r in osu:
            dp = r.get("data_points", [])
            op = r.get("operation", "?")
            if dp:
                last = dp[-1]
                lat = last.get("latency_us")
                if lat is not None and lat > 100:
                    findings.append({
                        "benchmark": f"OSU {op}", "severity": "medium",
                        "msg": f"MPI {op} latency {lat} us is elevated (>100 us)",
                    })
                    overall_score -= 5

    # NCCL
    nccl = bench_data.get("nccl", [])
    if nccl:
        benchmark_count += 1

    # Native STREAM
    ns = bench_data.get("native_stream")
    if ns:
        benchmark_count += 1
        nodes_data = ns.get("nodes", ns)
        if isinstance(nodes_data, dict) and len(nodes_data) >= 2:
            triads = []
            for n, nd in nodes_data.items():
                t = (nd.get("cpu", {}).get("triad_mbs", 0) or 0)
                if t > 0:
                    triads.append((n, t))
            if triads:
                median_t = sorted([t for _, t in triads])[len(triads) // 2]
                for n, t in triads:
                    if t < median_t * 0.8:
                        findings.append({
                            "benchmark": "STREAM", "severity": "medium",
                            "msg": f"{n} memory bandwidth {t:.0f} MB/s "
                                   f"is {(1 - t/median_t)*100:.0f}% below median",
                        })
                        overall_score -= 5

    # IB perftest
    pt = bench_data.get("perftest")
    if pt and pt.get("pairs"):
        benchmark_count += 1
        for p in pt["pairs"]:
            wb = p.get("ib_write_bw", {})
            if wb.get("status") == "error":
                findings.append({
                    "benchmark": "IB Perftest", "severity": "high",
                    "msg": f"IB write_bw FAILED: {p['server']}<->{p['client']}",
                })
                overall_score -= 10

    overall_score = max(0, min(100, overall_score))
    return {
        "score": overall_score,
        "benchmark_count": benchmark_count,
        "findings": findings,
        "summaries": summaries,
    }


# ── LLM-based benchmark prediction ──────────────────────────────────────

def predict_benchmark_performance(bench_data: dict[str, Any] | None = None) -> str:
    """
    Feed ALL benchmark data to the AI model for comprehensive analysis.
    Returns the LLM response text.
    """
    if bench_data is None:
        bench_data = load_all_benchmark_data()

    if not bench_data:
        return "No benchmark data available for analysis."

    # Build combined summary
    sections = []

    hpl = bench_data.get("nvidia_hpl")
    if hpl:
        sections.append(_build_nvidia_hpl_summary(hpl))

    for key in ("nvidia_stream_gpu", "nvidia_stream_cpu"):
        s = bench_data.get(key)
        if s:
            sections.append(_build_nvidia_stream_summary(s))

    hpcg = bench_data.get("nvidia_hpcg")
    if hpcg:
        sections.append(_build_nvidia_hpcg_summary(hpcg))

    hplmxp = bench_data.get("nvidia_hplmxp")
    if hplmxp:
        sections.append(_build_nvidia_hplmxp_summary(hplmxp))

    osu = bench_data.get("osu", [])
    if osu:
        sections.append(_build_osu_summary(osu))

    nccl = bench_data.get("nccl", [])
    if nccl:
        sections.append(_build_nccl_summary(nccl))

    ns = bench_data.get("native_stream")
    if ns:
        sections.append(_build_native_stream_summary(ns))

    nh = bench_data.get("native_hpl")
    if nh:
        sections.append(_build_native_hpl_summary(nh))

    pt = bench_data.get("perftest")
    if pt:
        sections.append(_build_perftest_summary(pt))

    combined = "\n\n".join(s for s in sections if s)
    if not combined:
        return "No benchmark data available for analysis."

    prompt = (
        f"Analyze these HPC cluster benchmark results comprehensively. "
        f"Write exactly 6 short bullet points:\n\n"
        f"{combined[:2000]}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Overall compute performance rating (excellent/good/fair/poor + justification)\n"
        f"- Memory bandwidth assessment (any bottlenecks?)\n"
        f"- Network/interconnect health (IB, MPI, NCCL — any issues?)\n"
        f"- Node-to-node consistency (are nodes performing uniformly?)\n"
        f"- The single biggest performance bottleneck identified\n"
        f"- Top recommended optimization to improve cluster throughput"
    )
    return _query_llm(prompt, max_tokens=500)


def predict_network_performance(perftest_data: dict[str, Any] | None) -> str:
    """Analyze IB perftest results via LLM."""
    if not perftest_data or not perftest_data.get("pairs"):
        return "No IB perftest data available yet."
    summary = _build_perftest_summary(perftest_data)
    prompt = (
        f"Analyze these InfiniBand network benchmark results. Write exactly 4 short bullet points:\n\n"
        f"{summary}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Overall IB fabric health rating (good/degraded/critical)\n"
        f"- Best and worst performing node pair\n"
        f"- Any bandwidth anomalies or asymmetries\n"
        f"- One network optimization recommendation"
    )
    return _query_llm(prompt, max_tokens=300)

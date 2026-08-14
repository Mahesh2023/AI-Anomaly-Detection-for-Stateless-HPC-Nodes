"""
predictor/runner.py — Orchestrates all prediction types and saves results.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR

from .benchmarks import (
    analyze_benchmarks_structured,
    load_all_benchmark_data,
    predict_benchmark_performance,
    predict_network_performance,
)
from .bmc import analyze_bmc_structured, build_bmc_summary, predict_bmc_health
from .health import analyze_health_structured, build_health_summary, predict_health_issues
from .stress import analyze_stress_structured, build_stress_summary, predict_stress_results

PREDICTIONS_FILE = OUTPUTS_DIR / "predictions.json"


def run_all_predictions(cluster_status, stress_data=None, perftest_data=None, bmc_data=None):
    """Run all prediction types and return combined structured results.

    Now also includes benchmark analysis — all available benchmark data
    from outputs/ is automatically loaded and analyzed.
    """
    timestamp = datetime.now(timezone.utc).isoformat()

    # Rule-based structured analysis
    health_analysis = analyze_health_structured(cluster_status)
    stress_analysis = analyze_stress_structured(stress_data) if stress_data else None
    bmc_analysis = analyze_bmc_structured(bmc_data) if bmc_data else None

    # Benchmark analysis (NEW — loads all available benchmark results)
    bench_data = load_all_benchmark_data()
    benchmark_analysis = analyze_benchmarks_structured(bench_data)

    predictions = {
        "timestamp": timestamp,
        "model": "TinyLlama-1.1B-Chat-v1.0-Q4_K_M",
        "health_prediction": None,
        "stress_prediction": None,
        "combined_prediction": None,
        "network_prediction": None,
        "bmc_prediction": None,
        "benchmark_prediction": None,
        "health_analysis": health_analysis,
        "stress_analysis": stress_analysis,
        "bmc_analysis": bmc_analysis,
        "benchmark_analysis": benchmark_analysis,
    }

    logger.info("Running health prediction...")
    predictions["health_prediction"] = predict_health_issues(cluster_status)

    if stress_data and stress_data.get("nodes"):
        logger.info("Running stress prediction...")
        predictions["stress_prediction"] = predict_stress_results(stress_data)
    else:
        predictions["stress_prediction"] = "No stress test data available yet."

    # Combined analysis with benchmark data
    logger.info("Running combined prediction (health + stress + benchmarks)...")
    health_summary = build_health_summary(cluster_status)[:600]
    stress_summary = build_stress_summary(stress_data)[:600] if stress_data else ""
    bmc_summary = build_bmc_summary(bmc_data)[:600] if bmc_data else ""

    combined = health_summary
    if stress_summary:
        combined += "\n---\n" + stress_summary
    if bmc_summary:
        combined += "\n---\n" + bmc_summary

    from .llm import query as _query_llm
    predictions["combined_prediction"] = _query_llm(
        f"Analyze this HPC cluster data (health + stress + BMC hardware). "
        f"Write exactly 5 short bullet points:\n\n"
        f"{combined}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Reliability rating 1-10 with one-sentence justification\n"
        f"- The single biggest risk right now\n"
        f"- Node most likely to fail and why\n"
        f"- Hardware maintenance action needed soonest\n"
        f"- One optimization that would help the whole cluster",
        max_tokens=400,
    )

    if perftest_data and perftest_data.get("pairs"):
        logger.info("Running network prediction...")
        predictions["network_prediction"] = predict_network_performance(perftest_data)
    else:
        predictions["network_prediction"] = "No IB perftest data available yet."

    if bmc_data and bmc_data.get("nodes"):
        logger.info("Running BMC/iDRAC prediction...")
        predictions["bmc_prediction"] = predict_bmc_health(bmc_data)
    else:
        predictions["bmc_prediction"] = "No BMC/iDRAC inventory data available yet."

    # NEW: Benchmark AI analysis
    if bench_data:
        logger.info("Running benchmark performance prediction...")
        predictions["benchmark_prediction"] = predict_benchmark_performance(bench_data)
    else:
        predictions["benchmark_prediction"] = "No benchmark data available yet."

    # Save to file
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    PREDICTIONS_FILE.write_text(json.dumps(predictions, indent=2))
    logger.info("Predictions saved to %s", PREDICTIONS_FILE)

    return predictions


def load_predictions():
    """Load the latest predictions from file."""
    if PREDICTIONS_FILE.exists():
        try:
            return json.loads(PREDICTIONS_FILE.read_text())
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to load predictions file", exc_info=True)
    return None


def load_latest_stress():
    """Load the latest stress test JSON."""
    latest = OUTPUTS_DIR / "latest_stress.json"
    if latest.exists():
        try:
            return json.loads(latest.read_text())
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to load latest stress file", exc_info=True)
    files = sorted(OUTPUTS_DIR.glob("stress_*.json"), reverse=True)
    for f in files:
        if f.name != "latest_stress.json":
            try:
                return json.loads(f.read_text())
            except (OSError, json.JSONDecodeError, ValueError):
                logger.debug("Failed to load stress file %s", f, exc_info=True)
                continue
    return None

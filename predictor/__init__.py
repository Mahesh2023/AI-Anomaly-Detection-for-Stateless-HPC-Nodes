"""
predictor/ — AI-powered HPC cluster analysis.

Sub-modules:
    llm         — TinyLlama model loading and query interface
    health      — Health-check analysis (rule-based + LLM)
    stress      — Stress-test analysis (rule-based + LLM)
    benchmarks  — Benchmark analysis: HPL, STREAM, HPCG, OSU, NCCL, perftest
    bmc         — BMC/iDRAC hardware analysis (rule-based + LLM)
    anomaly     — Anomaly injection for demo/simulation
    runner      — Orchestrator: run_all_predictions, load/save

All sub-modules are lazy-loaded on first access to avoid importing
heavy dependencies (LLM, parsers) at dashboard startup time.
"""
from __future__ import annotations

__all__ = [
    # anomaly
    "inject_anomalies",
    # benchmarks
    "analyze_benchmarks_structured",
    "load_all_benchmark_data",
    "predict_benchmark_performance",
    "predict_network_performance",
    # bmc
    "analyze_bmc_structured",
    "build_bmc_summary",
    "predict_bmc_health",
    # health
    "analyze_health_structured",
    "build_health_summary",
    "predict_health_issues",
    # runner
    "load_latest_stress",
    "load_predictions",
    "run_all_predictions",
    # stress
    "analyze_stress_structured",
    "build_stress_summary",
    "predict_stress_results",
]

# ── Lazy attribute lookup ─────────────────────────────────────────────

_MODULE_MAP: dict[str, tuple[str, str]] = {
    # attribute_name -> (submodule, real_name)
    "inject_anomalies":              (".anomaly",     "inject_anomalies"),
    "analyze_benchmarks_structured": (".benchmarks",  "analyze_benchmarks_structured"),
    "load_all_benchmark_data":       (".benchmarks",  "load_all_benchmark_data"),
    "predict_benchmark_performance": (".benchmarks",  "predict_benchmark_performance"),
    "predict_network_performance":   (".benchmarks",  "predict_network_performance"),
    "analyze_bmc_structured":        (".bmc",         "analyze_bmc_structured"),
    "build_bmc_summary":             (".bmc",         "build_bmc_summary"),
    "predict_bmc_health":            (".bmc",         "predict_bmc_health"),
    "analyze_health_structured":     (".health",      "analyze_health_structured"),
    "build_health_summary":          (".health",      "build_health_summary"),
    "predict_health_issues":         (".health",      "predict_health_issues"),
    "load_latest_stress":            (".runner",      "load_latest_stress"),
    "load_predictions":              (".runner",      "load_predictions"),
    "run_all_predictions":           (".runner",      "run_all_predictions"),
    "analyze_stress_structured":     (".stress",      "analyze_stress_structured"),
    "build_stress_summary":          (".stress",      "build_stress_summary"),
    "predict_stress_results":        (".stress",      "predict_stress_results"),
}


def __getattr__(name: str):
    if name in _MODULE_MAP:
        submod, attr = _MODULE_MAP[name]
        import importlib
        mod = importlib.import_module(submod, __name__)
        val = getattr(mod, attr)
        # Cache on module so __getattr__ is only called once per name
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Backward compat aliases — resolved lazily via the same mechanism
_MODULE_MAP["_analyze_health_structured"] = (".health", "analyze_health_structured")
_MODULE_MAP["_analyze_stress_structured"] = (".stress", "analyze_stress_structured")

"""
benchmarks/ -- SLURM benchmark launchers.

Each sub-module owns one benchmark type.
Shared SLURM infrastructure lives in _slurm.py.
NVIDIA HPC container benchmarks share nvidia_common.py.
"""
from __future__ import annotations

from .health import parse_health_raw_log, run_healthcheck
from .hpl import parse_hpl_log, run_hpl_benchmark
from .nvidia_hpcg import parse_hpcg_output, run_nvidia_hpcg
from .nvidia_hpl import parse_hpl_output, run_nvidia_hpl, run_nvidia_hpl_cpu
from .nvidia_hpl_mxp import parse_hpl_mxp_output, run_nvidia_hplmxp
from .nvidia_nccl import parse_nccl_output, run_nvidia_nccl
from .nvidia_osu import parse_osu_output, run_nvidia_osu
from .nvidia_sanity import parse_sanity_output, run_nvidia_sanity
from .nvidia_stream import (
    parse_stream_output,
    run_nvidia_stream,
    run_nvidia_stream_cpu,
    run_nvidia_stream_gpu,
)
from .perftest import discover_ib_nodes, run_pair_tests, run_perftest, submit_perftest
from .stream import parse_stream_raw_log, run_stream_benchmark
from .stress import parse_stress_raw_log, run_stress_benchmark, run_stress_test

__all__ = [
    "run_stream_benchmark", "parse_stream_raw_log",
    "run_hpl_benchmark", "parse_hpl_log",
    "run_stress_test", "run_stress_benchmark", "parse_stress_raw_log",
    "run_healthcheck", "parse_health_raw_log",
    "submit_perftest", "run_perftest", "discover_ib_nodes", "run_pair_tests",
    # NVIDIA container benchmarks
    "run_nvidia_hpl", "run_nvidia_hpl_cpu", "parse_hpl_output",
    "run_nvidia_stream", "run_nvidia_stream_gpu", "run_nvidia_stream_cpu", "parse_stream_output",
    "run_nvidia_hpcg", "parse_hpcg_output",
    "run_nvidia_hplmxp", "parse_hpl_mxp_output",
    "run_nvidia_osu", "parse_osu_output",
    "run_nvidia_nccl", "parse_nccl_output",
    "run_nvidia_sanity", "parse_sanity_output",
]

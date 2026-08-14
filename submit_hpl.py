#!/usr/bin/env python3
"""
HPL Benchmark Launcher — backward-compat shim.

All logic now lives in benchmarks/hpl.py.
"""
from __future__ import annotations

from benchmarks._slurm import (  # noqa: F401
    REMOTE_DIR,
    REMOTE_HOST,
)
from benchmarks.hpl import (  # noqa: F401
    HPL_SCRIPT,
    LOCAL_OUT_DIR,
    parse_hpl_log,
    run_hpl_benchmark,
)

POLL_EVERY_SEC = 10
MAX_QUEUE_MIN = 60


if __name__ == "__main__":
    run_hpl_benchmark()

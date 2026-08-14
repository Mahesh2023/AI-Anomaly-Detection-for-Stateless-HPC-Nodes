"""
layouts/ — Tab layout definitions for the HPC Dashboard.

Each module exports a single top-level Div used as the content area
for one dashboard tab.  ``main.tab_layout`` is the root layout shell.

Imports are *not* eagerly performed here to avoid circular-import
issues between ``components`` and ``layouts``.  Import from the
sub-modules directly::

    from layouts.main import tab_layout
    from layouts.overview import tab_overview
"""
from __future__ import annotations

__all__ = [
    "alerts",
    "benchmarking",
    "bmc_config",
    "bmc_firmware",
    "comparison",
    "grafana_dashboard",
    "history",
    "ib_network",
    "main",
    "node_compare",
    "nvidia_benchmarks",
    "overview",
    "pre_install",
    "setup",
    "stress_test",
]

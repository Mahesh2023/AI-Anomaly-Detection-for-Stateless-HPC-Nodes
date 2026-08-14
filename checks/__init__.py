"""
checks/ — Omnia Pre-Installation Checklist modules.

Each sub-module owns one check category.  The master runner lives here.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .config_files import check_config_files
from .credentials import check_credentials
from .csi_telemetry import check_csi_telemetry
from .helpers import FAIL, PASS, SKIP, WARN, _item  # re-export
from .infrastructure import check_infrastructure
from .networking import check_networking
from .os_system import check_os_system
from .ports_hardware import check_ports_hardware
from .pre_provision import check_pre_provision
from .server_bios import check_server_bios
from .software import check_software
from .storage import check_storage

__all__ = [
    "PASS", "FAIL", "WARN", "SKIP", "_item",
    "check_infrastructure", "check_networking", "check_storage",
    "check_software", "check_os_system", "check_credentials",
    "check_config_files", "check_server_bios", "check_csi_telemetry",
    "check_ports_hardware", "check_pre_provision",
    "_CHECK_FUNCTIONS",
    "run_all_checks",
    "PHASE1_LABEL", "PHASE2_LABEL",
    "_PHASE1_CHECKS", "_PHASE2_CHECKS",
    "_run_check_list",
    "run_phase1_checks", "run_phase2_checks", "run_phased_checks",
]

_CHECK_FUNCTIONS = [
    check_infrastructure,
    check_networking,
    check_storage,
    check_software,
    check_os_system,
    check_credentials,
    check_config_files,
    check_server_bios,
    check_csi_telemetry,
    check_ports_hardware,
    check_pre_provision,
]


def run_all_checks():
    """Run every check category and return structured results.

    Returns::

        {
            "timestamp": "...",
            "sections": [
                {"title": "...", "items": [{"name": ..., "status": ..., "detail": ...}, ...]},
            ],
            "summary": {"pass": N, "fail": N, "warn": N, "skip": N, "total": N}
        }
    """
    return _run_check_list(_CHECK_FUNCTIONS)


# ── Phase classification ─────────────────────────────────────────────────

_PHASE1_CHECKS = [
    check_infrastructure,
    check_storage,
    check_os_system,
    check_credentials,
    check_config_files,
    check_server_bios,
    check_csi_telemetry,
]

_PHASE2_CHECKS = [
    check_networking,
    check_software,
    check_ports_hardware,
    check_pre_provision,
]

PHASE1_LABEL = "Phase 1: BMC & Head Node (no OS required on compute nodes)"
PHASE2_LABEL = "Phase 2: Compute Nodes (requires OS + SSH access)"


def _run_check_list(check_fns):
    """Run a list of check functions and return structured results."""
    sections = []
    totals = {PASS: 0, FAIL: 0, WARN: 0, SKIP: 0}

    for fn in check_fns:
        try:
            title, check_items = fn()
        except Exception as e:
            title = fn.__name__.replace("check_", "").replace("_", " ").title()
            check_items = [_item(f"{title} checks", FAIL, f"Exception: {e}")]
        for it in check_items:
            totals[it["status"]] = totals.get(it["status"], 0) + 1
        sections.append({"title": title, "items": check_items})

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "sections": sections,
        "summary": {**totals, "total": sum(totals.values())},
    }


def run_phase1_checks():
    """Run Phase 1 checks only (BMC + head node — no OS needed on compute nodes)."""
    return _run_check_list(_PHASE1_CHECKS)


def run_phase2_checks():
    """Run Phase 2 checks only (requires OS + SSH on compute nodes)."""
    return _run_check_list(_PHASE2_CHECKS)


def run_phased_checks():
    """Run all checks with phase separation in results.

    Returns dict with 'phase1' and 'phase2' keys, each containing
    the standard {timestamp, sections, summary} structure.
    """
    return {
        "phase1": {"label": PHASE1_LABEL, **run_phase1_checks()},
        "phase2": {"label": PHASE2_LABEL, **run_phase2_checks()},
    }

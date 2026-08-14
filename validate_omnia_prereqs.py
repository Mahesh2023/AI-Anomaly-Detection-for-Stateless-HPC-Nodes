#!/usr/bin/env python3
"""
Omnia Pre-Installation Checklist — backward-compat shim.

All logic now lives in the checks/ package.  Import from there directly,
or continue to use this module as before.

Usage:
    from validate_omnia_prereqs import run_all_checks
    results = run_all_checks()
"""
from __future__ import annotations

import json

from checks import (  # noqa: F401  (re-export everything)
    _CHECK_FUNCTIONS,
    FAIL,
    PASS,
    PHASE1_LABEL,
    PHASE2_LABEL,
    SKIP,
    WARN,
    _item,
    run_all_checks,
    run_phase1_checks,
    run_phase2_checks,
    run_phased_checks,
)
from settings import OUTPUTS_DIR

# Legacy alias kept for any code that still references this module directly
CHECK_FUNCTIONS = _CHECK_FUNCTIONS


# -- Standalone CLI entry-point --------------------------------------------
if __name__ == "__main__":
    _results = run_all_checks()

    for _sec in _results["sections"]:
        print(f"\n{'=' * 60}")
        print(f"  {_sec['title']}")
        print(f"{'=' * 60}")
        for _it in _sec["items"]:
            _icon = {"pass": "[PASS]", "fail": "[FAIL]", "warn": "[WARN]", "skip": "[SKIP]"}[_it["status"]]
            print(f"  {_icon} {_it['name']}")
            if _it["detail"]:
                print(f"        {_it['detail']}")

    _s = _results["summary"]
    print(f"\n{'=' * 70}")
    print(f"  Summary: {_s['pass']} pass | {_s['fail']} fail | {_s['warn']} warn | {_s['skip']} skip | {_s['total']} total")
    print(f"{'=' * 70}")

    _out = OUTPUTS_DIR / "preinstall_checklist.json"
    _out.parent.mkdir(exist_ok=True)
    _out.write_text(json.dumps(_results, indent=2))


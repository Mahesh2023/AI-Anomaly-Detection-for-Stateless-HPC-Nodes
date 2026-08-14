"""Tests for the two-phase pre-check system in checks/__init__.py.

Covers:
  - Phase classification: _PHASE1_CHECKS and _PHASE2_CHECKS
  - _run_check_list helper
  - run_phase1_checks, run_phase2_checks, run_phased_checks
  - Phase label constants
  - run_all_checks unchanged behaviour
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from checks import (
    _PHASE1_CHECKS,
    _PHASE2_CHECKS,
    PHASE1_LABEL,
    PHASE2_LABEL,
    _run_check_list,
    run_all_checks,
    run_phase1_checks,
    run_phase2_checks,
    run_phased_checks,
)
from checks.helpers import FAIL, PASS, SKIP, WARN, _item

# =====================================================================
# Fixtures — deterministic mock check functions
# =====================================================================

def _mock_check_pass():
    return "Mock Pass", [_item("test-pass", PASS, "ok")]


def _mock_check_fail():
    return "Mock Fail", [_item("test-fail", FAIL, "broken")]


def _mock_check_warn():
    return "Mock Warn", [_item("test-warn", WARN, "hmm")]


def _mock_check_skip():
    return "Mock Skip", [_item("test-skip", SKIP, "n/a")]


def _mock_check_multi():
    return "Mock Multi", [
        _item("m1", PASS, "ok"),
        _item("m2", FAIL, "bad"),
        _item("m3", WARN, "so-so"),
    ]


def _mock_check_raise():
    raise RuntimeError("kaboom")


# =====================================================================
# Phase classification
# =====================================================================

class TestPhaseClassification:
    """Verify the static phase lists are correctly defined."""

    def test_phase1_has_7_checks(self):
        assert len(_PHASE1_CHECKS) == 7

    def test_phase2_has_4_checks(self):
        assert len(_PHASE2_CHECKS) == 4

    def test_all_phase1_are_callable(self):
        for fn in _PHASE1_CHECKS:
            assert callable(fn), f"{fn} is not callable"

    def test_all_phase2_are_callable(self):
        for fn in _PHASE2_CHECKS:
            assert callable(fn), f"{fn} is not callable"

    def test_phases_cover_all_check_functions(self):
        """Phase 1 + Phase 2 should cover all 11 check modules."""
        combined = set(_PHASE1_CHECKS) | set(_PHASE2_CHECKS)
        assert len(combined) == 11

    def test_no_overlap_between_phases(self):
        overlap = set(_PHASE1_CHECKS) & set(_PHASE2_CHECKS)
        assert len(overlap) == 0, f"Overlapping: {overlap}"

    def test_phase1_contains_infrastructure(self):
        names = {fn.__name__ for fn in _PHASE1_CHECKS}
        assert "check_infrastructure" in names

    def test_phase1_contains_server_bios(self):
        names = {fn.__name__ for fn in _PHASE1_CHECKS}
        assert "check_server_bios" in names

    def test_phase2_contains_networking(self):
        names = {fn.__name__ for fn in _PHASE2_CHECKS}
        assert "check_networking" in names

    def test_phase2_contains_software(self):
        names = {fn.__name__ for fn in _PHASE2_CHECKS}
        assert "check_software" in names


# =====================================================================
# Phase labels
# =====================================================================

class TestPhaseLabels:
    def test_phase1_label_mentions_bmc(self):
        assert "BMC" in PHASE1_LABEL

    def test_phase1_label_mentions_no_os(self):
        assert "no os" in PHASE1_LABEL.lower()

    def test_phase2_label_mentions_compute(self):
        assert "Compute" in PHASE2_LABEL

    def test_phase2_label_mentions_ssh(self):
        assert "SSH" in PHASE2_LABEL


# =====================================================================
# _run_check_list helper
# =====================================================================

class TestRunCheckList:
    def test_returns_dict_with_expected_keys(self):
        result = _run_check_list([_mock_check_pass])
        assert "timestamp" in result
        assert "sections" in result
        assert "summary" in result

    def test_single_pass_check(self):
        result = _run_check_list([_mock_check_pass])
        assert result["summary"]["pass"] == 1
        assert result["summary"]["total"] == 1

    def test_single_fail_check(self):
        result = _run_check_list([_mock_check_fail])
        assert result["summary"]["fail"] == 1

    def test_multiple_checks(self):
        result = _run_check_list([_mock_check_pass, _mock_check_fail, _mock_check_warn])
        assert result["summary"]["pass"] == 1
        assert result["summary"]["fail"] == 1
        assert result["summary"]["warn"] == 1
        assert result["summary"]["total"] == 3

    def test_multi_item_check(self):
        result = _run_check_list([_mock_check_multi])
        assert result["summary"]["total"] == 3
        assert result["summary"]["pass"] == 1
        assert result["summary"]["fail"] == 1
        assert result["summary"]["warn"] == 1

    def test_exception_in_check(self):
        result = _run_check_list([_mock_check_raise])
        assert result["summary"]["fail"] == 1
        assert "kaboom" in result["sections"][0]["items"][0]["detail"]

    def test_empty_list(self):
        result = _run_check_list([])
        assert result["summary"]["total"] == 0
        assert result["sections"] == []

    def test_sections_structure(self):
        result = _run_check_list([_mock_check_pass, _mock_check_fail])
        assert len(result["sections"]) == 2
        for sec in result["sections"]:
            assert "title" in sec
            assert "items" in sec

    def test_timestamp_is_iso_format(self):
        result = _run_check_list([_mock_check_pass])
        ts = result["timestamp"]
        assert "T" in ts  # ISO format has a T separator


# =====================================================================
# run_phase1_checks / run_phase2_checks
# =====================================================================

class TestRunPhaseChecks:
    def test_phase1_returns_dict(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]):
            result = run_phase1_checks()
        assert isinstance(result, dict)
        assert "sections" in result

    def test_phase2_returns_dict(self):
        with patch("checks._PHASE2_CHECKS", [_mock_check_fail]):
            result = run_phase2_checks()
        assert isinstance(result, dict)
        assert result["summary"]["fail"] == 1

    def test_phase1_uses_phase1_checks(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass, _mock_check_warn]):
            result = run_phase1_checks()
        assert result["summary"]["total"] == 2

    def test_phase2_uses_phase2_checks(self):
        with patch("checks._PHASE2_CHECKS", [_mock_check_skip]):
            result = run_phase2_checks()
        assert result["summary"]["skip"] == 1


# =====================================================================
# run_phased_checks
# =====================================================================

class TestRunPhasedChecks:
    def test_returns_dict_with_phase_keys(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]), \
             patch("checks._PHASE2_CHECKS", [_mock_check_fail]):
            result = run_phased_checks()
        assert "phase1" in result
        assert "phase2" in result

    def test_phase1_has_label(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]), \
             patch("checks._PHASE2_CHECKS", [_mock_check_pass]):
            result = run_phased_checks()
        assert result["phase1"]["label"] == PHASE1_LABEL

    def test_phase2_has_label(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]), \
             patch("checks._PHASE2_CHECKS", [_mock_check_pass]):
            result = run_phased_checks()
        assert result["phase2"]["label"] == PHASE2_LABEL

    def test_phase_results_independent(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]), \
             patch("checks._PHASE2_CHECKS", [_mock_check_fail]):
            result = run_phased_checks()
        assert result["phase1"]["summary"]["pass"] == 1
        assert result["phase1"]["summary"]["fail"] == 0
        assert result["phase2"]["summary"]["fail"] == 1
        assert result["phase2"]["summary"]["pass"] == 0

    def test_each_phase_has_timestamp(self):
        with patch("checks._PHASE1_CHECKS", [_mock_check_pass]), \
             patch("checks._PHASE2_CHECKS", [_mock_check_pass]):
            result = run_phased_checks()
        assert "timestamp" in result["phase1"]
        assert "timestamp" in result["phase2"]


# =====================================================================
# run_all_checks (unchanged behaviour)
# =====================================================================

class TestRunAllChecks:
    def test_returns_dict(self):
        with patch("checks._CHECK_FUNCTIONS", [_mock_check_pass]):
            result = run_all_checks()
        assert isinstance(result, dict)

    def test_counts_all_statuses(self):
        with patch("checks._CHECK_FUNCTIONS",
                   [_mock_check_pass, _mock_check_fail, _mock_check_warn, _mock_check_skip]):
            result = run_all_checks()
        s = result["summary"]
        assert s["pass"] == 1
        assert s["fail"] == 1
        assert s["warn"] == 1
        assert s["skip"] == 1
        assert s["total"] == 4

    def test_handles_exception(self):
        with patch("checks._CHECK_FUNCTIONS", [_mock_check_raise]):
            result = run_all_checks()
        assert result["summary"]["fail"] == 1

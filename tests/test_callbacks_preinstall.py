"""
Tests for callbacks/pre_install.py — pre-install checklist tab helpers.

Covers:
  _render_checklist_results, submit_checklist_validation,
  poll_checklist_status
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from dash import html

from callbacks.pre_install import (
    _render_checklist_results,
    poll_checklist_status,
    submit_checklist_validation,
)

# ── Sample fixtures ──────────────────────────────────────────────────────

def _make_results(n_pass=3, n_fail=1, n_warn=0, n_skip=0):
    """Build a synthetic checklist results dict."""
    items = []
    for i in range(n_pass):
        items.append({"name": f"Check {i}", "status": "pass", "detail": "OK"})
    for i in range(n_fail):
        items.append({"name": f"Fail {i}", "status": "fail", "detail": "Failed"})
    for i in range(n_warn):
        items.append({"name": f"Warn {i}", "status": "warn", "detail": "Warning"})
    for i in range(n_skip):
        items.append({"name": f"Skip {i}", "status": "skip", "detail": "Skipped"})
    return {
        "sections": [
            {"title": "Section A", "items": items},
        ],
        "summary": {
            "pass": n_pass,
            "fail": n_fail,
            "warn": n_warn,
            "skip": n_skip,
            "total": n_pass + n_fail + n_warn + n_skip,
        },
        "timestamp": "2025-01-15 10:30:00",
    }


# ── _render_checklist_results tests ──────────────────────────────────────

class TestRenderChecklistResults:
    def test_returns_div(self):
        results = _make_results()
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)

    def test_all_pass(self):
        results = _make_results(n_pass=5, n_fail=0)
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)

    def test_all_fail(self):
        results = _make_results(n_pass=0, n_fail=4)
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)

    def test_mixed_statuses(self):
        results = _make_results(n_pass=2, n_fail=1, n_warn=1, n_skip=1)
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)

    def test_multiple_sections_layout(self):
        results = {
            "sections": [
                {"title": "Net", "items": [{"name": "A", "status": "pass", "detail": ""}]},
                {"title": "Storage", "items": [{"name": "B", "status": "fail", "detail": "X"}]},
                {"title": "BIOS", "items": [{"name": "C", "status": "warn", "detail": "Y"}]},
            ],
            "summary": {"pass": 1, "fail": 1, "warn": 1, "skip": 0, "total": 3},
            "timestamp": "2025-01-15 11:00:00",
        }
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)

    def test_empty_sections(self):
        results = {
            "sections": [],
            "summary": {"pass": 0, "fail": 0, "warn": 0, "skip": 0, "total": 0},
            "timestamp": "",
        }
        output = _render_checklist_results(results)
        assert isinstance(output, html.Div)


# ── submit_checklist_validation tests ────────────────────────────────────

class TestSubmitChecklistValidation:
    @patch("callbacks.pre_install.threading")
    @patch("callbacks.pre_install.state")
    def test_starts_thread_when_idle(self, mock_state, mock_threading):
        mock_state.checklist_lock = MagicMock()
        state_dict = MagicMock()
        state_dict.get.return_value = "idle"
        state_dict.__getitem__ = lambda self, k: {"status": "idle"}.get(k)
        mock_state.checklist_state = state_dict
        status, disabled, job_state = submit_checklist_validation(1)
        assert isinstance(status, html.Span)
        assert disabled is False
        assert job_state["status"] == "running"
        mock_threading.Thread.assert_called_once()

    @patch("callbacks.pre_install.threading")
    @patch("callbacks.pre_install.state")
    def test_already_running_no_new_thread(self, mock_state, mock_threading):
        mock_state.checklist_lock = MagicMock()
        d = {"status": "running", "results": None, "error": None}
        mock_state.checklist_state = d
        mock_state.checklist_state = MagicMock()
        mock_state.checklist_state.get = lambda k, default=None: d.get(k, default)
        status, disabled, job_state = submit_checklist_validation(1)
        assert "already running" in status.children
        assert job_state["status"] == "running"
        mock_threading.Thread.assert_not_called()


# ── poll_checklist_status tests ──────────────────────────────────────────

class TestPollChecklistStatus:
    @patch("callbacks.pre_install.state")
    def test_running_state(self, mock_state):
        mock_state.checklist_lock = MagicMock()
        mock_state.checklist_state = MagicMock()
        mock_state.checklist_state.copy.return_value = {
            "status": "running", "results": None, "error": None,
        }
        result = poll_checklist_status(1, {"status": "running"})
        assert len(result) == 5
        status, disabled, results_panel, summary, job_state = result
        assert disabled is False

    @patch("callbacks.pre_install.state")
    def test_done_state(self, mock_state):
        mock_state.checklist_lock = MagicMock()
        mock_state.checklist_state = MagicMock()
        mock_state.checklist_state.copy.return_value = {
            "status": "done",
            "results": _make_results(n_pass=4, n_fail=0),
            "error": None,
        }
        result = poll_checklist_status(1, {"status": "running"})
        status, disabled, rendered, summary, job_state = result
        assert disabled is True
        assert job_state["status"] == "done"

    @patch("callbacks.pre_install.state")
    def test_error_state(self, mock_state):
        mock_state.checklist_lock = MagicMock()
        mock_state.checklist_state = MagicMock()
        mock_state.checklist_state.copy.return_value = {
            "status": "error", "results": None, "error": "SSH failure",
        }
        result = poll_checklist_status(1, {"status": "running"})
        status, disabled, error_panel, summary, job_state = result
        assert disabled is True
        assert job_state["status"] == "error"

    @patch("callbacks.pre_install.state")
    def test_idle_state_returns_no_update(self, mock_state):
        mock_state.checklist_lock = MagicMock()
        mock_state.checklist_state = MagicMock()
        mock_state.checklist_state.copy.return_value = {
            "status": "idle", "results": None, "error": None,
        }
        result = poll_checklist_status(1, {"status": "idle"})
        # Should return dash.no_update for most fields
        assert result[1] is True  # disabled

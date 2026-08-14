"""
tests/test_history.py — Tests for Job History Timeline feature.

Tests timeline figure generation, empty-list handling, and date filtering.
"""

import pytest

from callbacks.history import (
    _job_color,
    _job_status_label,
    build_summary_table,
    build_timeline_figure,
    filter_jobs_by_date,
)

# ── Fixtures ─────────────────────────────────────────────────────────────

@pytest.fixture
def sample_jobs():
    """Return a list of mock historical jobs."""
    return [
        {
            "job_id": "1001",
            "batch_host": "node001",
            "timestamp": "2025-01-10 09:00:00",
            "totals": {"total_nodes": 10, "ok": 10, "warn": 0},
            "file": "health_1001.json",
        },
        {
            "job_id": "1002",
            "batch_host": "node002",
            "timestamp": "2025-01-12 14:30:00",
            "totals": {"total_nodes": 8, "ok": 6, "warn": 2},
            "file": "health_1002.json",
        },
        {
            "job_id": "1003",
            "batch_host": "node001",
            "timestamp": "2025-01-15 10:00:00",
            "totals": {"total_nodes": 12, "ok": 9, "warn": 1},
            "file": "health_1003.json",
        },
        {
            "job_id": "1004",
            "batch_host": "node003",
            "timestamp": "2025-01-18 08:15:00",
            "totals": {"total_nodes": 5, "ok": 3, "warn": 0},
            "file": "health_1004.json",
        },
    ]


# ── Tests: job colour / status helpers ───────────────────────────────────

def test_job_color_all_ok():
    assert _job_color({"total_nodes": 10, "ok": 10, "warn": 0}) == "#2ecc71"


def test_job_color_warnings():
    assert _job_color({"total_nodes": 10, "ok": 8, "warn": 2}) == "#f1c40f"


def test_job_color_critical():
    assert _job_color({"total_nodes": 10, "ok": 5, "warn": 2}) == "#e74c3c"


def test_job_status_label():
    assert _job_status_label({"total_nodes": 10, "ok": 10, "warn": 0}) == "All OK"
    assert _job_status_label({"total_nodes": 10, "ok": 8, "warn": 2}) == "Warnings"
    assert _job_status_label({"total_nodes": 10, "ok": 5, "warn": 2}) == "Critical"


# ── Tests: timeline figure generation ────────────────────────────────────

def test_timeline_figure_with_jobs(sample_jobs):
    """Timeline figure should have one bar trace with correct number of data points."""
    fig = build_timeline_figure(sample_jobs)
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert len(trace.y) == 4
    assert trace.orientation == "h"
    # Check that custom IDs match job IDs
    assert list(trace.customdata) == ["1001", "1002", "1003", "1004"]


def test_timeline_figure_empty():
    """Timeline figure with no jobs should show an annotation, not a trace."""
    fig = build_timeline_figure([])
    assert len(fig.data) == 0
    assert len(fig.layout.annotations) == 1
    assert "No historical jobs" in fig.layout.annotations[0].text


def test_timeline_figure_single_job():
    """Timeline with a single job should work correctly."""
    jobs = [{
        "job_id": "999",
        "batch_host": "host1",
        "timestamp": "2025-02-01 12:00:00",
        "totals": {"total_nodes": 3, "ok": 3, "warn": 0},
        "file": "health_999.json",
    }]
    fig = build_timeline_figure(jobs)
    assert len(fig.data) == 1
    assert len(fig.data[0].y) == 1


# ── Tests: summary table ────────────────────────────────────────────────

def test_summary_table_with_jobs(sample_jobs):
    """Summary table should return a dbc.Table component."""
    table = build_summary_table(sample_jobs)
    assert table is not None
    assert hasattr(table, "children")  # dbc.Table has children


def test_summary_table_empty():
    """Summary table with no jobs should return a message."""
    result = build_summary_table([])
    # Should be an html.P element
    assert hasattr(result, "children")


# ── Tests: date filtering ────────────────────────────────────────────────

def test_filter_no_dates(sample_jobs):
    """No date filter returns all jobs."""
    result = filter_jobs_by_date(sample_jobs, None, None)
    assert len(result) == 4


def test_filter_start_date_only(sample_jobs):
    """Filtering with start_date only."""
    result = filter_jobs_by_date(sample_jobs, "2025-01-13", None)
    assert len(result) == 2
    assert all(j["job_id"] in ("1003", "1004") for j in result)


def test_filter_end_date_only(sample_jobs):
    """Filtering with end_date only."""
    result = filter_jobs_by_date(sample_jobs, None, "2025-01-12")
    assert len(result) == 2
    assert all(j["job_id"] in ("1001", "1002") for j in result)


def test_filter_date_range(sample_jobs):
    """Filtering with both start and end date."""
    result = filter_jobs_by_date(sample_jobs, "2025-01-11", "2025-01-16")
    assert len(result) == 2
    assert all(j["job_id"] in ("1002", "1003") for j in result)


def test_filter_no_matches(sample_jobs):
    """Filtering with a range that matches no jobs."""
    result = filter_jobs_by_date(sample_jobs, "2025-06-01", "2025-06-30")
    assert len(result) == 0


def test_filter_handles_empty_timestamp():
    """Jobs with empty timestamps are excluded when filtering."""
    jobs = [
        {"job_id": "1", "timestamp": "", "totals": {}, "file": "h.json"},
        {"job_id": "2", "timestamp": "2025-01-15 10:00:00", "totals": {}, "file": "h2.json"},
    ]
    result = filter_jobs_by_date(jobs, "2025-01-01", "2025-12-31")
    assert len(result) == 1
    assert result[0]["job_id"] == "2"

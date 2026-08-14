"""
tests/test_api_extended.py — Extended tests for the HPC Dashboard REST API.

Tests for task management, events, OpenAPI spec, API versioning headers,
and request-id correlation headers.
"""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest

import api.middleware  # noqa: F401 — ensure middleware is registered
import api.routes  # noqa: F401 — ensure routes are registered
from app import app
from utils.event_bus import Event, EventBus
from utils.task_queue import TaskQueue, TaskStatus


@pytest.fixture
def client():
    """Provide a Flask test client with testing mode enabled."""
    from dash import html

    if app.layout is None:
        app.layout = html.Div("test")
    server = app.server
    server.config["TESTING"] = True
    with server.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    """Clear rate-limit counters before each test."""
    import api.middleware as mw
    mw._request_counts.clear()
    yield
    mw._request_counts.clear()


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """Disable API key auth by default in tests."""
    import api.middleware as mw
    monkeypatch.setattr(mw, "HPC_API_KEY", "")


# ── Task list endpoint ───────────────────────────────────────────────────

class TestListTasks:
    def test_list_tasks_empty(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["tasks"] == []
            assert data["count"] == 0

    def test_list_tasks_with_tasks(self, client):
        q = TaskQueue()
        # Submit a fast task
        tid = q.submit(lambda: "done", name="test-task")
        # Give the task a moment to complete
        time.sleep(0.1)
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] >= 1
            task_ids = [t["task_id"] for t in data["tasks"]]
            assert tid in task_ids

    def test_list_tasks_filter_by_status_pending(self, client):
        q = TaskQueue(max_workers=0)  # no workers -> tasks stay pending-ish
        # Manually add a pending task
        from utils.task_queue import Task
        task = Task(task_id="pend01", name="pending-task", func=lambda: None)
        task.status = TaskStatus.PENDING
        q._tasks["pend01"] = task
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks?status=pending")
            assert resp.status_code == 200
            data = resp.get_json()
            assert all(t["status"] == "pending" for t in data["tasks"])

    def test_list_tasks_filter_by_status_completed(self, client):
        q = TaskQueue()
        tid = q.submit(lambda: "result", name="completed-task")
        time.sleep(0.1)
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks?status=completed")
            assert resp.status_code == 200
            data = resp.get_json()
            assert all(t["status"] == "completed" for t in data["tasks"])

    def test_list_tasks_filter_by_status_returns_empty_for_no_match(self, client):
        q = TaskQueue()
        tid = q.submit(lambda: "result", name="completed-task")
        time.sleep(0.1)
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks?status=failed")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 0


# ── Get task endpoint ────────────────────────────────────────────────────

class TestGetTask:
    def test_get_task_found(self, client):
        q = TaskQueue()
        tid = q.submit(lambda: "hello", name="my-task")
        time.sleep(0.1)
        with patch("utils.task_queue.queue", q):
            resp = client.get(f"/api/v1/tasks/{tid}")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["task_id"] == tid
            assert data["name"] == "my-task"

    def test_get_task_not_found(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks/nonexistent999")
            assert resp.status_code == 404
            data = resp.get_json()
            assert "error" in data
            assert "not found" in data["error"].lower()

    def test_get_task_shows_status(self, client):
        q = TaskQueue()
        tid = q.submit(lambda: 42, name="status-task")
        time.sleep(0.1)
        with patch("utils.task_queue.queue", q):
            resp = client.get(f"/api/v1/tasks/{tid}")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["status"] in ("pending", "running", "completed", "failed", "cancelled")


# ── Cancel task endpoint ─────────────────────────────────────────────────

class TestCancelTask:
    def test_cancel_task_not_found(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.post("/api/v1/tasks/nonexistent999/cancel")
            assert resp.status_code == 404
            data = resp.get_json()
            assert "error" in data

    def test_cancel_task_already_completed(self, client):
        q = TaskQueue()
        tid = q.submit(lambda: "done", name="fast-task")
        time.sleep(0.1)  # let it complete
        with patch("utils.task_queue.queue", q):
            resp = client.post(f"/api/v1/tasks/{tid}/cancel")
            assert resp.status_code == 404
            data = resp.get_json()
            assert "error" in data
            assert "already completed" in data["error"].lower() or "not found" in data["error"].lower()

    def test_cancel_task_pending(self, client):
        q = TaskQueue()
        # Create a task that's stuck pending
        from utils.task_queue import Task
        task = Task(task_id="cancel01", name="cancel-me", func=lambda: None)
        task.status = TaskStatus.PENDING
        q._tasks["cancel01"] = task
        with patch("utils.task_queue.queue", q):
            resp = client.post("/api/v1/tasks/cancel01/cancel")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["status"] == "cancelled"
            assert data["task_id"] == "cancel01"

    def test_cancel_task_running(self, client):
        q = TaskQueue()
        from utils.task_queue import Task
        task = Task(task_id="cancel02", name="running-task", func=lambda: None)
        task.status = TaskStatus.RUNNING
        q._tasks["cancel02"] = task
        with patch("utils.task_queue.queue", q):
            resp = client.post("/api/v1/tasks/cancel02/cancel")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["status"] == "cancelled"


# ── Events endpoint ──────────────────────────────────────────────────────

class TestGetEvents:
    def test_events_empty(self, client):
        bus = EventBus()
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["events"] == []
            assert data["count"] == 0

    def test_events_with_data(self, client):
        bus = EventBus()
        bus.publish(Event(topic="test.event", data={"key": "value"}, source="test"))
        bus.publish(Event(topic="test.event2", data={"key2": "value2"}, source="test"))
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 2
            assert len(data["events"]) == 2

    def test_events_filtered_by_topic(self, client):
        bus = EventBus()
        bus.publish(Event(topic="alert.raised", data={"msg": "high cpu"}))
        bus.publish(Event(topic="data.refreshed", data={"msg": "done"}))
        bus.publish(Event(topic="alert.raised", data={"msg": "high mem"}))
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events?topic=alert.raised")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 2
            assert all(e["topic"] == "alert.raised" for e in data["events"])

    def test_events_limit(self, client):
        bus = EventBus()
        for i in range(10):
            bus.publish(Event(topic="test.event", data={"i": i}))
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events?limit=3")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 3
            assert len(data["events"]) == 3

    def test_events_limit_max_200(self, client):
        bus = EventBus()
        for i in range(5):
            bus.publish(Event(topic="test.event", data={"i": i}))
        with patch("utils.event_bus.bus", bus):
            # Request limit beyond max — should cap at 200 (but only 5 events exist)
            resp = client.get("/api/v1/events?limit=500")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 5

    def test_events_default_limit(self, client):
        bus = EventBus()
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 0

    def test_events_topic_no_match(self, client):
        bus = EventBus()
        bus.publish(Event(topic="alert.raised", data={"msg": "test"}))
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events?topic=nonexistent.topic")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 0


# ── OpenAPI spec endpoint ────────────────────────────────────────────────

class TestOpenAPISpec:
    def test_openapi_returns_valid_spec(self, client):
        resp = client.get("/api/v1/openapi.json")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["openapi"] == "3.0.3"
        assert data["info"]["title"] == "HPC Dashboard API"
        assert data["info"]["version"] == "6.0.0"

    def test_openapi_has_paths(self, client):
        resp = client.get("/api/v1/openapi.json")
        data = resp.get_json()
        assert "paths" in data
        assert "/api/v1/health" in data["paths"]
        assert "/api/v1/tasks" in data["paths"]
        assert "/api/v1/events" in data["paths"]

    def test_openapi_content_type_json(self, client):
        resp = client.get("/api/v1/openapi.json")
        assert resp.content_type.startswith("application/json")

    def test_openapi_has_description(self, client):
        resp = client.get("/api/v1/openapi.json")
        data = resp.get_json()
        assert "description" in data["info"]
        assert len(data["info"]["description"]) > 0


# ── API version headers ──────────────────────────────────────────────────

class TestAPIVersionHeaders:
    def test_version_header_on_health(self, client):
        resp = client.get("/api/v1/health")
        assert resp.headers.get("X-API-Version") == "6.0.0"

    def test_version_header_on_tasks(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks")
            assert resp.headers.get("X-API-Version") == "6.0.0"

    def test_version_header_on_events(self, client):
        bus = EventBus()
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events")
            assert resp.headers.get("X-API-Version") == "6.0.0"

    def test_version_header_on_openapi(self, client):
        resp = client.get("/api/v1/openapi.json")
        assert resp.headers.get("X-API-Version") == "6.0.0"

    def test_version_header_on_error_response(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks/nonexistent999")
            assert resp.status_code == 404
            assert resp.headers.get("X-API-Version") == "6.0.0"


# ── Request-Id header ────────────────────────────────────────────────────

class TestRequestIdHeader:
    def test_request_id_present_on_health(self, client):
        resp = client.get("/api/v1/health")
        rid = resp.headers.get("X-Request-Id")
        assert rid is not None
        assert len(rid) > 0

    def test_request_id_present_on_tasks(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks")
            rid = resp.headers.get("X-Request-Id")
            assert rid is not None

    def test_request_id_present_on_events(self, client):
        bus = EventBus()
        with patch("utils.event_bus.bus", bus):
            resp = client.get("/api/v1/events")
            rid = resp.headers.get("X-Request-Id")
            assert rid is not None

    def test_request_id_present_on_404(self, client):
        q = TaskQueue()
        with patch("utils.task_queue.queue", q):
            resp = client.get("/api/v1/tasks/nonexistent999")
            assert resp.status_code == 404
            rid = resp.headers.get("X-Request-Id")
            assert rid is not None

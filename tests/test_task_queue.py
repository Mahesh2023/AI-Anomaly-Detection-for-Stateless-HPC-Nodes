"""Tests for utils.task_queue — background task queue with status tracking."""
from __future__ import annotations

import threading
import time

import pytest

from utils.task_queue import (
    Task,
    TaskQueue,
    TaskResult,
    TaskStatus,
    queue,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def tq() -> TaskQueue:
    """Return a fresh TaskQueue for each test."""
    return TaskQueue(max_workers=4)


# ---------------------------------------------------------------------------
# TaskStatus enum
# ---------------------------------------------------------------------------

class TestTaskStatus:
    def test_status_values(self):
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.RUNNING.value == "running"
        assert TaskStatus.COMPLETED.value == "completed"
        assert TaskStatus.FAILED.value == "failed"
        assert TaskStatus.CANCELLED.value == "cancelled"


# ---------------------------------------------------------------------------
# TaskResult
# ---------------------------------------------------------------------------

class TestTaskResult:
    def test_result_to_dict(self):
        r = TaskResult(
            task_id="abc",
            status=TaskStatus.COMPLETED,
            result=42,
            duration=1.2345,
        )
        d = r.to_dict()
        assert d["task_id"] == "abc"
        assert d["status"] == "completed"
        assert d["result"] == 42
        assert d["error"] is None
        assert d["duration"] == 1.234  # rounded to 3
        assert "completed_at" in d

    def test_result_with_error(self):
        r = TaskResult(
            task_id="x",
            status=TaskStatus.FAILED,
            error="boom",
            duration=0.5,
        )
        d = r.to_dict()
        assert d["error"] == "boom"
        assert d["result"] is None


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------

class TestTask:
    def test_task_initial_status(self):
        t = Task(task_id="t1", name="test", func=lambda: None)
        assert t.status == TaskStatus.PENDING

    def test_task_to_dict(self):
        t = Task(task_id="t1", name="my_task", func=lambda: None)
        d = t.to_dict()
        assert d["task_id"] == "t1"
        assert d["name"] == "my_task"
        assert d["status"] == "pending"
        assert d["result"] is None
        assert "created_at" in d
        assert d["started_at"] is None

    def test_task_to_dict_with_result(self):
        t = Task(task_id="t1", name="my_task", func=lambda: None)
        t.result = TaskResult("t1", TaskStatus.COMPLETED, result="ok", duration=0.1)
        d = t.to_dict()
        assert d["result"] is not None
        assert d["result"]["status"] == "completed"

    def test_task_cancel(self):
        t = Task(task_id="t1", name="test", func=lambda: None)
        assert not t.is_cancelled
        t.cancel()
        assert t.is_cancelled
        assert t.status == TaskStatus.CANCELLED

    def test_task_kwargs_default(self):
        t = Task(task_id="t1", name="test", func=lambda: None)
        assert t.kwargs == {}


# ---------------------------------------------------------------------------
# Submit and complete
# ---------------------------------------------------------------------------

class TestSubmitAndComplete:
    def test_submit_returns_task_id(self, tq: TaskQueue):
        tid = tq.submit(lambda: 42, name="add")
        assert isinstance(tid, str)
        assert len(tid) == 12

    def test_submit_and_complete(self, tq: TaskQueue):
        tid = tq.submit(lambda: "result", name="quick")
        time.sleep(0.2)
        task = tq.get_task(tid)
        assert task is not None
        assert task.status == TaskStatus.COMPLETED
        assert task.result is not None
        assert task.result.result == "result"

    def test_submit_with_args(self, tq: TaskQueue):
        def add(a, b):
            return a + b

        tid = tq.submit(add, 3, 4, name="add")
        time.sleep(0.2)
        task = tq.get_task(tid)
        assert task.result.result == 7

    def test_submit_default_name(self, tq: TaskQueue):
        def my_function():
            return 1

        tid = tq.submit(my_function)
        task = tq.get_task(tid)
        assert task.name == "my_function"


# ---------------------------------------------------------------------------
# Status transitions
# ---------------------------------------------------------------------------

class TestStatusTransitions:
    def test_pending_to_running_to_completed(self, tq: TaskQueue):
        barrier = threading.Event()

        def slow():
            barrier.wait(timeout=2)
            return "done"

        tid = tq.submit(slow, name="slow")
        time.sleep(0.1)
        assert tq.get_status(tid) == TaskStatus.RUNNING
        barrier.set()
        time.sleep(0.2)
        assert tq.get_status(tid) == TaskStatus.COMPLETED

    def test_completed_has_duration(self, tq: TaskQueue):
        tid = tq.submit(lambda: time.sleep(0.05) or "ok", name="timed")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.result.duration >= 0.04


# ---------------------------------------------------------------------------
# Failed tasks
# ---------------------------------------------------------------------------

class TestFailedTask:
    def test_exception_sets_failed(self, tq: TaskQueue):
        def fail():
            raise RuntimeError("task error")

        tid = tq.submit(fail, name="fail")
        time.sleep(0.2)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.FAILED
        assert task.result.error == "task error"

    def test_failed_result_status(self, tq: TaskQueue):
        def fail():
            raise ValueError("bad")

        tid = tq.submit(fail, name="fail2")
        time.sleep(0.2)
        assert tq.get_task(tid).result.status == TaskStatus.FAILED


# ---------------------------------------------------------------------------
# Cancel
# ---------------------------------------------------------------------------

class TestCancel:
    def test_cancel_pending_task(self, tq: TaskQueue):
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="block")
        time.sleep(0.1)
        result = tq.cancel(tid)
        assert result is True
        assert tq.get_status(tid) == TaskStatus.CANCELLED
        barrier.set()

    def test_cancel_nonexistent(self, tq: TaskQueue):
        assert tq.cancel("nonexistent") is False

    def test_cancel_completed_task(self, tq: TaskQueue):
        tid = tq.submit(lambda: 1, name="fast")
        time.sleep(0.2)
        assert tq.cancel(tid) is False


# ---------------------------------------------------------------------------
# Get task / get status
# ---------------------------------------------------------------------------

class TestGetTaskAndStatus:
    def test_get_task_existing(self, tq: TaskQueue):
        tid = tq.submit(lambda: 1, name="t")
        assert tq.get_task(tid) is not None

    def test_get_task_missing(self, tq: TaskQueue):
        assert tq.get_task("nonexistent") is None

    def test_get_status_existing(self, tq: TaskQueue):
        tid = tq.submit(lambda: 1, name="t")
        status = tq.get_status(tid)
        assert status in (TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.COMPLETED)

    def test_get_status_missing(self, tq: TaskQueue):
        assert tq.get_status("nonexistent") is None


# ---------------------------------------------------------------------------
# List tasks
# ---------------------------------------------------------------------------

class TestListTasks:
    def test_list_all_tasks(self, tq: TaskQueue):
        tq.submit(lambda: 1, name="a")
        tq.submit(lambda: 2, name="b")
        time.sleep(0.2)
        tasks = tq.list_tasks()
        assert len(tasks) == 2

    def test_list_tasks_by_status(self, tq: TaskQueue):
        tq.submit(lambda: 1, name="ok")

        def fail():
            raise RuntimeError("nope")

        tq.submit(fail, name="bad")
        time.sleep(0.3)
        completed = tq.list_tasks(status=TaskStatus.COMPLETED)
        failed = tq.list_tasks(status=TaskStatus.FAILED)
        assert len(completed) == 1
        assert len(failed) == 1

    def test_list_tasks_returns_dicts(self, tq: TaskQueue):
        tq.submit(lambda: 1, name="t")
        time.sleep(0.2)
        tasks = tq.list_tasks()
        assert isinstance(tasks[0], dict)
        assert "task_id" in tasks[0]


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------

class TestCleanup:
    def test_cleanup_removes_old(self, tq: TaskQueue):
        tid = tq.submit(lambda: 1, name="old")
        time.sleep(0.2)
        task = tq.get_task(tid)
        # Backdate the completed_at
        task.result.completed_at = time.time() - 7200
        removed = tq.cleanup(max_age=3600)
        assert removed == 1
        assert tq.get_task(tid) is None

    def test_cleanup_keeps_recent(self, tq: TaskQueue):
        tq.submit(lambda: 1, name="recent")
        time.sleep(0.2)
        removed = tq.cleanup(max_age=3600)
        assert removed == 0

    def test_cleanup_ignores_running(self, tq: TaskQueue):
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tq.submit(blocking, name="running")
        time.sleep(0.1)
        removed = tq.cleanup(max_age=0)
        assert removed == 0
        barrier.set()


# ---------------------------------------------------------------------------
# Clear
# ---------------------------------------------------------------------------

class TestClear:
    def test_clear_removes_all(self, tq: TaskQueue):
        tq.submit(lambda: 1, name="a")
        tq.submit(lambda: 2, name="b")
        time.sleep(0.2)
        tq.clear()
        assert tq.list_tasks() == []


# ---------------------------------------------------------------------------
# Thread safety
# ---------------------------------------------------------------------------

class TestThreadSafety:
    def test_concurrent_submits(self, tq: TaskQueue):
        results: list[str] = []
        lock = threading.Lock()

        def worker(idx: int) -> None:
            tid = tq.submit(lambda i=idx: i, name=f"w{idx}")
            with lock:
                results.append(tid)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 20
        assert len(set(results)) == 20  # all unique IDs

    def test_concurrent_status_reads(self, tq: TaskQueue):
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="block")
        time.sleep(0.05)

        statuses: list[TaskStatus | None] = []
        lock = threading.Lock()

        def reader() -> None:
            s = tq.get_status(tid)
            with lock:
                statuses.append(s)

        threads = [threading.Thread(target=reader) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        barrier.set()

        assert len(statuses) == 10
        assert all(s is not None for s in statuses)


# ---------------------------------------------------------------------------
# Max workers limit
# ---------------------------------------------------------------------------

class TestMaxWorkers:
    def test_max_workers_default(self):
        tq = TaskQueue()
        assert tq.max_workers == 4

    def test_custom_max_workers(self):
        tq = TaskQueue(max_workers=2)
        assert tq.max_workers == 2


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

class TestGlobalQueue:
    def test_global_queue_exists(self):
        assert isinstance(queue, TaskQueue)

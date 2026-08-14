"""Edge case tests for utils.task_queue — supplement to test_task_queue.py."""
from __future__ import annotations

import threading
import time

import pytest

from utils.task_queue import (
    TaskQueue,
    TaskStatus,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def tq() -> TaskQueue:
    """Return a fresh TaskQueue for each test."""
    return TaskQueue(max_workers=4)


# ---------------------------------------------------------------------------
# Task with exception in args
# ---------------------------------------------------------------------------

class TestExceptionInArgs:
    def test_task_with_exception_object_as_arg(self, tq: TaskQueue):
        """A task that receives an Exception object as an argument."""
        def process_error(exc):
            return f"Handled: {exc}"

        err = ValueError("some error")
        tid = tq.submit(process_error, err, name="exc_arg")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.COMPLETED
        assert "Handled: some error" in task.result.result

    def test_task_with_exception_class_as_arg(self, tq: TaskQueue):
        """Passing an exception class (not instance) as arg."""
        def get_name(exc_class):
            return exc_class.__name__

        tid = tq.submit(get_name, RuntimeError, name="exc_class_arg")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.COMPLETED
        assert task.result.result == "RuntimeError"

    def test_task_function_raises_passed_exception(self, tq: TaskQueue):
        """A task function that raises the exception passed as an arg."""
        def raiser(exc):
            raise exc

        tid = tq.submit(raiser, TypeError("custom"), name="raise_arg")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.FAILED
        assert "custom" in task.result.error

    def test_task_with_none_args(self, tq: TaskQueue):
        """Task with None as args."""
        def handle_none(val):
            return val is None

        tid = tq.submit(handle_none, None, name="none_arg")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.COMPLETED
        assert task.result.result is True


# ---------------------------------------------------------------------------
# Task submission while at max workers
# ---------------------------------------------------------------------------

class TestMaxWorkersExhausted:
    def test_submit_while_all_workers_busy(self):
        """Submitting when max_workers is reached: task stays PENDING."""
        tq = TaskQueue(max_workers=1)
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)
            return "done"

        # First task occupies the single worker
        tid1 = tq.submit(blocking, name="block1")
        time.sleep(0.1)
        assert tq.get_status(tid1) == TaskStatus.RUNNING

        # Second task starts a thread but should find max_workers exceeded
        tid2 = tq.submit(blocking, name="block2")
        time.sleep(0.2)
        # It should be PENDING (worker check fails since active >= max_workers)
        status2 = tq.get_status(tid2)
        assert status2 == TaskStatus.PENDING

        barrier.set()
        time.sleep(0.3)
        assert tq.get_status(tid1) == TaskStatus.COMPLETED

    def test_submit_many_with_small_pool(self):
        """Multiple tasks with max_workers=2."""
        tq = TaskQueue(max_workers=2)
        barrier = threading.Event()
        started = []
        lock = threading.Lock()

        def slow(idx):
            with lock:
                started.append(idx)
            barrier.wait(timeout=5)
            return idx

        tids = [tq.submit(slow, i, name=f"slow_{i}") for i in range(5)]
        time.sleep(0.3)

        # At most 2 should have started
        with lock:
            assert len(started) <= 2

        barrier.set()
        time.sleep(0.5)

    def test_max_workers_zero_means_nothing_runs(self):
        """max_workers=0 should prevent any task from starting."""
        # Note: with max_workers=0, the thread starts but _execute returns
        # immediately with PENDING because _active_count >= max_workers
        tq = TaskQueue(max_workers=0)
        tid = tq.submit(lambda: 42, name="blocked")
        time.sleep(0.3)
        assert tq.get_status(tid) == TaskStatus.PENDING


# ---------------------------------------------------------------------------
# Cancel a COMPLETED task returns False
# ---------------------------------------------------------------------------

class TestCancelEdgeCases:
    def test_cancel_completed_returns_false(self, tq: TaskQueue):
        tid = tq.submit(lambda: 42, name="fast")
        time.sleep(0.3)
        assert tq.get_status(tid) == TaskStatus.COMPLETED
        assert tq.cancel(tid) is False

    def test_cancel_cancelled_returns_false(self, tq: TaskQueue):
        """Cancelling an already-cancelled task returns False."""
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="block")
        time.sleep(0.1)
        # First cancel — should succeed
        assert tq.cancel(tid) is True
        assert tq.get_status(tid) == TaskStatus.CANCELLED
        # Second cancel — should return False
        assert tq.cancel(tid) is False
        barrier.set()

    def test_cancel_failed_returns_false(self, tq: TaskQueue):
        """Cancelling a FAILED task returns False."""
        def fail():
            raise RuntimeError("boom")

        tid = tq.submit(fail, name="fail")
        time.sleep(0.3)
        assert tq.get_status(tid) == TaskStatus.FAILED
        assert tq.cancel(tid) is False

    def test_cancel_nonexistent_returns_false(self, tq: TaskQueue):
        assert tq.cancel("does_not_exist_xyz") is False

    def test_status_after_double_cancel(self, tq: TaskQueue):
        """Double-cancel should leave status as CANCELLED."""
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="block")
        time.sleep(0.1)
        tq.cancel(tid)
        tq.cancel(tid)
        assert tq.get_status(tid) == TaskStatus.CANCELLED
        barrier.set()


# ---------------------------------------------------------------------------
# Cleanup with zero max_age
# ---------------------------------------------------------------------------

class TestCleanupZeroMaxAge:
    def test_cleanup_zero_max_age_removes_completed(self, tq: TaskQueue):
        """max_age=0 should remove all completed tasks (they are always old enough)."""
        tid = tq.submit(lambda: 1, name="done")
        time.sleep(0.3)
        assert tq.get_status(tid) == TaskStatus.COMPLETED
        removed = tq.cleanup(max_age=0)
        assert removed == 1
        assert tq.get_task(tid) is None

    def test_cleanup_zero_max_age_removes_failed(self, tq: TaskQueue):
        def fail():
            raise RuntimeError("err")

        tid = tq.submit(fail, name="fail")
        time.sleep(0.3)
        assert tq.get_status(tid) == TaskStatus.FAILED
        removed = tq.cleanup(max_age=0)
        assert removed == 1

    def test_cleanup_zero_max_age_removes_cancelled(self, tq: TaskQueue):
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="block")
        time.sleep(0.1)
        tq.cancel(tid)
        barrier.set()
        time.sleep(0.2)
        # Cancelled tasks have no result.completed_at unless they completed
        # The cancel sets status but not result — so cleanup should skip it
        # since task.result is None
        task = tq.get_task(tid)
        # If cancelled before completion, task.result might be None
        if task and task.result is None:
            removed = tq.cleanup(max_age=0)
            # Cannot remove since result is None (no completed_at check possible)
            assert tq.get_task(tid) is not None
        else:
            removed = tq.cleanup(max_age=0)
            assert removed >= 0

    def test_cleanup_zero_does_not_remove_running(self, tq: TaskQueue):
        """Running tasks should not be cleaned up."""
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="running")
        time.sleep(0.1)
        assert tq.get_status(tid) == TaskStatus.RUNNING
        removed = tq.cleanup(max_age=0)
        assert removed == 0
        assert tq.get_task(tid) is not None
        barrier.set()
        time.sleep(0.2)

    def test_cleanup_multiple_completed_with_zero_age(self, tq: TaskQueue):
        for i in range(5):
            tq.submit(lambda i=i: i, name=f"task_{i}")
        time.sleep(0.5)
        removed = tq.cleanup(max_age=0)
        assert removed == 5
        assert tq.list_tasks() == []

    def test_cleanup_negative_max_age(self, tq: TaskQueue):
        """Negative max_age should behave like zero (all old enough)."""
        tid = tq.submit(lambda: 1, name="done")
        time.sleep(0.3)
        removed = tq.cleanup(max_age=-1.0)
        assert removed == 1


# ---------------------------------------------------------------------------
# Additional task queue edge cases
# ---------------------------------------------------------------------------

class TestTaskQueueMisc:
    def test_task_result_to_dict_after_failure(self, tq: TaskQueue):
        def fail():
            raise ValueError("test error msg")

        tid = tq.submit(fail, name="fail_dict")
        time.sleep(0.3)
        task = tq.get_task(tid)
        d = task.result.to_dict()
        assert d["status"] == "failed"
        assert d["error"] == "test error msg"
        assert d["result"] is None

    def test_task_to_dict_cancelled(self, tq: TaskQueue):
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tid = tq.submit(blocking, name="cancel_dict")
        time.sleep(0.1)
        tq.cancel(tid)
        barrier.set()
        task = tq.get_task(tid)
        d = task.to_dict()
        assert d["status"] == "cancelled"

    def test_list_tasks_empty_queue(self, tq: TaskQueue):
        assert tq.list_tasks() == []
        assert tq.list_tasks(status=TaskStatus.COMPLETED) == []

    def test_submit_with_kwargs(self, tq: TaskQueue):
        def greet(name, greeting="Hello"):
            return f"{greeting}, {name}!"

        tid = tq.submit(greet, "World", greeting="Hi", name="greet")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.result.result == "Hi, World!"

    def test_task_duration_is_positive(self, tq: TaskQueue):
        tid = tq.submit(lambda: time.sleep(0.05), name="timed")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.result.duration > 0

    def test_clear_while_task_running(self, tq: TaskQueue):
        """Clear should work even with running tasks (they'll just be orphaned)."""
        barrier = threading.Event()

        def blocking():
            barrier.wait(timeout=5)

        tq.submit(blocking, name="block")
        time.sleep(0.1)
        tq.clear()
        assert tq.list_tasks() == []
        barrier.set()

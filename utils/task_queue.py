"""Background task queue with status tracking.

Inspired by Celery / AWS SQS / Azure Queue Storage.
Manages long-running operations (benchmarks, health checks) with
status tracking and result retrieval.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class TaskStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskResult:
    """Result of a completed/failed task."""

    def __init__(
        self,
        task_id: str,
        status: TaskStatus,
        result: Any = None,
        error: str | None = None,
        duration: float = 0.0,
    ) -> None:
        self.task_id = task_id
        self.status = status
        self.result = result
        self.error = error
        self.duration = duration
        self.completed_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status.value,
            "result": self.result,
            "error": self.error,
            "duration": round(self.duration, 3),
            "completed_at": self.completed_at,
        }


class Task:
    """A tracked background task."""

    def __init__(
        self,
        task_id: str,
        name: str,
        func: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.task_id = task_id
        self.name = name
        self.func = func
        self.args = args
        self.kwargs = kwargs or {}
        self.status = TaskStatus.PENDING
        self.created_at = time.time()
        self.started_at: float | None = None
        self.result: TaskResult | None = None
        self._cancelled = threading.Event()

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()

    def cancel(self) -> None:
        self._cancelled.set()
        self.status = TaskStatus.CANCELLED

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "name": self.name,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "result": self.result.to_dict() if self.result else None,
        }


class TaskQueue:
    """Thread-safe task queue with worker pool."""

    def __init__(self, max_workers: int = 4) -> None:
        self.max_workers = max_workers
        self._tasks: dict[str, Task] = {}
        self._active_count = 0
        self._lock = threading.Lock()

    def submit(
        self,
        func: Callable[..., Any],
        *args: Any,
        name: str = "",
        **kwargs: Any,
    ) -> str:
        """Submit a task for background execution. Returns task_id."""
        task_id = uuid.uuid4().hex[:12]
        task = Task(
            task_id=task_id,
            name=name or func.__name__,
            func=func,
            args=args,
            kwargs=kwargs,
        )

        with self._lock:
            self._tasks[task_id] = task

        thread = threading.Thread(
            target=self._execute,
            args=(task,),
            daemon=True,
            name=f"task-{task_id}",
        )
        thread.start()
        return task_id

    def _execute(self, task: Task) -> None:
        """Execute a task in a worker thread."""
        with self._lock:
            if self._active_count >= self.max_workers:
                task.status = TaskStatus.PENDING
                return
            self._active_count += 1

        task.status = TaskStatus.RUNNING
        task.started_at = time.time()
        start = time.monotonic()

        try:
            if task.is_cancelled:
                return
            result = task.func(*task.args, **task.kwargs)
            task.result = TaskResult(
                task_id=task.task_id,
                status=TaskStatus.COMPLETED,
                result=result,
                duration=time.monotonic() - start,
            )
            task.status = TaskStatus.COMPLETED
        except Exception as exc:
            task.result = TaskResult(
                task_id=task.task_id,
                status=TaskStatus.FAILED,
                error=str(exc),
                duration=time.monotonic() - start,
            )
            task.status = TaskStatus.FAILED
            logger.error("Task %s (%s) failed: %s", task.task_id, task.name, exc)
        finally:
            with self._lock:
                self._active_count -= 1

    def get_task(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def get_status(self, task_id: str) -> TaskStatus | None:
        task = self._tasks.get(task_id)
        return task.status if task else None

    def cancel(self, task_id: str) -> bool:
        task = self._tasks.get(task_id)
        if task and task.status in (TaskStatus.PENDING, TaskStatus.RUNNING):
            task.cancel()
            return True
        return False

    def list_tasks(self, status: TaskStatus | None = None) -> list[dict[str, Any]]:
        with self._lock:
            tasks = list(self._tasks.values())
        if status:
            tasks = [t for t in tasks if t.status == status]
        return [t.to_dict() for t in tasks]

    def cleanup(self, max_age: float = 3600.0) -> int:
        """Remove old completed/failed tasks. Returns count removed."""
        now = time.time()
        removed = 0
        with self._lock:
            to_remove = []
            for tid, task in self._tasks.items():
                if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
                    if task.result and now - task.result.completed_at > max_age:
                        to_remove.append(tid)
            for tid in to_remove:
                del self._tasks[tid]
                removed += 1
        return removed

    def clear(self) -> None:
        with self._lock:
            self._tasks.clear()
            self._active_count = 0


# Global task queue
queue = TaskQueue()

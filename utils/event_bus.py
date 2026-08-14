"""In-process event bus for decoupled component communication.

Inspired by AWS SNS/EventBridge / Azure Event Grid.
Enables loose coupling between dashboard components.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)


class Event:
    """Typed event with metadata."""

    def __init__(
        self,
        topic: str,
        data: dict[str, Any] | None = None,
        source: str = "",
    ) -> None:
        self.topic = topic
        self.data = data or {}
        self.source = source
        self.timestamp = time.time()
        self.id = f"{topic}_{self.timestamp}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "topic": self.topic,
            "data": self.data,
            "source": self.source,
            "timestamp": self.timestamp,
        }


# Type for subscriber callbacks
Subscriber = Callable[[Event], None]


class EventBus:
    """Thread-safe publish-subscribe event bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Subscriber]] = defaultdict(list)
        self._history: list[Event] = []
        self._max_history = 1000
        self._lock = threading.Lock()

    def subscribe(self, topic: str, callback: Subscriber) -> Callable[[], None]:
        """Subscribe to a topic. Returns an unsubscribe function."""
        with self._lock:
            self._subscribers[topic].append(callback)

        def unsubscribe() -> None:
            with self._lock:
                try:
                    self._subscribers[topic].remove(callback)
                except ValueError:
                    pass

        return unsubscribe

    def publish(self, event: Event) -> int:
        """Publish an event. Returns number of subscribers notified."""
        with self._lock:
            # Store in history
            self._history.append(event)
            if len(self._history) > self._max_history:
                self._history = self._history[-self._max_history:]
            # Get subscribers (copy to avoid holding lock during callbacks)
            subs = list(self._subscribers.get(event.topic, []))
            # Also notify wildcard subscribers
            subs.extend(self._subscribers.get("*", []))

        notified = 0
        for sub in subs:
            try:
                sub(event)
                notified += 1
            except Exception:
                logger.exception("Event subscriber error for topic=%s", event.topic)

        return notified

    def get_history(self, topic: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Get recent events, optionally filtered by topic."""
        with self._lock:
            events = self._history if topic is None else [
                e for e in self._history if e.topic == topic
            ]
            return [e.to_dict() for e in events[-limit:]]

    def clear(self) -> None:
        """Clear all subscribers and history."""
        with self._lock:
            self._subscribers.clear()
            self._history.clear()

    @property
    def topics(self) -> list[str]:
        with self._lock:
            return list(self._subscribers.keys())


# Global event bus instance
bus = EventBus()

# Standard event topics
TOPIC_BENCHMARK_STARTED = "benchmark.started"
TOPIC_BENCHMARK_COMPLETED = "benchmark.completed"
TOPIC_BENCHMARK_FAILED = "benchmark.failed"
TOPIC_SSH_FAILURE = "ssh.failure"
TOPIC_ALERT_RAISED = "alert.raised"
TOPIC_ALERT_CLEARED = "alert.cleared"
TOPIC_DATA_REFRESHED = "data.refreshed"
TOPIC_HEALTH_CHECK = "health.check"

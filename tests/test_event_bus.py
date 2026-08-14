"""Tests for utils.event_bus — in-process pub/sub event bus."""
from __future__ import annotations

import threading
import time

import pytest

from utils.event_bus import (
    TOPIC_ALERT_CLEARED,
    TOPIC_ALERT_RAISED,
    TOPIC_BENCHMARK_COMPLETED,
    TOPIC_BENCHMARK_FAILED,
    TOPIC_BENCHMARK_STARTED,
    TOPIC_DATA_REFRESHED,
    TOPIC_HEALTH_CHECK,
    TOPIC_SSH_FAILURE,
    Event,
    EventBus,
    Subscriber,
    bus,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def event_bus() -> EventBus:
    """Return a fresh EventBus for each test."""
    return EventBus()


# ---------------------------------------------------------------------------
# Event creation
# ---------------------------------------------------------------------------

class TestEvent:
    def test_event_creation_defaults(self):
        e = Event(topic="test.topic")
        assert e.topic == "test.topic"
        assert e.data == {}
        assert e.source == ""
        assert isinstance(e.timestamp, float)
        assert e.id.startswith("test.topic_")

    def test_event_creation_with_data(self):
        e = Event(topic="a.b", data={"key": "val"}, source="mymod")
        assert e.data == {"key": "val"}
        assert e.source == "mymod"

    def test_event_to_dict(self):
        e = Event(topic="t", data={"x": 1}, source="s")
        d = e.to_dict()
        assert d["topic"] == "t"
        assert d["data"] == {"x": 1}
        assert d["source"] == "s"
        assert "id" in d
        assert "timestamp" in d

    def test_event_id_contains_topic(self):
        e = Event(topic="benchmark.started")
        assert "benchmark.started" in e.id

    def test_event_data_none_becomes_empty_dict(self):
        e = Event(topic="t", data=None)
        assert e.data == {}

    def test_event_timestamp_is_recent(self):
        before = time.time()
        e = Event(topic="t")
        after = time.time()
        assert before <= e.timestamp <= after


# ---------------------------------------------------------------------------
# Subscribe / unsubscribe
# ---------------------------------------------------------------------------

class TestSubscribeUnsubscribe:
    def test_subscribe_returns_unsubscribe(self, event_bus: EventBus):
        unsub = event_bus.subscribe("t", lambda e: None)
        assert callable(unsub)

    def test_unsubscribe_removes_callback(self, event_bus: EventBus):
        received: list[Event] = []
        unsub = event_bus.subscribe("t", received.append)
        unsub()
        event_bus.publish(Event(topic="t"))
        assert received == []

    def test_unsubscribe_idempotent(self, event_bus: EventBus):
        unsub = event_bus.subscribe("t", lambda e: None)
        unsub()
        unsub()  # second call should not raise

    def test_multiple_subscribers(self, event_bus: EventBus):
        a: list[Event] = []
        b: list[Event] = []
        event_bus.subscribe("t", a.append)
        event_bus.subscribe("t", b.append)
        event_bus.publish(Event(topic="t"))
        assert len(a) == 1
        assert len(b) == 1

    def test_topics_property(self, event_bus: EventBus):
        event_bus.subscribe("alpha", lambda e: None)
        event_bus.subscribe("beta", lambda e: None)
        assert set(event_bus.topics) == {"alpha", "beta"}

    def test_topics_empty_initially(self, event_bus: EventBus):
        assert event_bus.topics == []


# ---------------------------------------------------------------------------
# Publish
# ---------------------------------------------------------------------------

class TestPublish:
    def test_publish_notifies_matching(self, event_bus: EventBus):
        received: list[Event] = []
        event_bus.subscribe("foo", received.append)
        count = event_bus.publish(Event(topic="foo"))
        assert count == 1
        assert received[0].topic == "foo"

    def test_publish_no_matching_subscribers(self, event_bus: EventBus):
        event_bus.subscribe("other", lambda e: None)
        count = event_bus.publish(Event(topic="foo"))
        assert count == 0

    def test_publish_returns_notified_count(self, event_bus: EventBus):
        event_bus.subscribe("x", lambda e: None)
        event_bus.subscribe("x", lambda e: None)
        event_bus.subscribe("x", lambda e: None)
        assert event_bus.publish(Event(topic="x")) == 3

    def test_publish_passes_event_data(self, event_bus: EventBus):
        received: list[Event] = []
        event_bus.subscribe("d", received.append)
        event_bus.publish(Event(topic="d", data={"val": 42}))
        assert received[0].data == {"val": 42}

    def test_publish_different_topics_isolated(self, event_bus: EventBus):
        a: list[Event] = []
        b: list[Event] = []
        event_bus.subscribe("a", a.append)
        event_bus.subscribe("b", b.append)
        event_bus.publish(Event(topic="a"))
        assert len(a) == 1
        assert len(b) == 0


# ---------------------------------------------------------------------------
# Wildcard subscriber
# ---------------------------------------------------------------------------

class TestWildcard:
    def test_wildcard_receives_all_events(self, event_bus: EventBus):
        received: list[Event] = []
        event_bus.subscribe("*", received.append)
        event_bus.publish(Event(topic="foo"))
        event_bus.publish(Event(topic="bar"))
        assert len(received) == 2

    def test_wildcard_combined_with_specific(self, event_bus: EventBus):
        wild: list[Event] = []
        specific: list[Event] = []
        event_bus.subscribe("*", wild.append)
        event_bus.subscribe("foo", specific.append)
        event_bus.publish(Event(topic="foo"))
        assert len(wild) == 1
        assert len(specific) == 1

    def test_wildcard_counted_in_notified(self, event_bus: EventBus):
        event_bus.subscribe("*", lambda e: None)
        event_bus.subscribe("foo", lambda e: None)
        count = event_bus.publish(Event(topic="foo"))
        assert count == 2


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

class TestHistory:
    def test_history_records_events(self, event_bus: EventBus):
        event_bus.publish(Event(topic="a"))
        event_bus.publish(Event(topic="b"))
        history = event_bus.get_history()
        assert len(history) == 2

    def test_history_filter_by_topic(self, event_bus: EventBus):
        event_bus.publish(Event(topic="a"))
        event_bus.publish(Event(topic="b"))
        event_bus.publish(Event(topic="a"))
        history = event_bus.get_history(topic="a")
        assert len(history) == 2
        assert all(h["topic"] == "a" for h in history)

    def test_history_limit(self, event_bus: EventBus):
        for i in range(10):
            event_bus.publish(Event(topic="t", data={"i": i}))
        history = event_bus.get_history(limit=3)
        assert len(history) == 3
        # Should be the last 3
        assert history[0]["data"]["i"] == 7

    def test_history_max_cap(self, event_bus: EventBus):
        event_bus._max_history = 5
        for i in range(10):
            event_bus.publish(Event(topic="t", data={"i": i}))
        history = event_bus.get_history()
        assert len(history) == 5
        assert history[0]["data"]["i"] == 5

    def test_history_returns_dicts(self, event_bus: EventBus):
        event_bus.publish(Event(topic="t"))
        history = event_bus.get_history()
        assert isinstance(history[0], dict)
        assert "topic" in history[0]

    def test_history_empty_initially(self, event_bus: EventBus):
        assert event_bus.get_history() == []


# ---------------------------------------------------------------------------
# Subscriber error handling
# ---------------------------------------------------------------------------

class TestErrorHandling:
    def test_subscriber_exception_does_not_crash_bus(self, event_bus: EventBus):
        def bad(e: Event) -> None:
            raise ValueError("boom")

        good: list[Event] = []
        event_bus.subscribe("t", bad)
        event_bus.subscribe("t", good.append)
        count = event_bus.publish(Event(topic="t"))
        # bad subscriber didn't count; good one did
        assert len(good) == 1
        assert count == 1  # only the good one counted

    def test_subscriber_exception_logged(self, event_bus: EventBus, caplog):
        def bad(e: Event) -> None:
            raise RuntimeError("fail")

        event_bus.subscribe("t", bad)
        import logging
        with caplog.at_level(logging.ERROR):
            event_bus.publish(Event(topic="t"))
        assert "Event subscriber error" in caplog.text


# ---------------------------------------------------------------------------
# Clear
# ---------------------------------------------------------------------------

class TestClear:
    def test_clear_removes_subscribers(self, event_bus: EventBus):
        event_bus.subscribe("t", lambda e: None)
        event_bus.clear()
        assert event_bus.topics == []

    def test_clear_removes_history(self, event_bus: EventBus):
        event_bus.publish(Event(topic="t"))
        event_bus.clear()
        assert event_bus.get_history() == []

    def test_clear_then_publish(self, event_bus: EventBus):
        received: list[Event] = []
        event_bus.subscribe("t", received.append)
        event_bus.clear()
        event_bus.publish(Event(topic="t"))
        assert received == []


# ---------------------------------------------------------------------------
# Thread safety
# ---------------------------------------------------------------------------

class TestThreadSafety:
    def test_concurrent_publish(self, event_bus: EventBus):
        received: list[Event] = []
        lock = threading.Lock()

        def safe_append(e: Event) -> None:
            with lock:
                received.append(e)

        event_bus.subscribe("t", safe_append)

        threads = []
        for i in range(20):
            t = threading.Thread(
                target=event_bus.publish,
                args=(Event(topic="t", data={"i": i}),),
            )
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        assert len(received) == 20

    def test_concurrent_subscribe_and_publish(self, event_bus: EventBus):
        results: list[int] = []
        lock = threading.Lock()
        barrier = threading.Barrier(10)

        def worker(idx: int) -> None:
            barrier.wait()
            if idx % 2 == 0:
                event_bus.subscribe("t", lambda e: None)
            else:
                count = event_bus.publish(Event(topic="t"))
                with lock:
                    results.append(count)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Just ensure no crash / deadlock
        assert len(results) == 5


# ---------------------------------------------------------------------------
# Standard topic constants
# ---------------------------------------------------------------------------

class TestTopicConstants:
    def test_benchmark_started(self):
        assert TOPIC_BENCHMARK_STARTED == "benchmark.started"

    def test_benchmark_completed(self):
        assert TOPIC_BENCHMARK_COMPLETED == "benchmark.completed"

    def test_benchmark_failed(self):
        assert TOPIC_BENCHMARK_FAILED == "benchmark.failed"

    def test_ssh_failure(self):
        assert TOPIC_SSH_FAILURE == "ssh.failure"

    def test_alert_raised(self):
        assert TOPIC_ALERT_RAISED == "alert.raised"

    def test_alert_cleared(self):
        assert TOPIC_ALERT_CLEARED == "alert.cleared"

    def test_data_refreshed(self):
        assert TOPIC_DATA_REFRESHED == "data.refreshed"

    def test_health_check(self):
        assert TOPIC_HEALTH_CHECK == "health.check"


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

class TestGlobalBus:
    def test_global_bus_exists(self):
        assert isinstance(bus, EventBus)

    def test_subscriber_type_alias(self):
        # Subscriber is a callable type alias
        assert Subscriber is not None

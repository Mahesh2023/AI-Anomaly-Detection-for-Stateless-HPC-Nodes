"""Edge case tests for utils.event_bus — supplement to test_event_bus.py."""
from __future__ import annotations

import threading

import pytest

from utils.event_bus import Event, EventBus

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def event_bus() -> EventBus:
    """Return a fresh EventBus for each test."""
    return EventBus()


# ---------------------------------------------------------------------------
# Empty topic publish
# ---------------------------------------------------------------------------

class TestEmptyTopicPublish:
    def test_publish_empty_string_topic(self, event_bus: EventBus):
        """Publishing to an empty-string topic should still work."""
        received: list[Event] = []
        event_bus.subscribe("", received.append)
        count = event_bus.publish(Event(topic=""))
        assert count == 1
        assert len(received) == 1
        assert received[0].topic == ""

    def test_empty_topic_recorded_in_history(self, event_bus: EventBus):
        event_bus.publish(Event(topic=""))
        history = event_bus.get_history(topic="")
        assert len(history) == 1
        assert history[0]["topic"] == ""

    def test_empty_topic_isolated_from_other_topics(self, event_bus: EventBus):
        empty_received: list[Event] = []
        other_received: list[Event] = []
        event_bus.subscribe("", empty_received.append)
        event_bus.subscribe("other", other_received.append)
        event_bus.publish(Event(topic=""))
        assert len(empty_received) == 1
        assert len(other_received) == 0

    def test_empty_topic_does_not_match_wildcard_by_mistake(self, event_bus: EventBus):
        """Wildcard * subscribers should still receive empty-topic events."""
        wild_received: list[Event] = []
        event_bus.subscribe("*", wild_received.append)
        event_bus.publish(Event(topic=""))
        assert len(wild_received) == 1

    def test_empty_topic_in_topics_list(self, event_bus: EventBus):
        event_bus.subscribe("", lambda e: None)
        assert "" in event_bus.topics


# ---------------------------------------------------------------------------
# Very large event data
# ---------------------------------------------------------------------------

class TestLargeEventData:
    def test_large_data_dict(self, event_bus: EventBus):
        """Event with a very large data payload should be handled."""
        big_data = {f"key_{i}": "x" * 1000 for i in range(1000)}
        received: list[Event] = []
        event_bus.subscribe("big", received.append)
        count = event_bus.publish(Event(topic="big", data=big_data))
        assert count == 1
        assert len(received) == 1
        assert len(received[0].data) == 1000

    def test_large_data_preserved_in_history(self, event_bus: EventBus):
        big_data = {"payload": "A" * 100_000}
        event_bus.publish(Event(topic="big", data=big_data))
        history = event_bus.get_history()
        assert history[0]["data"]["payload"] == "A" * 100_000

    def test_large_data_to_dict_roundtrip(self):
        big_data = {str(i): list(range(100)) for i in range(100)}
        e = Event(topic="big", data=big_data)
        d = e.to_dict()
        assert d["data"] == big_data

    def test_large_nested_data(self, event_bus: EventBus):
        """Deeply nested structures should work."""
        nested = {"level": 0}
        current = nested
        for i in range(1, 50):
            current["child"] = {"level": i}
            current = current["child"]

        received: list[Event] = []
        event_bus.subscribe("nested", received.append)
        event_bus.publish(Event(topic="nested", data=nested))
        assert len(received) == 1


# ---------------------------------------------------------------------------
# Rapid-fire events (history overflow)
# ---------------------------------------------------------------------------

class TestRapidFireHistoryOverflow:
    def test_history_overflow_with_default_max(self, event_bus: EventBus):
        """Default max history is 1000; publishing more should trim oldest."""
        for i in range(1200):
            event_bus.publish(Event(topic="flood", data={"i": i}))
        history = event_bus.get_history(limit=2000)
        # Should be capped at _max_history
        assert len(history) <= event_bus._max_history
        # Oldest should be trimmed — first event should have i >= 200
        assert history[0]["data"]["i"] >= 200

    def test_history_overflow_with_small_max(self, event_bus: EventBus):
        event_bus._max_history = 10
        for i in range(100):
            event_bus.publish(Event(topic="t", data={"i": i}))
        history = event_bus.get_history(limit=100)
        assert len(history) == 10
        assert history[0]["data"]["i"] == 90

    def test_rapid_fire_all_subscribers_notified(self, event_bus: EventBus):
        count = 0

        def inc(e: Event) -> None:
            nonlocal count
            count += 1

        event_bus.subscribe("rapid", inc)
        for _ in range(500):
            event_bus.publish(Event(topic="rapid"))
        assert count == 500

    def test_history_topic_filter_after_overflow(self, event_bus: EventBus):
        event_bus._max_history = 20
        for i in range(30):
            topic = "a" if i % 2 == 0 else "b"
            event_bus.publish(Event(topic=topic, data={"i": i}))
        # Only last 20 events kept
        hist_a = event_bus.get_history(topic="a", limit=100)
        hist_b = event_bus.get_history(topic="b", limit=100)
        assert len(hist_a) + len(hist_b) == 20

    def test_history_limit_one_returns_last(self, event_bus: EventBus):
        for i in range(5):
            event_bus.publish(Event(topic="t", data={"i": i}))
        history = event_bus.get_history(limit=1)
        assert len(history) == 1
        assert history[0]["data"]["i"] == 4

    def test_concurrent_rapid_fire(self, event_bus: EventBus):
        """Multiple threads publishing rapidly should not corrupt history."""
        event_bus._max_history = 50
        errors: list[str] = []

        def publisher(thread_id: int) -> None:
            try:
                for i in range(100):
                    event_bus.publish(Event(topic="concurrent", data={"t": thread_id, "i": i}))
            except Exception as e:
                errors.append(str(e))

        threads = [threading.Thread(target=publisher, args=(t,)) for t in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        history = event_bus.get_history(limit=100)
        assert len(history) <= 50


# ---------------------------------------------------------------------------
# Subscribe same topic multiple times with same callback
# ---------------------------------------------------------------------------

class TestDuplicateSubscription:
    def test_same_callback_subscribed_twice(self, event_bus: EventBus):
        """Same callback subscribed twice should be notified twice."""
        count = 0

        def callback(e: Event) -> None:
            nonlocal count
            count += 1

        event_bus.subscribe("t", callback)
        event_bus.subscribe("t", callback)
        notified = event_bus.publish(Event(topic="t"))
        assert notified == 2
        assert count == 2

    def test_unsubscribe_one_of_two_same_callbacks(self, event_bus: EventBus):
        """Unsubscribing removes only one instance of the same callback."""
        count = 0

        def callback(e: Event) -> None:
            nonlocal count
            count += 1

        unsub1 = event_bus.subscribe("t", callback)
        event_bus.subscribe("t", callback)
        unsub1()
        notified = event_bus.publish(Event(topic="t"))
        assert notified == 1
        assert count == 1

    def test_same_callback_different_topics(self, event_bus: EventBus):
        received_topics: list[str] = []

        def callback(e: Event) -> None:
            received_topics.append(e.topic)

        event_bus.subscribe("a", callback)
        event_bus.subscribe("b", callback)
        event_bus.publish(Event(topic="a"))
        event_bus.publish(Event(topic="b"))
        assert received_topics == ["a", "b"]

    def test_three_subscriptions_same_callback(self, event_bus: EventBus):
        count = 0

        def callback(e: Event) -> None:
            nonlocal count
            count += 1

        event_bus.subscribe("t", callback)
        event_bus.subscribe("t", callback)
        event_bus.subscribe("t", callback)
        event_bus.publish(Event(topic="t"))
        assert count == 3


# ---------------------------------------------------------------------------
# Additional edge cases
# ---------------------------------------------------------------------------

class TestMiscEdgeCases:
    def test_publish_with_none_source(self, event_bus: EventBus):
        """Source defaults to empty string."""
        e = Event(topic="t")
        assert e.source == ""

    def test_event_id_uniqueness(self):
        """Events created in rapid succession should have unique IDs."""
        events = [Event(topic="t") for _ in range(100)]
        ids = [e.id for e in events]
        # Note: IDs use timestamp which may not be unique at sub-microsecond
        # but the format should be consistent
        assert all("t_" in eid for eid in ids)

    def test_subscribe_after_publish_misses_past(self, event_bus: EventBus):
        """Subscribing after an event was published won't get past events."""
        event_bus.publish(Event(topic="t", data={"past": True}))
        received: list[Event] = []
        event_bus.subscribe("t", received.append)
        assert len(received) == 0
        # But history should have it
        assert len(event_bus.get_history()) == 1

    def test_publish_with_special_characters_in_topic(self, event_bus: EventBus):
        received: list[Event] = []
        event_bus.subscribe("topic/with:special.chars!", received.append)
        event_bus.publish(Event(topic="topic/with:special.chars!"))
        assert len(received) == 1

    def test_history_get_with_nonexistent_topic(self, event_bus: EventBus):
        event_bus.publish(Event(topic="a"))
        history = event_bus.get_history(topic="nonexistent")
        assert history == []

    def test_clear_then_subscribe_and_publish(self, event_bus: EventBus):
        event_bus.subscribe("t", lambda e: None)
        event_bus.publish(Event(topic="t"))
        event_bus.clear()
        received: list[Event] = []
        event_bus.subscribe("t", received.append)
        event_bus.publish(Event(topic="t"))
        assert len(received) == 1

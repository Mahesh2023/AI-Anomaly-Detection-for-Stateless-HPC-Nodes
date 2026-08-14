"""Property-based tests for utility modules.

Tests mathematical invariants and state machine properties
of the core utility classes using randomized inputs.
"""
from __future__ import annotations

import random
import threading
import time

import pytest

from utils.circuit_breaker import CircuitBreaker, CircuitState
from utils.connection_pool import ConnectionPool
from utils.event_bus import Event, EventBus
from utils.metrics import Counter, Gauge, Histogram, MetricsRegistry
from utils.rate_limiter import RateLimiter, TokenBucket
from utils.task_queue import TaskQueue, TaskStatus

# ---------------------------------------------------------------------------
# Counter Properties
# ---------------------------------------------------------------------------

class TestCounterProperties:
    """Counter should always be monotonically non-decreasing."""

    def test_counter_monotonic(self):
        c = Counter("test")
        values = []
        for _ in range(100):
            c.inc(random.uniform(0.01, 10.0))
            values.append(c.value)
        assert values == sorted(values)

    def test_counter_sum_equals_total(self):
        c = Counter("test")
        increments = [random.uniform(0.01, 10.0) for _ in range(50)]
        for i in increments:
            c.inc(i)
        assert abs(c.value - sum(increments)) < 1e-6

    def test_counter_zero_increment_preserves_value(self):
        c = Counter("test")
        c.inc(5.0)
        before = c.value
        c.inc(0.0)
        assert c.value == before

    def test_counter_negative_raises(self):
        c = Counter("test")
        with pytest.raises(ValueError):
            c.inc(-1.0)

    def test_counter_reset_to_zero(self):
        c = Counter("test")
        for _ in range(random.randint(5, 20)):
            c.inc(random.uniform(0.1, 5.0))
        c.reset()
        assert c.value == 0.0

    def test_counter_many_small_increments(self):
        c = Counter("test")
        n = random.randint(100, 500)
        total = 0.0
        for _ in range(n):
            amt = random.uniform(0.001, 0.01)
            c.inc(amt)
            total += amt
        assert abs(c.value - total) < 1e-4

    def test_counter_concurrent_monotonic(self):
        """Counter value after concurrent increments should match total."""
        c = Counter("test")
        n_threads = 10
        n_per_thread = 100
        total_lock = threading.Lock()
        total_expected = [0.0]

        def worker():
            local_sum = 0.0
            for _ in range(n_per_thread):
                amt = random.uniform(0.01, 1.0)
                c.inc(amt)
                local_sum += amt
            with total_lock:
                total_expected[0] += local_sum

        threads = [threading.Thread(target=worker) for _ in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert abs(c.value - total_expected[0]) < 1e-4


# ---------------------------------------------------------------------------
# Gauge Properties
# ---------------------------------------------------------------------------

class TestGaugeProperties:
    """Gauge can go up and down; final value should match operations."""

    def test_gauge_set_is_idempotent(self):
        g = Gauge("test")
        val = random.uniform(-100, 100)
        g.set(val)
        g.set(val)
        assert g.value == val

    def test_gauge_inc_dec_cancels(self):
        g = Gauge("test")
        amt = random.uniform(0.1, 100.0)
        g.inc(amt)
        g.dec(amt)
        assert abs(g.value) < 1e-10

    def test_gauge_multiple_set_retains_last(self):
        g = Gauge("test")
        values = [random.uniform(-100, 100) for _ in range(20)]
        for v in values:
            g.set(v)
        assert g.value == values[-1]

    def test_gauge_reset(self):
        g = Gauge("test")
        g.set(random.uniform(1, 100))
        g.reset()
        assert g.value == 0.0


# ---------------------------------------------------------------------------
# Histogram Properties
# ---------------------------------------------------------------------------

class TestHistogramProperties:
    """Histogram invariants."""

    def test_histogram_count_matches_observations(self):
        h = Histogram("test")
        n = random.randint(10, 100)
        for _ in range(n):
            h.observe(random.uniform(0, 100))
        assert h.count == n

    def test_histogram_min_max_bounds(self):
        h = Histogram("test")
        values = [random.uniform(-100, 100) for _ in range(50)]
        for v in values:
            h.observe(v)
        snap = h.snapshot()
        assert snap["min"] == min(values)
        assert snap["max"] == max(values)

    def test_histogram_avg_is_mean(self):
        h = Histogram("test")
        values = [random.uniform(0, 100) for _ in range(50)]
        for v in values:
            h.observe(v)
        expected_avg = sum(values) / len(values)
        assert abs(h.avg - expected_avg) < 1e-6

    def test_histogram_sum_matches_observations(self):
        h = Histogram("test")
        values = [random.uniform(0, 100) for _ in range(30)]
        for v in values:
            h.observe(v)
        assert abs(h.sum - sum(values)) < 1e-6

    def test_histogram_single_observation(self):
        h = Histogram("test")
        val = random.uniform(-50, 50)
        h.observe(val)
        snap = h.snapshot()
        assert snap["count"] == 1
        assert snap["min"] == val
        assert snap["max"] == val
        # snapshot() rounds avg to 6 decimal places
        assert abs(snap["avg"] - val) < 1e-5

    def test_histogram_reset_clears_all(self):
        h = Histogram("test")
        for _ in range(random.randint(10, 50)):
            h.observe(random.uniform(0, 100))
        h.reset()
        assert h.count == 0
        assert h.sum == 0.0
        snap = h.snapshot()
        assert snap["min"] == 0.0
        assert snap["max"] == 0.0

    def test_histogram_bucket_counts_monotonic(self):
        """Each bucket count should be <= the next bucket count."""
        h = Histogram("test")
        for _ in range(100):
            h.observe(random.uniform(0, 15))
        snap = h.snapshot()
        counts = [snap["buckets"][b] for b in sorted(snap["buckets"].keys())]
        for i in range(len(counts) - 1):
            assert counts[i] <= counts[i + 1]


# ---------------------------------------------------------------------------
# MetricsRegistry Properties
# ---------------------------------------------------------------------------

class TestRegistryProperties:
    def test_same_name_returns_same_instance(self):
        reg = MetricsRegistry()
        c1 = reg.counter("test")
        c2 = reg.counter("test")
        assert c1 is c2

    def test_gauge_same_name_same_instance(self):
        reg = MetricsRegistry()
        g1 = reg.gauge("test")
        g2 = reg.gauge("test")
        assert g1 is g2

    def test_histogram_same_name_same_instance(self):
        reg = MetricsRegistry()
        h1 = reg.histogram("test")
        h2 = reg.histogram("test")
        assert h1 is h2

    def test_snapshot_includes_all_types(self):
        reg = MetricsRegistry()
        reg.counter("c")
        reg.gauge("g")
        reg.histogram("h")
        snap = reg.snapshot()
        assert "c" in snap["counters"]
        assert "g" in snap["gauges"]
        assert "h" in snap["histograms"]


# ---------------------------------------------------------------------------
# Circuit Breaker Properties
# ---------------------------------------------------------------------------

class TestCircuitBreakerProperties:
    """Circuit breaker state machine properties."""

    def test_enough_failures_always_opens(self):
        threshold = random.randint(1, 20)
        cb = CircuitBreaker("test", failure_threshold=threshold)
        for _ in range(threshold):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_success_after_half_open_always_closes(self):
        cb = CircuitBreaker("test", failure_threshold=1, recovery_timeout=0.01)
        cb.record_failure()
        assert cb.state == CircuitState.OPEN
        time.sleep(0.02)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED

    def test_failure_below_threshold_stays_closed(self):
        threshold = random.randint(3, 10)
        cb = CircuitBreaker("test", failure_threshold=threshold)
        for _ in range(threshold - 1):
            cb.record_failure()
        assert cb.state == CircuitState.CLOSED

    def test_reset_returns_to_closed(self):
        cb = CircuitBreaker("test", failure_threshold=1)
        cb.record_failure()
        assert cb.state == CircuitState.OPEN
        cb.reset()
        assert cb.state == CircuitState.CLOSED

    def test_failure_in_half_open_goes_back_to_open(self):
        cb = CircuitBreaker("test", failure_threshold=1, recovery_timeout=0.01)
        cb.record_failure()
        time.sleep(0.02)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_success_in_closed_decrements_failure_count(self):
        cb = CircuitBreaker("test", failure_threshold=5)
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        # Failure count should be 1 (decremented from 2)
        assert cb._failure_count == 1

    def test_allow_request_in_closed(self):
        cb = CircuitBreaker("test", failure_threshold=5)
        assert cb.allow_request() is True

    def test_allow_request_in_open(self):
        cb = CircuitBreaker("test", failure_threshold=1)
        cb.record_failure()
        assert cb.allow_request() is False

    def test_allow_request_in_half_open_limited(self):
        cb = CircuitBreaker("test", failure_threshold=1, recovery_timeout=0.01, half_open_max_calls=1)
        cb.record_failure()
        time.sleep(0.02)
        assert cb.state == CircuitState.HALF_OPEN
        # First call allowed
        assert cb.allow_request() is True
        # Second call denied
        assert cb.allow_request() is False


# ---------------------------------------------------------------------------
# Token Bucket Properties
# ---------------------------------------------------------------------------

class TestTokenBucketProperties:
    """Rate limiter token bucket properties."""

    def test_fresh_bucket_allows_capacity_requests(self):
        cap = random.randint(1, 50)
        tb = TokenBucket(rate=1.0, capacity=cap)
        successes = sum(1 for _ in range(cap) if tb.consume())
        assert successes == cap

    def test_empty_bucket_denies(self):
        tb = TokenBucket(rate=0.0, capacity=1)
        tb.consume()
        assert not tb.consume()

    def test_bucket_refills_over_time(self):
        tb = TokenBucket(rate=100.0, capacity=10)
        # Drain it
        for _ in range(10):
            tb.consume()
        assert not tb.consume()
        # Wait for refill
        time.sleep(0.15)
        assert tb.consume()

    def test_bucket_never_exceeds_capacity(self):
        cap = random.randint(1, 20)
        tb = TokenBucket(rate=1000.0, capacity=cap)
        time.sleep(0.1)  # Let it refill a lot
        assert tb.available <= cap

    def test_consume_more_than_one_token(self):
        tb = TokenBucket(rate=0.0, capacity=10)
        assert tb.consume(tokens=5) is True
        assert tb.consume(tokens=5) is True
        assert tb.consume(tokens=1) is False

    def test_consume_exact_capacity(self):
        cap = random.randint(1, 20)
        tb = TokenBucket(rate=0.0, capacity=cap)
        assert tb.consume(tokens=cap) is True
        assert tb.consume(tokens=1) is False

    def test_reset_restores_capacity(self):
        tb = TokenBucket(rate=0.0, capacity=10)
        for _ in range(10):
            tb.consume()
        tb.reset()
        assert tb.available == 10.0


# ---------------------------------------------------------------------------
# RateLimiter Properties
# ---------------------------------------------------------------------------

class TestRateLimiterProperties:
    def test_per_key_isolation(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        assert rl.allow("a") is True
        assert rl.allow("a") is False
        # Key b should be independent
        assert rl.allow("b") is True

    def test_reset_specific_key(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        rl.allow("a")
        rl.reset("a")
        assert rl.allow("a") is True

    def test_reset_all_keys(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        rl.allow("a")
        rl.allow("b")
        rl.reset()
        assert rl.allow("a") is True
        assert rl.allow("b") is True


# ---------------------------------------------------------------------------
# Event Bus Properties
# ---------------------------------------------------------------------------

class TestEventBusProperties:
    """Event bus delivery guarantees."""

    def test_all_subscribers_receive_event(self):
        bus = EventBus()
        received = []
        n = random.randint(2, 10)
        for i in range(n):
            bus.subscribe("test", lambda e, idx=i: received.append(idx))
        bus.publish(Event(topic="test"))
        assert len(received) == n
        assert set(received) == set(range(n))

    def test_publish_returns_correct_count(self):
        bus = EventBus()
        n = random.randint(1, 15)
        for _ in range(n):
            bus.subscribe("t", lambda e: None)
        count = bus.publish(Event(topic="t"))
        assert count == n

    def test_history_count_matches_publishes(self):
        bus = EventBus()
        n = random.randint(5, 30)
        for _ in range(n):
            bus.publish(Event(topic="t"))
        history = bus.get_history(limit=1000)
        assert len(history) == n

    def test_wildcard_always_receives(self):
        bus = EventBus()
        received: list[str] = []
        bus.subscribe("*", lambda e: received.append(e.topic))
        topics = [f"topic_{i}" for i in range(random.randint(3, 10))]
        for t in topics:
            bus.publish(Event(topic=t))
        assert received == topics

    def test_unsubscribe_prevents_delivery(self):
        bus = EventBus()
        received = []
        unsub = bus.subscribe("t", lambda e: received.append(1))
        unsub()
        bus.publish(Event(topic="t"))
        assert received == []


# ---------------------------------------------------------------------------
# Task Queue Properties
# ---------------------------------------------------------------------------

class TestTaskQueueProperties:
    def test_submit_always_returns_unique_ids(self):
        tq = TaskQueue(max_workers=4)
        ids = set()
        n = random.randint(10, 30)
        for i in range(n):
            tid = tq.submit(lambda: None, name=f"t_{i}")
            ids.add(tid)
        assert len(ids) == n
        time.sleep(0.5)

    def test_completed_task_has_result(self):
        tq = TaskQueue(max_workers=4)
        val = random.randint(1, 1000)
        tid = tq.submit(lambda v=val: v, name="ret")
        time.sleep(0.3)
        task = tq.get_task(tid)
        assert task.status == TaskStatus.COMPLETED
        assert task.result.result == val

    def test_all_tasks_eventually_complete_or_fail(self):
        tq = TaskQueue(max_workers=10)
        tids = []
        for i in range(10):
            if i % 3 == 0:
                tids.append(tq.submit(lambda: 1 / 0, name=f"fail_{i}"))
            else:
                tids.append(tq.submit(lambda: 42, name=f"ok_{i}"))
        time.sleep(1.0)
        for tid in tids:
            status = tq.get_status(tid)
            assert status in (TaskStatus.COMPLETED, TaskStatus.FAILED)


# ---------------------------------------------------------------------------
# Connection Pool Properties
# ---------------------------------------------------------------------------

class TestConnectionPoolProperties:
    def test_acquire_release_preserves_count(self):
        pool = ConnectionPool(max_size=10)
        n = random.randint(1, 10)
        conns = [pool.acquire(f"host-{i}") for i in range(n)]
        stats = pool.stats()
        assert stats["active"] == n
        for c in conns:
            c.release()
        stats = pool.stats()
        assert stats["active"] == 0

    def test_reuse_is_deterministic_for_same_host(self):
        pool = ConnectionPool(max_size=10)
        c1 = pool.acquire("host-a")
        c1.release()
        c2 = pool.acquire("host-a")
        assert c2 is c1
        c2.release()

    def test_total_created_plus_reused_equals_total_acquires(self):
        pool = ConnectionPool(max_size=10)
        n = random.randint(5, 20)
        for _ in range(n):
            c = pool.acquire("host-a")
            c.release()
        stats = pool.stats()
        assert stats["total_created"] + stats["total_reused"] == n

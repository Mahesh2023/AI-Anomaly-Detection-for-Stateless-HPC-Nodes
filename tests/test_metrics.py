"""Tests for utils.metrics — structured metrics collector.

Covers Counter, Gauge, Histogram, MetricsRegistry, thread safety,
and pre-defined application metrics.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import pytest

from utils.metrics import (
    Counter,
    Gauge,
    Histogram,
    MetricsRegistry,
    # Pre-defined metrics
    active_callbacks,
    api_errors_total,
    api_latency,
    api_requests_total,
    benchmark_failures_total,
    benchmark_runs_total,
    cache_hits,
    cache_misses,
    data_fetch_latency,
    registry,
    ssh_commands_total,
    ssh_failures_total,
    ssh_latency,
)

# ── Counter tests ────────────────────────────────────────────────────────


class TestCounter:
    """Tests for the Counter metric type."""

    def test_initial_value_is_zero(self):
        c = Counter("test_counter")
        assert c.value == 0.0

    def test_inc_default(self):
        c = Counter("test_counter")
        c.inc()
        assert c.value == 1.0

    def test_inc_custom_amount(self):
        c = Counter("test_counter")
        c.inc(5.0)
        assert c.value == 5.0

    def test_inc_multiple_times(self):
        c = Counter("test_counter")
        c.inc(1.0)
        c.inc(2.0)
        c.inc(3.0)
        assert c.value == 6.0

    def test_inc_negative_raises_value_error(self):
        c = Counter("test_counter")
        with pytest.raises(ValueError, match="Counter can only be incremented"):
            c.inc(-1.0)

    def test_inc_zero_is_allowed(self):
        c = Counter("test_counter")
        c.inc(0.0)
        assert c.value == 0.0

    def test_inc_fractional(self):
        c = Counter("test_counter")
        c.inc(0.5)
        c.inc(0.3)
        assert abs(c.value - 0.8) < 1e-9

    def test_reset(self):
        c = Counter("test_counter")
        c.inc(10.0)
        c.reset()
        assert c.value == 0.0

    def test_name_and_description(self):
        c = Counter("my_counter", "A description")
        assert c.name == "my_counter"
        assert c.description == "A description"

    def test_default_description_is_empty(self):
        c = Counter("my_counter")
        assert c.description == ""


# ── Gauge tests ──────────────────────────────────────────────────────────


class TestGauge:
    """Tests for the Gauge metric type."""

    def test_initial_value_is_zero(self):
        g = Gauge("test_gauge")
        assert g.value == 0.0

    def test_set(self):
        g = Gauge("test_gauge")
        g.set(42.0)
        assert g.value == 42.0

    def test_set_negative(self):
        g = Gauge("test_gauge")
        g.set(-10.0)
        assert g.value == -10.0

    def test_inc_default(self):
        g = Gauge("test_gauge")
        g.inc()
        assert g.value == 1.0

    def test_inc_custom(self):
        g = Gauge("test_gauge")
        g.inc(5.0)
        assert g.value == 5.0

    def test_dec_default(self):
        g = Gauge("test_gauge")
        g.set(10.0)
        g.dec()
        assert g.value == 9.0

    def test_dec_custom(self):
        g = Gauge("test_gauge")
        g.set(10.0)
        g.dec(3.0)
        assert g.value == 7.0

    def test_dec_goes_negative(self):
        g = Gauge("test_gauge")
        g.dec(5.0)
        assert g.value == -5.0

    def test_reset(self):
        g = Gauge("test_gauge")
        g.set(100.0)
        g.reset()
        assert g.value == 0.0

    def test_set_overrides_previous(self):
        g = Gauge("test_gauge")
        g.set(10.0)
        g.set(20.0)
        assert g.value == 20.0

    def test_name_and_description(self):
        g = Gauge("my_gauge", "Gauge description")
        assert g.name == "my_gauge"
        assert g.description == "Gauge description"

    def test_inc_then_dec(self):
        g = Gauge("test_gauge")
        g.inc(10.0)
        g.dec(3.0)
        assert g.value == 7.0


# ── Histogram tests ──────────────────────────────────────────────────────


class TestHistogram:
    """Tests for the Histogram metric type."""

    def test_initial_count_is_zero(self):
        h = Histogram("test_hist")
        assert h.count == 0

    def test_initial_sum_is_zero(self):
        h = Histogram("test_hist")
        assert h.sum == 0.0

    def test_initial_avg_is_zero(self):
        h = Histogram("test_hist")
        assert h.avg == 0.0

    def test_observe_single(self):
        h = Histogram("test_hist")
        h.observe(1.5)
        assert h.count == 1
        assert h.sum == 1.5
        assert h.avg == 1.5

    def test_observe_multiple(self):
        h = Histogram("test_hist")
        h.observe(1.0)
        h.observe(2.0)
        h.observe(3.0)
        assert h.count == 3
        assert h.sum == 6.0
        assert h.avg == 2.0

    def test_snapshot_empty(self):
        h = Histogram("test_hist")
        snap = h.snapshot()
        assert snap["name"] == "test_hist"
        assert snap["count"] == 0
        assert snap["sum"] == 0.0
        assert snap["avg"] == 0.0
        assert snap["min"] == 0.0
        assert snap["max"] == 0.0

    def test_snapshot_with_observations(self):
        h = Histogram("test_hist")
        h.observe(0.1)
        h.observe(0.5)
        h.observe(2.0)
        snap = h.snapshot()
        assert snap["count"] == 3
        assert snap["min"] == 0.1
        assert snap["max"] == 2.0
        assert snap["sum"] == round(2.6, 6)

    def test_snapshot_buckets(self):
        h = Histogram("test_hist")
        h.observe(0.003)  # fits in 0.005, 0.01, 0.025, ... and inf
        snap = h.snapshot()
        buckets = snap["buckets"]
        assert buckets[0.005] == 1
        assert buckets[0.01] == 1
        assert buckets[float("inf")] == 1

    def test_custom_buckets(self):
        custom = (1.0, 5.0, 10.0, float("inf"))
        h = Histogram("test_hist", buckets=custom)
        h.observe(3.0)
        snap = h.snapshot()
        assert snap["buckets"][1.0] == 0
        assert snap["buckets"][5.0] == 1
        assert snap["buckets"][10.0] == 1
        assert snap["buckets"][float("inf")] == 1

    def test_observation_above_all_finite_buckets(self):
        h = Histogram("test_hist", buckets=(1.0, 5.0, float("inf")))
        h.observe(100.0)
        snap = h.snapshot()
        assert snap["buckets"][1.0] == 0
        assert snap["buckets"][5.0] == 0
        assert snap["buckets"][float("inf")] == 1

    def test_reset(self):
        h = Histogram("test_hist")
        h.observe(1.0)
        h.observe(2.0)
        h.reset()
        assert h.count == 0
        assert h.sum == 0.0
        assert h.avg == 0.0
        snap = h.snapshot()
        assert snap["min"] == 0.0
        assert snap["max"] == 0.0
        assert all(v == 0 for v in snap["buckets"].values())

    def test_min_max_tracking(self):
        h = Histogram("test_hist")
        h.observe(5.0)
        h.observe(1.0)
        h.observe(10.0)
        snap = h.snapshot()
        assert snap["min"] == 1.0
        assert snap["max"] == 10.0

    def test_name_and_description(self):
        h = Histogram("my_hist", "Histogram description")
        assert h.name == "my_hist"
        assert h.description == "Histogram description"

    def test_default_buckets(self):
        h = Histogram("test_hist")
        assert h._buckets == Histogram.DEFAULT_BUCKETS

    def test_observe_zero(self):
        h = Histogram("test_hist")
        h.observe(0.0)
        assert h.count == 1
        assert h.sum == 0.0
        snap = h.snapshot()
        assert snap["min"] == 0.0
        assert snap["max"] == 0.0

    def test_observe_negative(self):
        h = Histogram("test_hist")
        h.observe(-1.0)
        assert h.count == 1
        snap = h.snapshot()
        assert snap["min"] == -1.0


# ── MetricsRegistry tests ───────────────────────────────────────────────


class TestMetricsRegistry:
    """Tests for the MetricsRegistry."""

    def test_create_counter(self):
        reg = MetricsRegistry()
        c = reg.counter("test_c", "desc")
        assert isinstance(c, Counter)
        assert c.name == "test_c"

    def test_create_gauge(self):
        reg = MetricsRegistry()
        g = reg.gauge("test_g", "desc")
        assert isinstance(g, Gauge)
        assert g.name == "test_g"

    def test_create_histogram(self):
        reg = MetricsRegistry()
        h = reg.histogram("test_h", "desc")
        assert isinstance(h, Histogram)
        assert h.name == "test_h"

    def test_idempotent_counter_creation(self):
        reg = MetricsRegistry()
        c1 = reg.counter("test_c")
        c2 = reg.counter("test_c")
        assert c1 is c2

    def test_idempotent_gauge_creation(self):
        reg = MetricsRegistry()
        g1 = reg.gauge("test_g")
        g2 = reg.gauge("test_g")
        assert g1 is g2

    def test_idempotent_histogram_creation(self):
        reg = MetricsRegistry()
        h1 = reg.histogram("test_h")
        h2 = reg.histogram("test_h")
        assert h1 is h2

    def test_snapshot_empty(self):
        reg = MetricsRegistry()
        snap = reg.snapshot()
        assert snap == {"counters": {}, "gauges": {}, "histograms": {}}

    def test_snapshot_with_metrics(self):
        reg = MetricsRegistry()
        c = reg.counter("requests")
        g = reg.gauge("active")
        h = reg.histogram("latency")
        c.inc(5)
        g.set(3)
        h.observe(0.1)
        snap = reg.snapshot()
        assert snap["counters"]["requests"] == 5.0
        assert snap["gauges"]["active"] == 3.0
        assert snap["histograms"]["latency"]["count"] == 1

    def test_reset_all(self):
        reg = MetricsRegistry()
        c = reg.counter("c")
        g = reg.gauge("g")
        h = reg.histogram("h")
        c.inc(10)
        g.set(20)
        h.observe(1.0)
        reg.reset_all()
        assert c.value == 0.0
        assert g.value == 0.0
        assert h.count == 0

    def test_snapshot_multiple_counters(self):
        reg = MetricsRegistry()
        c1 = reg.counter("a")
        c2 = reg.counter("b")
        c1.inc(1)
        c2.inc(2)
        snap = reg.snapshot()
        assert snap["counters"] == {"a": 1.0, "b": 2.0}

    def test_registry_histogram_with_custom_buckets(self):
        reg = MetricsRegistry()
        h = reg.histogram("custom_h", buckets=(1.0, 5.0, float("inf")))
        h.observe(3.0)
        snap = h.snapshot()
        assert snap["buckets"][1.0] == 0
        assert snap["buckets"][5.0] == 1


# ── Thread safety tests ─────────────────────────────────────────────────


class TestThreadSafety:
    """Tests for thread-safe operation of metrics."""

    def test_concurrent_counter_increments(self):
        c = Counter("concurrent_counter")
        num_threads = 10
        increments_per_thread = 1000

        def worker():
            for _ in range(increments_per_thread):
                c.inc()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert c.value == num_threads * increments_per_thread

    def test_concurrent_gauge_operations(self):
        g = Gauge("concurrent_gauge")
        num_threads = 10
        ops_per_thread = 1000

        def worker():
            for _ in range(ops_per_thread):
                g.inc()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert g.value == num_threads * ops_per_thread

    def test_concurrent_histogram_observations(self):
        h = Histogram("concurrent_hist")
        num_threads = 10
        obs_per_thread = 1000

        def worker():
            for i in range(obs_per_thread):
                h.observe(float(i) / 1000)

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert h.count == num_threads * obs_per_thread

    def test_concurrent_registry_access(self):
        reg = MetricsRegistry()
        num_threads = 10

        def worker(tid):
            c = reg.counter("shared_counter")
            c.inc()

        with ThreadPoolExecutor(max_workers=num_threads) as pool:
            futures = [pool.submit(worker, i) for i in range(num_threads)]
            for f in as_completed(futures):
                f.result()

        c = reg.counter("shared_counter")
        assert c.value == num_threads

    def test_concurrent_counter_and_read(self):
        """Ensure reading value while incrementing doesn't corrupt data."""
        c = Counter("rw_counter")
        stop_event = threading.Event()
        read_values = []

        def writer():
            for _ in range(5000):
                c.inc()

        def reader():
            while not stop_event.is_set():
                v = c.value
                read_values.append(v)

        t_write = threading.Thread(target=writer)
        t_read = threading.Thread(target=reader)
        t_read.start()
        t_write.start()
        t_write.join()
        stop_event.set()
        t_read.join()

        # Final value must be correct
        assert c.value == 5000
        # All read values must be monotonically non-decreasing
        for i in range(1, len(read_values)):
            assert read_values[i] >= read_values[i - 1]


# ── Pre-defined metrics tests ───────────────────────────────────────────


class TestPreDefinedMetrics:
    """Tests for pre-defined application metrics."""

    def test_ssh_commands_total_exists(self):
        assert isinstance(ssh_commands_total, Counter)
        assert ssh_commands_total.name == "ssh_commands_total"

    def test_ssh_failures_total_exists(self):
        assert isinstance(ssh_failures_total, Counter)
        assert ssh_failures_total.name == "ssh_failures_total"

    def test_ssh_latency_exists(self):
        assert isinstance(ssh_latency, Histogram)
        assert ssh_latency.name == "ssh_latency_seconds"

    def test_api_requests_total_exists(self):
        assert isinstance(api_requests_total, Counter)
        assert api_requests_total.name == "api_requests_total"

    def test_api_errors_total_exists(self):
        assert isinstance(api_errors_total, Counter)
        assert api_errors_total.name == "api_errors_total"

    def test_api_latency_exists(self):
        assert isinstance(api_latency, Histogram)
        assert api_latency.name == "api_latency_seconds"

    def test_benchmark_runs_total_exists(self):
        assert isinstance(benchmark_runs_total, Counter)
        assert benchmark_runs_total.name == "benchmark_runs_total"

    def test_benchmark_failures_total_exists(self):
        assert isinstance(benchmark_failures_total, Counter)
        assert benchmark_failures_total.name == "benchmark_failures_total"

    def test_data_fetch_latency_exists(self):
        assert isinstance(data_fetch_latency, Histogram)
        assert data_fetch_latency.name == "data_fetch_latency_seconds"

    def test_active_callbacks_exists(self):
        assert isinstance(active_callbacks, Gauge)
        assert active_callbacks.name == "active_callbacks"

    def test_cache_hits_exists(self):
        assert isinstance(cache_hits, Counter)
        assert cache_hits.name == "cache_hits_total"

    def test_cache_misses_exists(self):
        assert isinstance(cache_misses, Counter)
        assert cache_misses.name == "cache_misses_total"

    def test_global_registry_contains_all_counters(self):
        snap = registry.snapshot()
        expected_counters = {
            "ssh_commands_total",
            "ssh_failures_total",
            "api_requests_total",
            "api_errors_total",
            "benchmark_runs_total",
            "benchmark_failures_total",
            "cache_hits_total",
            "cache_misses_total",
        }
        assert expected_counters.issubset(set(snap["counters"].keys()))

    def test_global_registry_contains_all_gauges(self):
        snap = registry.snapshot()
        assert "active_callbacks" in snap["gauges"]

    def test_global_registry_contains_all_histograms(self):
        snap = registry.snapshot()
        expected_histograms = {
            "ssh_latency_seconds",
            "api_latency_seconds",
            "data_fetch_latency_seconds",
        }
        assert expected_histograms.issubset(set(snap["histograms"].keys()))

    def test_registry_is_metrics_registry_instance(self):
        assert isinstance(registry, MetricsRegistry)

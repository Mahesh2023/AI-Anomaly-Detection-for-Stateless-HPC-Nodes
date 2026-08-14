"""Tests for enhanced data/cache.py — statistics, cache_info(), and metrics integration.

Covers hit/miss/eviction tracking, the CacheInfo named tuple, reset_stats(),
integration with utils.metrics counters, and thread safety of the stats layer.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.cache import CacheInfo, cache_info, cached, clear_all, reset_stats

# ── Helpers ──────────────────────────────────────────────────────────────


def _clean_slate():
    """Reset cache state and stats for a clean test."""
    clear_all()
    reset_stats()


# ── cache_info() basics ─────────────────────────────────────────────────


class TestCacheInfoBasics:
    """Verify cache_info returns correct statistics."""

    def test_cache_info_returns_named_tuple(self):
        _clean_slate()
        info = cache_info()
        assert isinstance(info, CacheInfo)

    def test_initial_stats_are_zero(self):
        _clean_slate()
        info = cache_info()
        assert info.hits == 0
        assert info.misses == 0
        assert info.evictions == 0
        assert info.current_size == 0

    def test_single_miss_then_hit(self):
        _clean_slate()

        @cached("ci_test_1", ttl_seconds=60)
        def fn():
            return 42

        fn()  # miss
        fn()  # hit

        info = cache_info()
        assert info.misses == 1
        assert info.hits == 1

    def test_current_size_tracks_entries(self):
        _clean_slate()

        @cached("ci_size_a", ttl_seconds=60)
        def a():
            return "a"

        @cached("ci_size_b", ttl_seconds=60)
        def b():
            return "b"

        a()
        b()
        info = cache_info()
        assert info.current_size == 2

    def test_clear_all_reduces_size(self):
        _clean_slate()

        @cached("ci_clear", ttl_seconds=60)
        def fn():
            return 1

        fn()
        clear_all()
        info = cache_info()
        assert info.current_size == 0


# ── Hit / miss tracking ─────────────────────────────────────────────────


class TestHitMissTracking:
    """Ensure hits and misses are counted accurately."""

    def test_multiple_hits(self):
        _clean_slate()

        @cached("hm_multi", ttl_seconds=60)
        def fn():
            return "data"

        fn()  # miss
        fn()  # hit
        fn()  # hit
        fn()  # hit

        info = cache_info()
        assert info.misses == 1
        assert info.hits == 3

    def test_independent_keys_tracked(self):
        _clean_slate()

        @cached("hm_a", ttl_seconds=60)
        def a():
            return "a"

        @cached("hm_b", ttl_seconds=60)
        def b():
            return "b"

        a()  # miss
        b()  # miss
        a()  # hit
        b()  # hit

        info = cache_info()
        assert info.misses == 2
        assert info.hits == 2


# ── Eviction tracking ───────────────────────────────────────────────────


class TestEvictionTracking:
    """TTL expiry-based evictions are counted."""

    def test_eviction_on_ttl_expiry(self):
        _clean_slate()

        @cached("ev_test", ttl_seconds=0.05)
        def fn():
            return "val"

        fn()  # miss — populates cache
        time.sleep(0.1)  # TTL expires
        fn()  # miss + eviction of stale entry

        info = cache_info()
        assert info.evictions == 1
        assert info.misses == 2

    def test_no_eviction_within_ttl(self):
        _clean_slate()

        @cached("ev_no", ttl_seconds=60)
        def fn():
            return "val"

        fn()
        fn()

        info = cache_info()
        assert info.evictions == 0


# ── reset_stats() ────────────────────────────────────────────────────────


class TestResetStats:
    """reset_stats() zeroes counters without touching cache data."""

    def test_reset_clears_counters(self):
        _clean_slate()

        @cached("rs_test", ttl_seconds=60)
        def fn():
            return 1

        fn()  # miss
        fn()  # hit
        reset_stats()

        info = cache_info()
        assert info.hits == 0
        assert info.misses == 0
        assert info.evictions == 0

    def test_reset_preserves_cache_data(self):
        _clean_slate()

        call_count = 0

        @cached("rs_preserve", ttl_seconds=60)
        def fn():
            nonlocal call_count
            call_count += 1
            return call_count

        fn()  # miss, call_count=1
        reset_stats()
        result = fn()  # should still be cached → hit

        assert result == 1  # still cached
        assert call_count == 1  # function not called again


# ── Metrics integration ──────────────────────────────────────────────────


class TestMetricsIntegration:
    """Cache stats feed into utils.metrics counters."""

    def test_metrics_cache_hits_incremented(self):
        _clean_slate()
        from utils.metrics import cache_hits

        before = cache_hits.value

        @cached("mi_hits", ttl_seconds=60)
        def fn():
            return "x"

        fn()  # miss
        fn()  # hit

        assert cache_hits.value >= before + 1

    def test_metrics_cache_misses_incremented(self):
        _clean_slate()
        from utils.metrics import cache_misses

        before = cache_misses.value

        @cached("mi_misses", ttl_seconds=60)
        def fn():
            return "x"

        fn()  # miss

        assert cache_misses.value >= before + 1

    def test_metrics_and_local_stats_consistent(self):
        """Both local stats and global metrics should reflect operations."""
        _clean_slate()
        from utils.metrics import cache_hits, cache_misses

        h_before = cache_hits.value
        m_before = cache_misses.value

        @cached("mi_consist", ttl_seconds=60)
        def fn():
            return "y"

        fn()  # miss
        fn()  # hit
        fn()  # hit

        info = cache_info()
        assert info.hits == 2
        assert info.misses == 1
        assert cache_hits.value >= h_before + 2
        assert cache_misses.value >= m_before + 1


# ── Thread safety of stats ──────────────────────────────────────────────


class TestStatsConcurrency:
    """Stats counters are thread-safe."""

    def test_concurrent_cache_operations(self):
        _clean_slate()
        counter = {"calls": 0}
        counter_lock = threading.Lock()

        @cached("conc_test", ttl_seconds=0.01)
        def fn():
            with counter_lock:
                counter["calls"] += 1
            return counter["calls"]

        def worker():
            for _ in range(50):
                fn()
                time.sleep(0.005)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        info = cache_info()
        # Total operations = hits + misses
        assert info.hits + info.misses == 250  # 5 threads × 50 iterations


# ── CacheInfo named tuple ───────────────────────────────────────────────


class TestCacheInfoNamedTuple:
    """Verify CacheInfo behaves like a proper named tuple."""

    def test_fields(self):
        assert CacheInfo._fields == ("hits", "misses", "evictions", "current_size")

    def test_indexable(self):
        info = CacheInfo(hits=1, misses=2, evictions=3, current_size=4)
        assert info[0] == 1
        assert info[1] == 2
        assert info[2] == 3
        assert info[3] == 4

    def test_attribute_access(self):
        info = CacheInfo(hits=10, misses=20, evictions=5, current_size=3)
        assert info.hits == 10
        assert info.misses == 20
        assert info.evictions == 5
        assert info.current_size == 3

"""Tests for utils.connection_pool — thread-safe SSH connection pool.

Covers acquire/release cycles, connection reuse, host isolation, TTL expiry,
statistics tracking, thread safety, and pool-wide cleanup.
"""
from __future__ import annotations

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.connection_pool import ConnectionPool, PooledConnection

# ── Helpers ──────────────────────────────────────────────────────────────


def _fresh_pool(**kwargs) -> ConnectionPool:
    """Create a brand-new pool with optional overrides."""
    return ConnectionPool(**kwargs)


# ── Acquire / Release basics ─────────────────────────────────────────────


class TestAcquireRelease:
    """Basic acquire and release lifecycle."""

    def test_acquire_returns_pooled_connection(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        assert isinstance(conn, PooledConnection)
        conn.release()

    def test_acquired_connection_has_correct_host(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        assert conn.host == "host-a"
        conn.release()

    def test_acquired_connection_is_marked_in_use(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        assert conn._in_use is True
        conn.release()

    def test_release_marks_connection_not_in_use(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        conn.release()
        assert conn._in_use is False

    def test_acquire_updates_last_used(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        assert conn.last_used <= time.monotonic()
        conn.release()

    def test_release_updates_last_used(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        before = conn.last_used
        time.sleep(0.01)
        conn.release()
        assert conn.last_used >= before


# ── Connection reuse ─────────────────────────────────────────────────────


class TestConnectionReuse:
    """Verify that releasing a connection allows reuse on next acquire."""

    def test_same_host_reuses_connection(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        c2 = pool.acquire("host-a")
        assert c2 is c1
        c2.release()

    def test_reuse_increments_total_reused(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        _ = pool.acquire("host-a")
        stats = pool.stats()
        assert stats["total_reused"] == 1

    def test_no_reuse_when_no_idle(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c2 = pool.acquire("host-a")
        # Both are new — no reuse
        assert c1 is not c2
        stats = pool.stats()
        assert stats["total_reused"] == 0
        c1.release()
        c2.release()

    def test_reuse_fifo_order(self):
        """Most recently returned connection is reused first (LIFO stack)."""
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        c2 = pool.acquire("host-a")
        assert c2 is c1  # LIFO — last returned, first reused
        c2.release()


# ── Host isolation ───────────────────────────────────────────────────────


class TestHostIsolation:
    """Connections for different hosts are isolated."""

    def test_different_hosts_get_different_connections(self):
        pool = _fresh_pool()
        ca = pool.acquire("host-a")
        ca.release()
        cb = pool.acquire("host-b")
        assert ca is not cb
        cb.release()

    def test_hosts_listed_separately_in_stats(self):
        pool = _fresh_pool()
        ca = pool.acquire("host-a")
        cb = pool.acquire("host-b")
        ca.release()
        cb.release()
        stats = pool.stats()
        assert "host-a" in stats["hosts"]
        assert "host-b" in stats["hosts"]

    def test_release_to_correct_host_bucket(self):
        pool = _fresh_pool()
        ca = pool.acquire("host-a")
        cb = pool.acquire("host-b")
        ca.release()
        cb.release()
        # Acquiring host-a should get ca back, not cb
        c = pool.acquire("host-a")
        assert c is ca
        c.release()


# ── Max idle time ────────────────────────────────────────────────────────


class TestMaxIdleTime:
    """Idle connections beyond max_idle_time are discarded."""

    def test_expired_idle_connection_is_discarded(self):
        pool = _fresh_pool(max_idle_time=0.05)
        c1 = pool.acquire("host-a")
        c1.release()
        time.sleep(0.1)  # Exceed idle time
        c2 = pool.acquire("host-a")
        assert c2 is not c1  # Old connection discarded
        c2.release()

    def test_fresh_idle_connection_is_reused(self):
        pool = _fresh_pool(max_idle_time=10.0)
        c1 = pool.acquire("host-a")
        c1.release()
        c2 = pool.acquire("host-a")
        assert c2 is c1
        c2.release()


# ── Max lifetime ─────────────────────────────────────────────────────────


class TestMaxLifetime:
    """Connections beyond max_lifetime are discarded."""

    def test_old_connection_is_discarded_on_acquire(self):
        pool = _fresh_pool(max_lifetime=0.05)
        c1 = pool.acquire("host-a")
        c1.release()
        time.sleep(0.1)  # Exceed lifetime
        c2 = pool.acquire("host-a")
        assert c2 is not c1
        c2.release()

    def test_old_connection_not_returned_to_pool(self):
        pool = _fresh_pool(max_lifetime=0.05)
        c1 = pool.acquire("host-a")
        time.sleep(0.1)  # Exceed lifetime while in use
        c1.release()
        stats = pool.stats()
        # Old connection should NOT be pooled
        assert stats["idle"] == 0

    def test_young_connection_returned_to_pool(self):
        pool = _fresh_pool(max_lifetime=10.0)
        c1 = pool.acquire("host-a")
        c1.release()
        stats = pool.stats()
        assert stats["idle"] == 1


# ── Stats tracking ───────────────────────────────────────────────────────


class TestStats:
    """Verify statistics counters are accurate."""

    def test_initial_stats(self):
        pool = _fresh_pool()
        stats = pool.stats()
        assert stats["active"] == 0
        assert stats["idle"] == 0
        assert stats["total_created"] == 0
        assert stats["total_reused"] == 0
        assert stats["hosts"] == []

    def test_active_count_on_acquire(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        stats = pool.stats()
        assert stats["active"] == 1
        c1.release()

    def test_active_count_after_release(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        stats = pool.stats()
        assert stats["active"] == 0

    def test_total_created_increments(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c2 = pool.acquire("host-b")
        stats = pool.stats()
        assert stats["total_created"] == 2
        c1.release()
        c2.release()

    def test_idle_count(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c2 = pool.acquire("host-a")
        c1.release()
        c2.release()
        stats = pool.stats()
        assert stats["idle"] == 2

    def test_reuse_counter(self):
        pool = _fresh_pool()
        for _ in range(5):
            c = pool.acquire("host-a")
            c.release()
        stats = pool.stats()
        assert stats["total_created"] == 1
        assert stats["total_reused"] == 4

    def test_multiple_hosts_stats(self):
        pool = _fresh_pool()
        hosts = ["host-a", "host-b", "host-c"]
        conns = [pool.acquire(h) for h in hosts]
        stats = pool.stats()
        assert stats["active"] == 3
        assert stats["total_created"] == 3
        for c in conns:
            c.release()


# ── Thread safety ────────────────────────────────────────────────────────


class TestThreadSafety:
    """Concurrent access should not corrupt state."""

    def test_concurrent_acquire_release(self):
        pool = _fresh_pool(max_size=50)
        num_threads = 20
        iterations = 100

        def worker():
            for _ in range(iterations):
                conn = pool.acquire("host-shared")
                time.sleep(0.0001)
                conn.release()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        stats = pool.stats()
        assert stats["active"] == 0
        total_ops = num_threads * iterations
        assert stats["total_created"] + stats["total_reused"] == total_ops

    def test_concurrent_different_hosts(self):
        pool = _fresh_pool(max_size=50)
        num_threads = 10

        def worker(host: str):
            for _ in range(50):
                conn = pool.acquire(host)
                conn.release()

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(worker, f"host-{i}") for i in range(num_threads)]
            for f in as_completed(futures):
                f.result()

        stats = pool.stats()
        assert stats["active"] == 0
        assert len(stats["hosts"]) == num_threads

    def test_concurrent_stats_reads(self):
        """Stats reads during acquire/release should not raise."""
        pool = _fresh_pool()
        stop = threading.Event()
        errors: list[Exception] = []

        def mutator():
            for _ in range(200):
                c = pool.acquire("host-a")
                c.release()

        def reader():
            while not stop.is_set():
                try:
                    pool.stats()
                except Exception as e:
                    errors.append(e)

        t_mut = threading.Thread(target=mutator)
        t_read = threading.Thread(target=reader)
        t_read.start()
        t_mut.start()
        t_mut.join()
        stop.set()
        t_read.join()

        assert not errors


# ── close_all ────────────────────────────────────────────────────────────


class TestCloseAll:
    """Pool-wide cleanup."""

    def test_close_all_clears_idle(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        pool.close_all()
        stats = pool.stats()
        assert stats["idle"] == 0

    def test_close_all_resets_active(self):
        pool = _fresh_pool()
        pool.close_all()
        stats = pool.stats()
        assert stats["active"] == 0

    def test_close_all_clears_hosts(self):
        pool = _fresh_pool()
        c = pool.acquire("host-a")
        c.release()
        pool.close_all()
        stats = pool.stats()
        assert stats["hosts"] == []

    def test_acquire_after_close_all_creates_new(self):
        pool = _fresh_pool()
        c1 = pool.acquire("host-a")
        c1.release()
        pool.close_all()
        c2 = pool.acquire("host-a")
        assert c2 is not c1
        c2.release()


# ── PooledConnection properties ──────────────────────────────────────────


class TestPooledConnectionProperties:
    """Test age and idle_time properties."""

    def test_age_increases(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        time.sleep(0.05)
        assert conn.age >= 0.04
        conn.release()

    def test_idle_time_after_release(self):
        pool = _fresh_pool()
        conn = pool.acquire("host-a")
        conn.release()
        time.sleep(0.05)
        assert conn.idle_time >= 0.04

    def test_created_at_set_on_init(self):
        pool = _fresh_pool()
        before = time.monotonic()
        conn = pool.acquire("host-a")
        after = time.monotonic()
        assert before <= conn.created_at <= after
        conn.release()


# ── Max pool size ────────────────────────────────────────────────────────


class TestMaxPoolSize:
    """Pool should not store more idle connections than max_size per host."""

    def test_excess_connections_not_pooled(self):
        pool = _fresh_pool(max_size=2)
        conns = [pool.acquire("host-a") for _ in range(5)]
        for c in conns:
            c.release()
        stats = pool.stats()
        # Only max_size connections should be idle
        assert stats["idle"] <= 2


# ── Global pool ──────────────────────────────────────────────────────────


class TestGlobalPool:
    """Test the module-level global pool."""

    def test_global_pool_exists(self):
        from utils.connection_pool import pool
        assert isinstance(pool, ConnectionPool)

    def test_global_pool_default_settings(self):
        from utils.connection_pool import pool
        assert pool.max_size == 10
        assert pool.max_idle_time == 300.0
        assert pool.max_lifetime == 3600.0

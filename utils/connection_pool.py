"""Connection pool for SSH sessions.

Inspired by database connection pools (HikariCP, pgbouncer).
Reuses SSH connections to reduce connection overhead.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)


class PooledConnection:
    """A pooled connection wrapper."""

    def __init__(self, host: str, pool: ConnectionPool) -> None:
        self.host = host
        self._pool = pool
        self.created_at = time.monotonic()
        self.last_used = time.monotonic()
        self._in_use = False

    @property
    def age(self) -> float:
        return time.monotonic() - self.created_at

    @property
    def idle_time(self) -> float:
        return time.monotonic() - self.last_used

    def release(self) -> None:
        """Return this connection to the pool."""
        self._in_use = False
        self.last_used = time.monotonic()
        self._pool._return(self)


class ConnectionPool:
    """Thread-safe connection pool."""

    def __init__(
        self,
        max_size: int = 10,
        max_idle_time: float = 300.0,
        max_lifetime: float = 3600.0,
    ) -> None:
        self.max_size = max_size
        self.max_idle_time = max_idle_time
        self.max_lifetime = max_lifetime
        self._pool: dict[str, list[PooledConnection]] = {}
        self._active_count = 0
        self._lock = threading.Lock()
        self._total_created = 0
        self._total_reused = 0

    def acquire(self, host: str) -> PooledConnection:
        """Get a connection from the pool (or create a new one)."""
        with self._lock:
            # Try to reuse an idle connection
            if host in self._pool:
                while self._pool[host]:
                    conn = self._pool[host].pop()
                    if conn.age < self.max_lifetime and conn.idle_time < self.max_idle_time:
                        conn._in_use = True
                        conn.last_used = time.monotonic()
                        self._active_count += 1
                        self._total_reused += 1
                        return conn
                    # Connection too old, discard

            # Create new connection
            conn = PooledConnection(host=host, pool=self)
            conn._in_use = True
            self._active_count += 1
            self._total_created += 1
            return conn

    def _return(self, conn: PooledConnection) -> None:
        """Return a connection to the pool."""
        with self._lock:
            self._active_count -= 1
            if conn.age < self.max_lifetime:
                if conn.host not in self._pool:
                    self._pool[conn.host] = []
                if len(self._pool[conn.host]) < self.max_size:
                    self._pool[conn.host].append(conn)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            idle = sum(len(conns) for conns in self._pool.values())
            return {
                "active": self._active_count,
                "idle": idle,
                "total_created": self._total_created,
                "total_reused": self._total_reused,
                "hosts": list(self._pool.keys()),
            }

    def close_all(self) -> None:
        with self._lock:
            self._pool.clear()
            self._active_count = 0


# Global pool
pool = ConnectionPool()

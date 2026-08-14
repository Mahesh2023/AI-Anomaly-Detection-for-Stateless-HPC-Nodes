"""Comprehensive tests for utils.circuit_breaker module.

30+ tests covering:
- CircuitBreaker state machine (CLOSED→OPEN→HALF_OPEN→CLOSED)
- Thread safety (concurrent success/failure recording)
- Recovery timeout behaviour
- get_circuit() registry (create, reuse, reset_all)
- CircuitOpenError exception
- allow_request() in each state
"""
from __future__ import annotations

import threading
import time
from unittest.mock import patch

import pytest

from utils.circuit_breaker import (
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    get_circuit,
    reset_all,
)

# ── helpers ───────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean_registry():
    """Ensure global registry is empty before/after every test."""
    reset_all()
    yield
    reset_all()


def _trip_circuit(cb: CircuitBreaker) -> None:
    """Push a circuit from CLOSED to OPEN by recording enough failures."""
    for _ in range(cb.failure_threshold):
        cb.record_failure()


# ── CircuitState enum ─────────────────────────────────────────────────────

class TestCircuitState:
    def test_enum_values(self):
        assert CircuitState.CLOSED.value == "closed"
        assert CircuitState.OPEN.value == "open"
        assert CircuitState.HALF_OPEN.value == "half_open"

    def test_enum_members(self):
        assert set(CircuitState) == {
            CircuitState.CLOSED,
            CircuitState.OPEN,
            CircuitState.HALF_OPEN,
        }


# ── CircuitBreaker basic construction ────────────────────────────────────

class TestCircuitBreakerInit:
    def test_defaults(self):
        cb = CircuitBreaker(name="test")
        assert cb.name == "test"
        assert cb.failure_threshold == 5
        assert cb.recovery_timeout == 60.0
        assert cb.half_open_max_calls == 1

    def test_custom_params(self):
        cb = CircuitBreaker(
            name="custom",
            failure_threshold=3,
            recovery_timeout=10.0,
            half_open_max_calls=2,
        )
        assert cb.failure_threshold == 3
        assert cb.recovery_timeout == 10.0
        assert cb.half_open_max_calls == 2

    def test_initial_state_is_closed(self):
        cb = CircuitBreaker(name="init")
        assert cb.state == CircuitState.CLOSED


# ── State machine transitions ────────────────────────────────────────────

class TestStateMachine:
    def test_closed_to_open(self):
        cb = CircuitBreaker(name="c2o", failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_open_to_half_open_after_timeout(self):
        cb = CircuitBreaker(name="o2ho", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        assert cb.state == CircuitState.OPEN
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN

    def test_half_open_to_closed_on_success(self):
        cb = CircuitBreaker(name="ho2c", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED

    def test_half_open_to_open_on_failure(self):
        cb = CircuitBreaker(name="ho2o", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_full_cycle(self):
        """CLOSED → OPEN → HALF_OPEN → CLOSED"""
        cb = CircuitBreaker(name="full", failure_threshold=2, recovery_timeout=0.05)
        assert cb.state == CircuitState.CLOSED
        _trip_circuit(cb)
        assert cb.state == CircuitState.OPEN
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED

    def test_full_cycle_with_half_open_failure(self):
        """CLOSED → OPEN → HALF_OPEN → OPEN → HALF_OPEN → CLOSED"""
        cb = CircuitBreaker(name="cycle2", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        cb.record_failure()  # half-open → open
        assert cb.state == CircuitState.OPEN
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED


# ── allow_request() ──────────────────────────────────────────────────────

class TestAllowRequest:
    def test_allows_in_closed(self):
        cb = CircuitBreaker(name="ar_closed")
        assert cb.allow_request() is True

    def test_rejects_in_open(self):
        cb = CircuitBreaker(name="ar_open", failure_threshold=2)
        _trip_circuit(cb)
        assert cb.allow_request() is False

    def test_allows_probe_in_half_open(self):
        cb = CircuitBreaker(name="ar_ho", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        assert cb.allow_request() is True  # first probe

    def test_rejects_extra_in_half_open(self):
        cb = CircuitBreaker(
            name="ar_ho_extra",
            failure_threshold=2,
            recovery_timeout=0.05,
            half_open_max_calls=1,
        )
        _trip_circuit(cb)
        time.sleep(0.06)
        assert cb.allow_request() is True  # probe
        assert cb.allow_request() is False  # extra blocked

    def test_half_open_max_calls_respected(self):
        cb = CircuitBreaker(
            name="ar_ho_max",
            failure_threshold=2,
            recovery_timeout=0.05,
            half_open_max_calls=3,
        )
        _trip_circuit(cb)
        time.sleep(0.06)
        assert all(cb.allow_request() for _ in range(3))
        assert cb.allow_request() is False


# ── record_success / record_failure edge cases ───────────────────────────

class TestRecordEdgeCases:
    def test_success_decrements_failure_count(self):
        cb = CircuitBreaker(name="dec", failure_threshold=5)
        cb.record_failure()
        cb.record_failure()
        assert cb._failure_count == 2
        cb.record_success()
        assert cb._failure_count == 1

    def test_success_does_not_go_below_zero(self):
        cb = CircuitBreaker(name="floor")
        cb.record_success()
        assert cb._failure_count == 0

    def test_failure_count_increments(self):
        cb = CircuitBreaker(name="inc", failure_threshold=100)
        for i in range(10):
            cb.record_failure()
        assert cb._failure_count == 10

    def test_half_open_success_resets_failure_count(self):
        cb = CircuitBreaker(name="ho_reset", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        _ = cb.state  # trigger transition
        cb.record_success()
        assert cb._failure_count == 0
        assert cb.state == CircuitState.CLOSED


# ── reset() ──────────────────────────────────────────────────────────────

class TestReset:
    def test_reset_from_open(self):
        cb = CircuitBreaker(name="reset_open", failure_threshold=2)
        _trip_circuit(cb)
        cb.reset()
        assert cb.state == CircuitState.CLOSED
        assert cb._failure_count == 0

    def test_reset_clears_last_failure_time(self):
        cb = CircuitBreaker(name="reset_time", failure_threshold=2)
        cb.record_failure()
        assert cb._last_failure_time is not None
        cb.reset()
        assert cb._last_failure_time is None

    def test_reset_clears_success_count(self):
        cb = CircuitBreaker(name="reset_sc", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        _ = cb.state
        cb.record_success()
        cb.reset()
        assert cb._success_count == 0


# ── Recovery timeout ─────────────────────────────────────────────────────

class TestRecoveryTimeout:
    def test_stays_open_before_timeout(self):
        cb = CircuitBreaker(name="pre_to", failure_threshold=2, recovery_timeout=5.0)
        _trip_circuit(cb)
        assert cb.state == CircuitState.OPEN

    def test_transitions_after_timeout(self):
        cb = CircuitBreaker(name="post_to", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        time.sleep(0.06)
        assert cb.state == CircuitState.HALF_OPEN

    def test_open_to_half_open_uses_monotonic(self):
        """Ensure we use monotonic clock (no wall-clock jumps)."""
        cb = CircuitBreaker(name="mono", failure_threshold=2, recovery_timeout=0.05)
        _trip_circuit(cb)
        # Patch time.monotonic to simulate passage of time
        original_last = cb._last_failure_time
        with patch("utils.circuit_breaker.time") as mock_time:
            mock_time.monotonic.return_value = original_last + 100
            assert cb.state == CircuitState.HALF_OPEN


# ── Thread safety ────────────────────────────────────────────────────────

class TestThreadSafety:
    def test_concurrent_failures(self):
        cb = CircuitBreaker(name="conc_fail", failure_threshold=100)
        barrier = threading.Barrier(10)

        def _fail():
            barrier.wait()
            for _ in range(10):
                cb.record_failure()

        threads = [threading.Thread(target=_fail) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert cb._failure_count == 100
        assert cb.state == CircuitState.OPEN

    def test_concurrent_successes(self):
        cb = CircuitBreaker(name="conc_succ", failure_threshold=100)
        # Pre-load failures
        for _ in range(50):
            cb.record_failure()
        barrier = threading.Barrier(10)

        def _succ():
            barrier.wait()
            for _ in range(5):
                cb.record_success()

        threads = [threading.Thread(target=_succ) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert cb._failure_count == 0  # max(0, count-1) per success

    def test_concurrent_mixed(self):
        cb = CircuitBreaker(name="conc_mix", failure_threshold=200)
        barrier = threading.Barrier(20)

        def _fail():
            barrier.wait()
            for _ in range(10):
                cb.record_failure()

        def _succ():
            barrier.wait()
            for _ in range(10):
                cb.record_success()

        threads = (
            [threading.Thread(target=_fail) for _ in range(10)]
            + [threading.Thread(target=_succ) for _ in range(10)]
        )
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # No assertion on exact count — just must not crash


# ── CircuitOpenError ─────────────────────────────────────────────────────

class TestCircuitOpenError:
    def test_is_exception(self):
        assert issubclass(CircuitOpenError, Exception)

    def test_message(self):
        err = CircuitOpenError("my_circuit")
        assert "my_circuit" in str(err)
        assert "OPEN" in str(err)

    def test_circuit_name_attribute(self):
        err = CircuitOpenError("ssh:host1")
        assert err.circuit_name == "ssh:host1"


# ── get_circuit() global registry ────────────────────────────────────────

class TestGetCircuit:
    def test_creates_new(self):
        cb = get_circuit("new_one")
        assert isinstance(cb, CircuitBreaker)
        assert cb.name == "new_one"

    def test_reuses_existing(self):
        a = get_circuit("reuse")
        b = get_circuit("reuse")
        assert a is b

    def test_kwargs_on_creation(self):
        cb = get_circuit("custom_kw", failure_threshold=3, recovery_timeout=10.0)
        assert cb.failure_threshold == 3
        assert cb.recovery_timeout == 10.0

    def test_kwargs_ignored_on_reuse(self):
        a = get_circuit("ignore_kw", failure_threshold=3)
        b = get_circuit("ignore_kw", failure_threshold=99)
        assert b.failure_threshold == 3  # original preserved

    def test_different_names_different_instances(self):
        a = get_circuit("alpha")
        b = get_circuit("beta")
        assert a is not b


# ── reset_all() ──────────────────────────────────────────────────────────

class TestResetAll:
    def test_clears_registry(self):
        get_circuit("x")
        get_circuit("y")
        reset_all()
        # After reset, new instances are created
        a = get_circuit("x")
        assert a._failure_count == 0

    def test_resets_state(self):
        cb = get_circuit("z", failure_threshold=2)
        _trip_circuit(cb)
        assert cb.state == CircuitState.OPEN
        reset_all()
        cb2 = get_circuit("z")
        assert cb2.state == CircuitState.CLOSED

"""Comprehensive tests for utils.retry module.

20+ tests covering:
- Successful call (no retry needed)
- Retry on specific exceptions
- Exponential backoff timing
- Max attempts exhausted
- Non-retryable exceptions (should not retry)
- Jitter produces varied delays
- Decorator preserves function metadata
"""
from __future__ import annotations

import importlib
from unittest.mock import MagicMock, patch

import pytest

from utils.retry import retry

# Grab the actual module object so we can patch time.sleep on it.
_retry_mod = importlib.import_module("utils.retry")


# ── Successful calls (no retry) ──────────────────────────────────────────

class TestSuccessfulCalls:
    def test_returns_value_on_success(self):
        @retry(max_attempts=3)
        def greet():
            return "hello"

        assert greet() == "hello"

    def test_called_once_on_success(self):
        mock = MagicMock(return_value=42)

        @retry(max_attempts=5)
        def fn():
            return mock()

        assert fn() == 42
        assert mock.call_count == 1

    def test_passes_args(self):
        @retry(max_attempts=2)
        def add(a, b):
            return a + b

        assert add(3, 4) == 7

    def test_passes_kwargs(self):
        @retry(max_attempts=2)
        def greet(name="world"):
            return f"hi {name}"

        assert greet(name="Alice") == "hi Alice"


# ── Retry on exceptions ──────────────────────────────────────────────────

class TestRetryOnExceptions:
    def test_retries_until_success(self):
        counter = {"n": 0}

        @retry(max_attempts=5, base_delay=0.01, jitter=False)
        def flaky():
            counter["n"] += 1
            if counter["n"] < 3:
                raise ValueError("not yet")
            return "ok"

        assert flaky() == "ok"
        assert counter["n"] == 3

    def test_respects_max_attempts(self):
        counter = {"n": 0}

        @retry(max_attempts=3, base_delay=0.01, jitter=False)
        def always_fail():
            counter["n"] += 1
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            always_fail()
        assert counter["n"] == 3

    def test_raises_last_exception(self):
        @retry(max_attempts=2, base_delay=0.01, jitter=False)
        def fail():
            raise ValueError("final")

        with pytest.raises(ValueError, match="final"):
            fail()

    def test_retries_specific_exception_type(self):
        counter = {"n": 0}

        @retry(
            max_attempts=4,
            base_delay=0.01,
            jitter=False,
            retryable_exceptions=(ConnectionError,),
        )
        def conn():
            counter["n"] += 1
            if counter["n"] < 3:
                raise ConnectionError("refused")
            return "connected"

        assert conn() == "connected"
        assert counter["n"] == 3


# ── Non-retryable exceptions ─────────────────────────────────────────────

class TestNonRetryable:
    def test_does_not_retry_unmatched_exception(self):
        counter = {"n": 0}

        @retry(
            max_attempts=5,
            base_delay=0.01,
            jitter=False,
            retryable_exceptions=(ConnectionError,),
        )
        def bad():
            counter["n"] += 1
            raise TypeError("wrong type")

        with pytest.raises(TypeError, match="wrong type"):
            bad()
        assert counter["n"] == 1  # only one attempt, no retry

    def test_keyboard_interrupt_propagates(self):
        @retry(max_attempts=5, base_delay=0.01)
        def interrupted():
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            interrupted()

    def test_system_exit_propagates(self):
        @retry(max_attempts=5, base_delay=0.01)
        def exiting():
            raise SystemExit(1)

        with pytest.raises(SystemExit):
            exiting()


# ── Exponential backoff timing ───────────────────────────────────────────

class TestExponentialBackoff:
    def test_backoff_no_jitter(self):
        """Verify delays increase exponentially (base_delay * 2^(attempt-1))."""
        delays = []

        with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
            @retry(
                max_attempts=4,
                base_delay=1.0,
                exponential_base=2.0,
                jitter=False,
            )
            def fail():
                raise ValueError("x")

            with pytest.raises(ValueError):
                fail()

        assert len(delays) == 3  # 3 sleeps for 4 attempts
        assert delays[0] == pytest.approx(1.0)  # 1 * 2^0
        assert delays[1] == pytest.approx(2.0)  # 1 * 2^1
        assert delays[2] == pytest.approx(4.0)  # 1 * 2^2

    def test_max_delay_cap(self):
        delays = []

        with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
            @retry(
                max_attempts=6,
                base_delay=1.0,
                max_delay=5.0,
                exponential_base=2.0,
                jitter=False,
            )
            def fail():
                raise ValueError("x")

            with pytest.raises(ValueError):
                fail()

        # Delays: 1, 2, 4, 5(capped), 5(capped)
        assert all(d <= 5.0 for d in delays)
        assert delays[-1] == pytest.approx(5.0)

    def test_custom_exponential_base(self):
        delays = []

        with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
            @retry(
                max_attempts=4,
                base_delay=0.5,
                max_delay=100.0,
                exponential_base=3.0,
                jitter=False,
            )
            def fail():
                raise ValueError("x")

            with pytest.raises(ValueError):
                fail()

        assert delays[0] == pytest.approx(0.5)   # 0.5 * 3^0
        assert delays[1] == pytest.approx(1.5)   # 0.5 * 3^1
        assert delays[2] == pytest.approx(4.5)   # 0.5 * 3^2


# ── Jitter ────────────────────────────────────────────────────────────────

class TestJitter:
    def test_jitter_produces_varied_delays(self):
        """With jitter, delays should vary between runs (statistical)."""
        all_delays: list[list[float]] = []

        for _ in range(5):
            delays: list[float] = []
            with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
                @retry(max_attempts=3, base_delay=1.0, jitter=True)
                def fail():
                    raise ValueError("x")

                with pytest.raises(ValueError):
                    fail()
            all_delays.append(delays[:])

        # At least some variation across 5 runs
        first_sleeps = [d[0] for d in all_delays]
        assert len(set(first_sleeps)) > 1, "Jitter should produce varied delays"

    def test_jitter_within_expected_range(self):
        """Jitter: delay * (0.5..1.0), so min=0.5*base, max=1.0*base for first attempt."""
        delays = []

        for _ in range(50):
            with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
                @retry(max_attempts=2, base_delay=2.0, jitter=True)
                def fail():
                    raise ValueError("x")

                with pytest.raises(ValueError):
                    fail()

        # base_delay=2.0, jitter factor [0.5, 1.0] → delay in [1.0, 2.0]
        first_attempt_delays = delays[::1]  # each run produces 1 sleep
        for d in first_attempt_delays:
            assert 0.99 <= d <= 2.01, f"Delay {d} out of jitter range"


# ── Decorator metadata preservation ──────────────────────────────────────

class TestDecoratorMetadata:
    def test_preserves_function_name(self):
        @retry(max_attempts=2)
        def my_special_func():
            """My docstring."""
            pass

        assert my_special_func.__name__ == "my_special_func"

    def test_preserves_docstring(self):
        @retry(max_attempts=2)
        def documented():
            """This is documented."""
            pass

        assert documented.__doc__ == "This is documented."


# ── Edge cases ────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_max_attempts_one(self):
        """With max_attempts=1, no retry occurs."""
        counter = {"n": 0}

        @retry(max_attempts=1, base_delay=0.01, jitter=False)
        def fail():
            counter["n"] += 1
            raise ValueError("once")

        with pytest.raises(ValueError, match="once"):
            fail()
        assert counter["n"] == 1

    def test_zero_base_delay(self):
        delays = []
        with patch.object(_retry_mod.time, "sleep", side_effect=lambda d: delays.append(d)):
            @retry(max_attempts=3, base_delay=0.0, jitter=False)
            def fail():
                raise ValueError("x")

            with pytest.raises(ValueError):
                fail()

        assert all(d == 0.0 for d in delays)

    def test_return_none(self):
        @retry(max_attempts=2)
        def noop():
            return None

        assert noop() is None

    def test_multiple_retryable_types(self):
        counter = {"n": 0}

        @retry(
            max_attempts=4,
            base_delay=0.01,
            jitter=False,
            retryable_exceptions=(ValueError, OSError),
        )
        def mixed_errors():
            counter["n"] += 1
            if counter["n"] == 1:
                raise ValueError("v")
            if counter["n"] == 2:
                raise OSError("o")
            return "ok"

        assert mixed_errors() == "ok"
        assert counter["n"] == 3

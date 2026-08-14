"""Tests for utils.rate_limiter module."""
from __future__ import annotations

import threading
import time

import pytest

from utils.rate_limiter import RateLimiter, RateLimitExceeded, TokenBucket

# ── TokenBucket tests ──────────────────────────────────────────────


class TestTokenBucketConsume:
    def test_consume_single_token(self):
        bucket = TokenBucket(rate=10.0, capacity=5)
        assert bucket.consume(1) is True

    def test_consume_multiple_tokens(self):
        bucket = TokenBucket(rate=10.0, capacity=10)
        assert bucket.consume(5) is True

    def test_consume_all_tokens(self):
        bucket = TokenBucket(rate=10.0, capacity=3)
        assert bucket.consume(3) is True

    def test_consume_fails_when_empty(self):
        bucket = TokenBucket(rate=0.0, capacity=2)
        assert bucket.consume(2) is True
        assert bucket.consume(1) is False

    def test_consume_fails_when_requesting_more_than_available(self):
        bucket = TokenBucket(rate=0.0, capacity=3)
        assert bucket.consume(4) is False

    def test_consume_decrements_tokens(self):
        bucket = TokenBucket(rate=0.0, capacity=5)
        bucket.consume(2)
        assert bucket.available == pytest.approx(3.0, abs=0.1)


class TestTokenBucketRefill:
    def test_refill_adds_tokens_over_time(self):
        bucket = TokenBucket(rate=100.0, capacity=10)
        bucket.consume(10)  # drain
        time.sleep(0.05)  # ~5 tokens at rate=100/s
        assert bucket.available >= 3.0  # conservative check

    def test_refill_does_not_exceed_capacity(self):
        bucket = TokenBucket(rate=1000.0, capacity=5)
        time.sleep(0.05)
        assert bucket.available <= 5.0

    def test_refill_after_partial_consume(self):
        bucket = TokenBucket(rate=100.0, capacity=10)
        bucket.consume(5)
        time.sleep(0.05)
        assert bucket.available >= 8.0  # 5 remaining + ~5 refilled, capped at 10


class TestTokenBucketCapacity:
    def test_initial_tokens_equal_capacity(self):
        bucket = TokenBucket(rate=1.0, capacity=7)
        assert bucket.available == pytest.approx(7.0, abs=0.1)

    def test_capacity_stored(self):
        bucket = TokenBucket(rate=1.0, capacity=42)
        assert bucket.capacity == 42

    def test_rate_stored(self):
        bucket = TokenBucket(rate=3.14, capacity=10)
        assert bucket.rate == pytest.approx(3.14)


class TestTokenBucketAvailable:
    def test_available_starts_at_capacity(self):
        bucket = TokenBucket(rate=1.0, capacity=20)
        assert bucket.available == pytest.approx(20.0, abs=0.1)

    def test_available_decreases_after_consume(self):
        bucket = TokenBucket(rate=0.0, capacity=10)
        bucket.consume(3)
        assert bucket.available == pytest.approx(7.0, abs=0.1)


class TestTokenBucketReset:
    def test_reset_restores_capacity(self):
        bucket = TokenBucket(rate=0.0, capacity=10)
        bucket.consume(10)
        assert bucket.available == pytest.approx(0.0, abs=0.1)
        bucket.reset()
        assert bucket.available == pytest.approx(10.0, abs=0.1)

    def test_reset_allows_consuming_again(self):
        bucket = TokenBucket(rate=0.0, capacity=5)
        bucket.consume(5)
        assert bucket.consume(1) is False
        bucket.reset()
        assert bucket.consume(1) is True


class TestTokenBucketBurst:
    def test_burst_up_to_capacity(self):
        bucket = TokenBucket(rate=1.0, capacity=10)
        # Should be able to consume capacity tokens in a burst
        for _ in range(10):
            assert bucket.consume(1) is True

    def test_burst_denied_beyond_capacity(self):
        bucket = TokenBucket(rate=0.0, capacity=5)
        for _ in range(5):
            bucket.consume(1)
        assert bucket.consume(1) is False


# ── RateLimiter tests ──────────────────────────────────────────────


class TestRateLimiterPerKeyIsolation:
    def test_different_keys_independent(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        assert rl.allow("key_a") is True
        assert rl.allow("key_b") is True

    def test_one_key_exhausted_other_unaffected(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        assert rl.allow("key_a") is True
        assert rl.allow("key_a") is False
        assert rl.allow("key_b") is True


class TestRateLimiterAllowDeny:
    def test_allow_within_limit(self):
        rl = RateLimiter(rate=10.0, capacity=5)
        assert rl.allow("api") is True

    def test_deny_after_exhaustion(self):
        rl = RateLimiter(rate=0.0, capacity=2)
        assert rl.allow("api") is True
        assert rl.allow("api") is True
        assert rl.allow("api") is False

    def test_allow_multiple_tokens(self):
        rl = RateLimiter(rate=0.0, capacity=10)
        assert rl.allow("api", tokens=5) is True
        assert rl.allow("api", tokens=5) is True
        assert rl.allow("api", tokens=1) is False


class TestRateLimiterReset:
    def test_reset_single_key(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        rl.allow("a")
        rl.allow("b")
        rl.reset("a")
        # "a" bucket removed, next allow creates fresh bucket
        assert rl.allow("a") is True
        # "b" still exhausted
        assert rl.allow("b") is False

    def test_reset_all_keys(self):
        rl = RateLimiter(rate=0.0, capacity=1)
        rl.allow("x")
        rl.allow("y")
        rl.reset()
        assert rl.allow("x") is True
        assert rl.allow("y") is True

    def test_reset_nonexistent_key_no_error(self):
        rl = RateLimiter(rate=10.0, capacity=10)
        rl.reset("nonexistent")  # should not raise


# ── RateLimitExceeded tests ────────────────────────────────────────


class TestRateLimitExceeded:
    def test_message_without_retry(self):
        exc = RateLimitExceeded("user_42")
        assert "user_42" in str(exc)
        assert exc.key == "user_42"
        assert exc.retry_after is None

    def test_message_with_retry(self):
        exc = RateLimitExceeded("user_42", retry_after=2.5)
        assert "2.5s" in str(exc)
        assert exc.retry_after == 2.5

    def test_is_exception(self):
        exc = RateLimitExceeded("k")
        assert isinstance(exc, Exception)


# ── Thread safety ──────────────────────────────────────────────────


class TestTokenBucketThreadSafety:
    def test_concurrent_consume(self):
        capacity = 100
        bucket = TokenBucket(rate=0.0, capacity=capacity)
        results: list[bool] = []
        lock = threading.Lock()

        def worker():
            r = bucket.consume(1)
            with lock:
                results.append(r)

        threads = [threading.Thread(target=worker) for _ in range(150)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        granted = sum(1 for r in results if r)
        denied = sum(1 for r in results if not r)
        assert granted == capacity
        assert denied == 150 - capacity

    def test_concurrent_consume_multiple_tokens(self):
        bucket = TokenBucket(rate=0.0, capacity=50)
        results: list[bool] = []
        lock = threading.Lock()

        def worker():
            r = bucket.consume(5)
            with lock:
                results.append(r)

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        granted = sum(1 for r in results if r)
        # 50 tokens / 5 per consume = 10 grants
        assert granted == 10

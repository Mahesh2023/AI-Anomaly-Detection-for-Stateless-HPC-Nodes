"""
tests/test_cache.py — Tests for data caching.

Since the data/cache module may not exist yet, all tests use pytest.skip
to gracefully degrade. Once the module is implemented these tests will
activate automatically.
"""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# =====================================================================
# TTL cache decorator
# =====================================================================

class TestCachedDecorator:
    """Test the TTL cache decorator."""

    def test_caches_result(self):
        try:
            from data.cache import cached, clear_all
        except ImportError:
            pytest.skip("cache module not yet created")

        clear_all()
        call_count = 0

        @cached("test_key", ttl_seconds=10)
        def expensive():
            nonlocal call_count
            call_count += 1
            return {"data": call_count}

        result1 = expensive()
        result2 = expensive()

        assert result1 == result2
        assert call_count == 1  # Second call should be cached

    def test_cache_expires(self):
        try:
            from data.cache import cached, clear_all
        except ImportError:
            pytest.skip("cache module not yet created")

        clear_all()
        call_count = 0

        @cached("expire_test", ttl_seconds=0.1)  # 100ms TTL
        def fast_expire():
            nonlocal call_count
            call_count += 1
            return call_count

        fast_expire()
        time.sleep(0.2)
        fast_expire()

        assert call_count == 2  # Should have expired

    def test_clear_all(self):
        try:
            from data.cache import cached, clear_all
        except ImportError:
            pytest.skip("cache module not yet created")

        clear_all()
        call_count = 0

        @cached("clear_test", ttl_seconds=60)
        def cached_fn():
            nonlocal call_count
            call_count += 1
            return call_count

        cached_fn()
        clear_all()
        cached_fn()

        assert call_count == 2

    def test_different_keys_are_independent(self):
        try:
            from data.cache import cached, clear_all
        except ImportError:
            pytest.skip("cache module not yet created")

        clear_all()
        call_count_a = 0
        call_count_b = 0

        @cached("key_a", ttl_seconds=60)
        def fn_a():
            nonlocal call_count_a
            call_count_a += 1
            return "a"

        @cached("key_b", ttl_seconds=60)
        def fn_b():
            nonlocal call_count_b
            call_count_b += 1
            return "b"

        fn_a()
        fn_b()
        fn_a()
        fn_b()

        assert call_count_a == 1
        assert call_count_b == 1

    def test_returns_correct_value(self):
        try:
            from data.cache import cached, clear_all
        except ImportError:
            pytest.skip("cache module not yet created")

        clear_all()

        @cached("value_test", ttl_seconds=60)
        def get_data():
            return {"key": "value", "num": 42}

        result = get_data()
        assert result["key"] == "value"
        assert result["num"] == 42

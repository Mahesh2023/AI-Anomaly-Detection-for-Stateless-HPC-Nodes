"""Tests for utils.errors module."""
from __future__ import annotations

from utils.errors import (
    BenchmarkError,
    DataError,
    ErrorCategory,
    HpcError,
    SshError,
)

# ── ErrorCategory ──────────────────────────────────────────────────


class TestErrorCategory:
    def test_all_values_are_strings(self):
        for member in ErrorCategory:
            assert isinstance(member.value, str)

    def test_ssh_connection_value(self):
        assert ErrorCategory.SSH_CONNECTION.value == "ssh_connection"

    def test_internal_value(self):
        assert ErrorCategory.INTERNAL.value == "internal"

    def test_rate_limited_value(self):
        assert ErrorCategory.RATE_LIMITED.value == "rate_limited"

    def test_member_count(self):
        assert len(ErrorCategory) == 11


# ── HpcError ───────────────────────────────────────────────────────


class TestHpcError:
    def test_message(self):
        err = HpcError("something broke")
        assert str(err) == "something broke"

    def test_default_category(self):
        err = HpcError("oops")
        assert err.category == ErrorCategory.INTERNAL

    def test_custom_category(self):
        err = HpcError("fail", category=ErrorCategory.SSH_TIMEOUT)
        assert err.category == ErrorCategory.SSH_TIMEOUT

    def test_default_details_empty(self):
        err = HpcError("x")
        assert err.details == {}

    def test_custom_details(self):
        err = HpcError("x", details={"host": "node1"})
        assert err.details == {"host": "node1"}

    def test_default_retryable_false(self):
        err = HpcError("x")
        assert err.retryable is False

    def test_retryable_true(self):
        err = HpcError("x", retryable=True)
        assert err.retryable is True

    def test_is_exception(self):
        err = HpcError("x")
        assert isinstance(err, Exception)

    def test_to_dict(self):
        err = HpcError("boom", category=ErrorCategory.CONFIG_INVALID, retryable=False, details={"key": "val"})
        d = err.to_dict()
        assert d["error"] == "boom"
        assert d["category"] == "config_invalid"
        assert d["retryable"] is False
        assert d["details"] == {"key": "val"}

    def test_to_dict_keys(self):
        err = HpcError("x")
        assert set(err.to_dict().keys()) == {"error", "category", "retryable", "details"}


# ── SshError ───────────────────────────────────────────────────────


class TestSshError:
    def test_inherits_hpc_error(self):
        err = SshError("conn refused", host="node5")
        assert isinstance(err, HpcError)
        assert isinstance(err, Exception)

    def test_category(self):
        err = SshError("fail")
        assert err.category == ErrorCategory.SSH_CONNECTION

    def test_host_in_details(self):
        err = SshError("timeout", host="10.0.0.1")
        assert err.details["host"] == "10.0.0.1"

    def test_default_retryable_true(self):
        err = SshError("err")
        assert err.retryable is True

    def test_message(self):
        err = SshError("connection reset", host="h")
        assert str(err) == "connection reset"


# ── DataError ──────────────────────────────────────────────────────


class TestDataError:
    def test_inherits_hpc_error(self):
        err = DataError("not found", path="/data/x.csv")
        assert isinstance(err, HpcError)

    def test_category(self):
        err = DataError("missing")
        assert err.category == ErrorCategory.DATA_NOT_FOUND

    def test_path_in_details(self):
        err = DataError("gone", path="/tmp/f")
        assert err.details["path"] == "/tmp/f"

    def test_default_retryable_false(self):
        err = DataError("err")
        assert err.retryable is False


# ── BenchmarkError ─────────────────────────────────────────────────


class TestBenchmarkError:
    def test_inherits_hpc_error(self):
        err = BenchmarkError("failed", benchmark="HPL")
        assert isinstance(err, HpcError)

    def test_category(self):
        err = BenchmarkError("crash")
        assert err.category == ErrorCategory.BENCHMARK_FAILED

    def test_benchmark_in_details(self):
        err = BenchmarkError("timeout", benchmark="STREAM")
        assert err.details["benchmark"] == "STREAM"

    def test_default_retryable_true(self):
        err = BenchmarkError("err")
        assert err.retryable is True

    def test_message(self):
        err = BenchmarkError("segfault", benchmark="stress")
        assert str(err) == "segfault"

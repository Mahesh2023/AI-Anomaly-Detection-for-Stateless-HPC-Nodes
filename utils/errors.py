"""Structured error types for the HPC dashboard.

Inspired by gRPC status codes / AWS error responses.
Provides machine-readable error categorization.
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCategory(Enum):
    SSH_CONNECTION = "ssh_connection"
    SSH_TIMEOUT = "ssh_timeout"
    SSH_AUTH = "ssh_auth"
    DATA_NOT_FOUND = "data_not_found"
    DATA_CORRUPT = "data_corrupt"
    BENCHMARK_FAILED = "benchmark_failed"
    BENCHMARK_TIMEOUT = "benchmark_timeout"
    CONFIG_INVALID = "config_invalid"
    RATE_LIMITED = "rate_limited"
    AUTH_FAILED = "auth_failed"
    INTERNAL = "internal"


class HpcError(Exception):
    """Base structured error for HPC dashboard."""

    def __init__(
        self,
        message: str,
        category: ErrorCategory = ErrorCategory.INTERNAL,
        details: dict[str, Any] | None = None,
        retryable: bool = False,
    ) -> None:
        self.category = category
        self.details = details or {}
        self.retryable = retryable
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "category": self.category.value,
            "retryable": self.retryable,
            "details": self.details,
        }


class SshError(HpcError):
    """SSH operation failed."""

    def __init__(self, message: str, host: str = "", **kwargs: Any) -> None:
        super().__init__(
            message,
            category=ErrorCategory.SSH_CONNECTION,
            details={"host": host, **kwargs.get("details", {})},
            retryable=kwargs.get("retryable", True),
        )


class DataError(HpcError):
    """Data layer error."""

    def __init__(self, message: str, path: str = "", **kwargs: Any) -> None:
        super().__init__(
            message,
            category=ErrorCategory.DATA_NOT_FOUND,
            details={"path": path, **kwargs.get("details", {})},
            retryable=kwargs.get("retryable", False),
        )


class BenchmarkError(HpcError):
    """Benchmark execution error."""

    def __init__(self, message: str, benchmark: str = "", **kwargs: Any) -> None:
        super().__init__(
            message,
            category=ErrorCategory.BENCHMARK_FAILED,
            details={"benchmark": benchmark, **kwargs.get("details", {})},
            retryable=kwargs.get("retryable", True),
        )

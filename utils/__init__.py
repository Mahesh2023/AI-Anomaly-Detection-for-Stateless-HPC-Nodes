"""utils/ — Shared utility modules for the HPC Dashboard."""
from __future__ import annotations

from utils import request_context
from utils.circuit_breaker import (
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    get_circuit,
    reset_all,
)
from utils.config_validator import ValidationReport, ValidationResult, validate_config
from utils.connection_pool import ConnectionPool, PooledConnection
from utils.connection_pool import pool as connection_pool
from utils.errors import BenchmarkError, DataError, ErrorCategory, HpcError, SshError
from utils.event_bus import Event, EventBus, bus
from utils.rate_limiter import RateLimiter, RateLimitExceeded, TokenBucket
from utils.retry import retry
from utils.shutdown import ShutdownHandler, register_signals
from utils.shutdown import handler as shutdown_handler
from utils.task_queue import Task, TaskQueue, TaskResult, TaskStatus, queue
from utils.timing import timed

__all__ = [
    "BenchmarkError",
    "CircuitBreaker",
    "CircuitOpenError",
    "CircuitState",
    "ConnectionPool",
    "DataError",
    "ErrorCategory",
    "Event",
    "EventBus",
    "HpcError",
    "PooledConnection",
    "RateLimitExceeded",
    "RateLimiter",
    "ShutdownHandler",
    "SshError",
    "Task",
    "TaskQueue",
    "TaskResult",
    "TaskStatus",
    "TokenBucket",
    "ValidationReport",
    "ValidationResult",
    "bus",
    "connection_pool",
    "get_circuit",
    "queue",
    "register_signals",
    "request_context",
    "reset_all",
    "retry",
    "shutdown_handler",
    "timed",
    "validate_config",
]

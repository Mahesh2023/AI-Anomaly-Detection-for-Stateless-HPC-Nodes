"""
utils/timing.py — Performance measurement helpers.

Provides a ``@timed`` decorator that logs function execution time at
DEBUG level, useful for identifying slow code paths during development
and production monitoring.

Usage::

    from utils.timing import timed

    @timed
    def expensive_operation():
        ...
"""
from __future__ import annotations

import functools
import logging
import time


def timed(func):
    """Decorator that logs function execution time."""
    logger = logging.getLogger(func.__module__)

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.monotonic()
        result = func(*args, **kwargs)
        elapsed = time.monotonic() - start
        logger.debug("%s completed in %.3fs", func.__name__, elapsed)
        return result

    return wrapper

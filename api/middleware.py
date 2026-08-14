"""
api/middleware.py — Simple middleware for the HPC Dashboard REST API.

Provides:
- Request logging (method, path, status code, duration)
- Rate limiting (in-memory counter, 100 requests/minute per IP)
- Optional API key authentication (enabled via HPC_API_KEY env var)
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict

from flask import jsonify, request

from app import app
from settings import HPC_API_KEY
from utils.metrics import api_errors_total, api_latency, api_requests_total

logger = logging.getLogger(__name__)

server = app.server

# ── Rate limiting state ──────────────────────────────────────────────────

RATE_LIMIT = 100  # max requests per window
RATE_WINDOW = 60  # window size in seconds

# {ip: [(timestamp, ...), ...]}
_request_counts: dict[str, list[float]] = defaultdict(list)


def _is_rate_limited(ip: str) -> bool:
    """Check if an IP has exceeded the rate limit.

    Cleans up expired timestamps and returns True if limit exceeded.
    """
    now = time.time()
    window_start = now - RATE_WINDOW

    # Purge old entries
    _request_counts[ip] = [
        ts for ts in _request_counts[ip] if ts > window_start
    ]

    if len(_request_counts[ip]) >= RATE_LIMIT:
        return True

    _request_counts[ip].append(now)
    return False


# ── Before-request hook ──────────────────────────────────────────────────

@server.before_request
def _api_before_request():
    """Pre-request middleware for API routes.

    - API key authentication (if HPC_API_KEY is set)
    - Rate limiting
    - Attach start time for duration logging
    """
    if not request.path.startswith("/api/"):
        return None

    # ── API key authentication ───────────────────────────────────────
    if HPC_API_KEY:
        provided_key = (
            request.headers.get("X-API-Key", "")
            or request.args.get("api_key", "")
        )
        if provided_key != HPC_API_KEY:
            logger.warning(
                "Unauthorized API request from %s to %s",
                request.remote_addr,
                request.path,
            )
            return jsonify({"error": "Unauthorized — invalid or missing API key"}), 401

    # ── Rate limiting ────────────────────────────────────────────────
    client_ip = request.remote_addr or "unknown"
    if _is_rate_limited(client_ip):
        logger.warning("Rate limit exceeded for %s on %s", client_ip, request.path)
        return jsonify({
            "error": "Rate limit exceeded. Max 100 requests per minute.",
        }), 429

    # Store start time for duration calculation in after_request
    request._api_start_time = time.time()
    api_requests_total.inc()
    return None


# ── After-request hook ───────────────────────────────────────────────────

@server.after_request
def _api_after_request(response):
    """Post-request middleware for API routes — log method, path, status, duration."""
    if not request.path.startswith("/api/"):
        return response

    start = getattr(request, "_api_start_time", None)
    if start is not None:
        duration_ms = (time.time() - start) * 1000
        api_latency.observe(duration_ms / 1000)
        logger.info(
            "API %s %s → %s (%.1f ms)",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
        )
    else:
        # Logged for early-return responses (auth fail, rate limit)
        logger.info(
            "API %s %s → %s",
            request.method,
            request.path,
            response.status_code,
        )

    if response.status_code >= 400:
        api_errors_total.inc()

    # ── API version & correlation headers ────────────────────────────
    response.headers["X-API-Version"] = "6.0.0"
    try:
        from utils.request_context import get_request_id, set_request_id
        rid = get_request_id() or set_request_id()
        response.headers["X-Request-Id"] = rid
    except Exception:
        pass

    return response

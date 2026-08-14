"""Request context using contextvars (thread/async safe).

Inspired by Flask's request context / OpenTelemetry span context.
Provides correlation IDs for tracing requests across the stack.
"""
from __future__ import annotations

import contextvars
import uuid
from typing import Any

# Context variables
_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")
_user_id: contextvars.ContextVar[str] = contextvars.ContextVar("user_id", default="")
_extra: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("extra", default={})


def get_request_id() -> str:
    return _request_id.get()


def set_request_id(rid: str | None = None) -> str:
    rid = rid or uuid.uuid4().hex[:12]
    _request_id.set(rid)
    return rid


def get_user_id() -> str:
    return _user_id.get()


def set_user_id(uid: str) -> None:
    _user_id.set(uid)


def get_extra() -> dict[str, Any]:
    return _extra.get()


def set_extra(key: str, value: Any) -> None:
    current = _extra.get().copy()
    current[key] = value
    _extra.set(current)


def clear() -> None:
    _request_id.set("")
    _user_id.set("")
    _extra.set({})


def as_dict() -> dict[str, Any]:
    return {
        "request_id": get_request_id(),
        "user_id": get_user_id(),
        **get_extra(),
    }

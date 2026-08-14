"""OpenAPI specification for the HPC Dashboard API.

Serves a machine-readable API description at /api/v1/openapi.json.
"""
from __future__ import annotations

from typing import Any

OPENAPI_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {
        "title": "HPC Dashboard API",
        "version": "6.0.0",
        "description": "REST API for the AI-Anomaly-Detection HPC Dashboard",
    },
    "paths": {
        "/api/v1/health": {
            "get": {
                "summary": "Health check",
                "description": "Returns service health status, version, uptime, and component checks",
                "responses": {
                    "200": {"description": "Service health information"},
                },
            },
        },
        "/api/v1/cluster": {
            "get": {
                "summary": "Cluster status",
                "description": "Returns full cluster status with node health",
                "responses": {
                    "200": {"description": "Cluster status data"},
                },
            },
        },
        "/api/v1/metrics": {
            "get": {
                "summary": "Application metrics",
                "description": "Returns Prometheus-style metrics snapshot",
                "responses": {
                    "200": {"description": "Metrics data"},
                },
            },
        },
        "/api/v1/tasks": {
            "get": {
                "summary": "List tasks",
                "parameters": [
                    {"name": "status", "in": "query", "schema": {"type": "string"}},
                ],
                "responses": {
                    "200": {"description": "Task list"},
                },
            },
        },
        "/api/v1/tasks/{task_id}": {
            "get": {
                "summary": "Get task",
                "responses": {
                    "200": {"description": "Task details"},
                    "404": {"description": "Task not found"},
                },
            },
        },
        "/api/v1/events": {
            "get": {
                "summary": "Recent events",
                "parameters": [
                    {"name": "topic", "in": "query", "schema": {"type": "string"}},
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}},
                ],
                "responses": {
                    "200": {"description": "Event list"},
                },
            },
        },
    },
}

"""Configuration validation at startup.

Inspired by Spring Boot's @ConfigurationProperties validation
and Kubernetes readiness probes.

Validates that all required settings are properly configured
before the application starts serving requests.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Result of a single validation check."""
    name: str
    passed: bool
    message: str = ""
    severity: str = "error"  # error, warning, info

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass
class ValidationReport:
    """Aggregate validation results."""
    results: list[ValidationResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results if r.severity == "error")

    @property
    def errors(self) -> list[ValidationResult]:
        return [r for r in self.results if not r.passed and r.severity == "error"]

    @property
    def warnings(self) -> list[ValidationResult]:
        return [r for r in self.results if not r.passed and r.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "total_checks": len(self.results),
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "results": [r.to_dict() for r in self.results],
        }


def validate_config() -> ValidationReport:
    """Run all configuration validations."""
    report = ValidationReport()

    # Check OUTPUTS_DIR exists or is creatable
    from settings import OUTPUTS_DIR
    if os.path.isdir(OUTPUTS_DIR):
        report.results.append(ValidationResult(
            name="outputs_dir",
            passed=True,
            message=f"Output directory exists: {OUTPUTS_DIR}",
        ))
    else:
        report.results.append(ValidationResult(
            name="outputs_dir",
            passed=False,
            message=f"Output directory does not exist: {OUTPUTS_DIR}",
            severity="warning",
        ))

    # Check SSH credentials are configured (not defaults)
    from settings import BATCH_HOST, IDRAC_PASS, IDRAC_USER
    if BATCH_HOST:
        report.results.append(ValidationResult(
            name="batch_host",
            passed=True,
            message=f"Batch host configured: {BATCH_HOST}",
        ))
    else:
        report.results.append(ValidationResult(
            name="batch_host",
            passed=False,
            message="BATCH_HOST not configured",
            severity="warning",
        ))

    if IDRAC_USER and IDRAC_USER != "root":
        report.results.append(ValidationResult(
            name="idrac_user",
            passed=True,
            message="iDRAC user configured",
        ))
    else:
        report.results.append(ValidationResult(
            name="idrac_user",
            passed=False,
            message="iDRAC user using default 'root'",
            severity="warning",
        ))

    if IDRAC_PASS and IDRAC_PASS not in ("calvin", ""):
        report.results.append(ValidationResult(
            name="idrac_pass",
            passed=True,
            message="iDRAC password configured",
        ))
    else:
        report.results.append(ValidationResult(
            name="idrac_pass",
            passed=False,
            message="iDRAC password not configured or using default",
            severity="warning",
        ))

    # Check Python version
    import sys
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 9):
        report.results.append(ValidationResult(
            name="python_version",
            passed=True,
            message=f"Python {py_ver} (>=3.9 required)",
        ))
    else:
        report.results.append(ValidationResult(
            name="python_version",
            passed=False,
            message=f"Python {py_ver} is below minimum 3.9",
        ))

    # Check required packages
    required_packages = ["dash", "flask", "plotly"]
    for pkg in required_packages:
        try:
            __import__(pkg)
            report.results.append(ValidationResult(
                name=f"package_{pkg}",
                passed=True,
                message=f"Package '{pkg}' available",
            ))
        except ImportError:
            report.results.append(ValidationResult(
                name=f"package_{pkg}",
                passed=False,
                message=f"Required package '{pkg}' not installed",
            ))

    return report

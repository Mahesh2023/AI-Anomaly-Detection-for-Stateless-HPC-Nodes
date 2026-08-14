"""Tests for utils.config_validator — configuration validation at startup."""
from __future__ import annotations

from unittest.mock import patch

from utils.config_validator import ValidationReport, ValidationResult, validate_config

# ── ValidationResult tests ────────────────────────────────────────────────


class TestValidationResult:
    """Tests for the ValidationResult dataclass."""

    def test_creation_basic(self):
        """A result can be created with just name and passed."""
        r = ValidationResult(name="test_check", passed=True)
        assert r.name == "test_check"
        assert r.passed is True
        assert r.message == ""
        assert r.severity == "error"

    def test_creation_with_all_fields(self):
        """A result can be created with all fields."""
        r = ValidationResult(
            name="my_check",
            passed=False,
            message="Something went wrong",
            severity="warning",
        )
        assert r.name == "my_check"
        assert r.passed is False
        assert r.message == "Something went wrong"
        assert r.severity == "warning"

    def test_to_dict_passed(self):
        """to_dict() returns a dict with all fields for a passing result."""
        r = ValidationResult(name="ok", passed=True, message="All good")
        d = r.to_dict()
        assert d == {
            "name": "ok",
            "passed": True,
            "message": "All good",
            "severity": "error",
        }

    def test_to_dict_failed(self):
        """to_dict() returns a dict for a failing result."""
        r = ValidationResult(name="fail", passed=False, message="Bad", severity="error")
        d = r.to_dict()
        assert d["passed"] is False
        assert d["severity"] == "error"

    def test_severity_error_default(self):
        """Default severity is 'error'."""
        r = ValidationResult(name="x", passed=True)
        assert r.severity == "error"

    def test_severity_warning(self):
        """Severity can be set to 'warning'."""
        r = ValidationResult(name="x", passed=False, severity="warning")
        assert r.severity == "warning"

    def test_severity_info(self):
        """Severity can be set to 'info'."""
        r = ValidationResult(name="x", passed=True, severity="info")
        assert r.severity == "info"

    def test_to_dict_preserves_severity(self):
        """to_dict() preserves the severity level."""
        r = ValidationResult(name="x", passed=False, severity="info", message="note")
        d = r.to_dict()
        assert d["severity"] == "info"


# ── ValidationReport tests ───────────────────────────────────────────────


class TestValidationReport:
    """Tests for the ValidationReport aggregate."""

    def test_empty_report_passes(self):
        """An empty report passes (no errors)."""
        report = ValidationReport()
        assert report.passed is True

    def test_all_passing_results(self):
        """Report with only passing results passes."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=True),
            ValidationResult(name="b", passed=True),
        ])
        assert report.passed is True

    def test_error_result_fails_report(self):
        """A single failing error-severity result fails the report."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=True),
            ValidationResult(name="b", passed=False, severity="error"),
        ])
        assert report.passed is False

    def test_warnings_dont_fail_report(self):
        """Warnings alone don't cause the report to fail."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=True),
            ValidationResult(name="b", passed=False, severity="warning"),
        ])
        assert report.passed is True

    def test_errors_property(self):
        """errors property returns only failing error-severity results."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=False, severity="error"),
            ValidationResult(name="b", passed=False, severity="warning"),
            ValidationResult(name="c", passed=True, severity="error"),
        ])
        errors = report.errors
        assert len(errors) == 1
        assert errors[0].name == "a"

    def test_warnings_property(self):
        """warnings property returns only failing warning-severity results."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=False, severity="error"),
            ValidationResult(name="b", passed=False, severity="warning"),
            ValidationResult(name="c", passed=False, severity="warning"),
            ValidationResult(name="d", passed=True, severity="warning"),
        ])
        warnings = report.warnings
        assert len(warnings) == 2
        assert {w.name for w in warnings} == {"b", "c"}

    def test_to_dict_structure(self):
        """to_dict() returns the expected structure."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=True),
            ValidationResult(name="b", passed=False, severity="warning", message="warn"),
        ])
        d = report.to_dict()
        assert d["passed"] is True
        assert d["total_checks"] == 2
        assert d["errors"] == 0
        assert d["warnings"] == 1
        assert len(d["results"]) == 2

    def test_to_dict_with_errors(self):
        """to_dict() correctly counts errors."""
        report = ValidationReport(results=[
            ValidationResult(name="a", passed=False, severity="error"),
            ValidationResult(name="b", passed=False, severity="error"),
        ])
        d = report.to_dict()
        assert d["passed"] is False
        assert d["errors"] == 2

    def test_mixed_errors_warnings_info(self):
        """Report with mixed severities — only errors affect passed."""
        report = ValidationReport(results=[
            ValidationResult(name="e1", passed=True, severity="error"),
            ValidationResult(name="w1", passed=False, severity="warning"),
            ValidationResult(name="i1", passed=False, severity="info"),
        ])
        assert report.passed is True
        assert len(report.errors) == 0
        assert len(report.warnings) == 1


# ── validate_config() tests ──────────────────────────────────────────────


class TestValidateConfig:
    """Tests for the validate_config function."""

    def test_returns_validation_report(self):
        """validate_config() returns a ValidationReport instance."""
        report = validate_config()
        assert isinstance(report, ValidationReport)

    def test_report_has_results(self):
        """Report contains at least one result."""
        report = validate_config()
        assert len(report.results) > 0

    def test_python_version_check_present(self):
        """Report includes a python_version check."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "python_version" in names

    def test_python_version_passes_on_modern_python(self):
        """Python version check passes on Python >= 3.9."""
        # We're running on 3.9+ so this should pass.
        report = validate_config()
        py_result = next(r for r in report.results if r.name == "python_version")
        assert py_result.passed is True

    def test_package_checks_present(self):
        """Report includes package checks for dash, flask, plotly."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "package_dash" in names
        assert "package_flask" in names
        assert "package_plotly" in names

    def test_outputs_dir_check_present(self):
        """Report includes outputs_dir check."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "outputs_dir" in names

    def test_batch_host_check_present(self):
        """Report includes batch_host check."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "batch_host" in names

    def test_idrac_user_check_present(self):
        """Report includes idrac_user check."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "idrac_user" in names

    def test_idrac_pass_check_present(self):
        """Report includes idrac_pass check."""
        report = validate_config()
        names = [r.name for r in report.results]
        assert "idrac_pass" in names

    @patch("settings.OUTPUTS_DIR", new="/nonexistent/path/xyz123")
    def test_outputs_dir_missing_is_warning(self):
        """Missing outputs dir produces a warning, not an error."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "outputs_dir")
        assert r.passed is False
        assert r.severity == "warning"

    @patch("settings.BATCH_HOST", new="")
    def test_batch_host_empty_is_warning(self):
        """Empty BATCH_HOST produces a warning."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "batch_host")
        assert r.passed is False
        assert r.severity == "warning"

    @patch("settings.BATCH_HOST", new="my-controller.local")
    def test_batch_host_configured_passes(self):
        """Configured BATCH_HOST passes validation."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "batch_host")
        assert r.passed is True

    @patch("settings.IDRAC_USER", new="admin")
    def test_idrac_user_non_default_passes(self):
        """Non-default iDRAC user passes validation."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "idrac_user")
        assert r.passed is True

    @patch("settings.IDRAC_USER", new="root")
    def test_idrac_user_default_root_warns(self):
        """Default 'root' iDRAC user produces a warning."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "idrac_user")
        assert r.passed is False
        assert r.severity == "warning"

    @patch("settings.IDRAC_PASS", new="secureP@ss!")
    def test_idrac_pass_configured_passes(self):
        """Non-default iDRAC password passes."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "idrac_pass")
        assert r.passed is True

    @patch("settings.IDRAC_PASS", new="calvin")
    def test_idrac_pass_default_calvin_warns(self):
        """Default 'calvin' password produces a warning."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "idrac_pass")
        assert r.passed is False
        assert r.severity == "warning"

    @patch("settings.IDRAC_PASS", new="")
    def test_idrac_pass_empty_warns(self):
        """Empty password produces a warning."""
        report = validate_config()
        r = next(r for r in report.results if r.name == "idrac_pass")
        assert r.passed is False

    def test_to_dict_is_serializable(self):
        """validate_config().to_dict() returns JSON-serializable data."""
        import json
        report = validate_config()
        d = report.to_dict()
        # Should not raise
        json.dumps(d)

    def test_report_consistent_total_checks(self):
        """total_checks in to_dict matches number of results."""
        report = validate_config()
        d = report.to_dict()
        assert d["total_checks"] == len(report.results)

    def test_package_missing_detected(self):
        """A missing package is properly detected as an error."""
        # Temporarily make __import__ fail for a specific package
        original_import = __builtins__.__import__ if hasattr(__builtins__, '__import__') else __import__
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "plotly":
                raise ImportError("no plotly")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=fake_import):
            report = validate_config()
            r = next(r for r in report.results if r.name == "package_plotly")
            assert r.passed is False
            assert "not installed" in r.message

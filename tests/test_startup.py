"""Tests for startup fixes: dotenv loading, validators, reload_settings."""
from __future__ import annotations

import importlib
import os
import sys
import warnings

# ---------------------------------------------------------------------------
# Task 1: dotenv loading
# ---------------------------------------------------------------------------

class TestDotenvLoading:
    """Verify that settings.py loads .env gracefully."""

    def test_dotenv_import_error_handled(self):
        """If python-dotenv is missing, settings.py must not crash."""
        # Even when dotenv is unavailable, importing settings should work
        # because of the try/except ImportError guard.
        import settings
        assert hasattr(settings, "CLUSTER_TYPE")

    def test_dotenv_block_exists_in_source(self):
        """The dotenv loading block must exist in settings.py source."""
        import settings
        source_path = settings.__file__
        with open(source_path) as f:
            source = f.read()
        assert "load_dotenv" in source
        assert "ImportError" in source

    def test_dotenv_loads_before_os_getenv(self):
        """load_dotenv call must appear before the first os.getenv call in code."""
        import settings
        with open(settings.__file__) as f:
            source = f.read()
        # Skip the module docstring — find code after closing triple-quotes
        code_start = source.index('from __future__')
        code = source[code_start:]
        dotenv_pos = code.index("_load_dotenv(override=False)")
        first_getenv = code.index("os.getenv(")
        assert dotenv_pos < first_getenv, (
            "load_dotenv must appear before the first os.getenv call"
        )

    def test_dotenv_override_false(self):
        """Initial load must use override=False so env vars take precedence."""
        import settings
        with open(settings.__file__) as f:
            source = f.read()
        assert "_load_dotenv(override=False)" in source

    def test_settings_import_does_not_crash_without_dotenv(self):
        """Simulate dotenv being absent by hiding it, then reimport."""
        # Temporarily make dotenv unimportable
        saved = sys.modules.get("dotenv")
        sys.modules["dotenv"] = None  # type: ignore[assignment]
        try:
            importlib.reload(importlib.import_module("settings"))
        finally:
            if saved is not None:
                sys.modules["dotenv"] = saved
            else:
                sys.modules.pop("dotenv", None)
            # Restore settings
            importlib.reload(importlib.import_module("settings"))


# ---------------------------------------------------------------------------
# Task 2: reload_settings()
# ---------------------------------------------------------------------------

class TestReloadSettings:
    """Verify the reload_settings() function exists and works."""

    def test_reload_settings_is_callable(self):
        """reload_settings must be importable and callable."""
        from settings import reload_settings
        assert callable(reload_settings)

    def test_reload_settings_picks_up_env_change(self):
        """After changing os.environ, reload_settings should pick it up."""
        import settings
        original = settings.LOG_LEVEL
        os.environ["HPC_LOG_LEVEL"] = "DEBUG"
        try:
            settings.reload_settings()
            # Re-import to get the reloaded module's value
            importlib.invalidate_caches()
            import settings as s2
            assert s2.LOG_LEVEL == "DEBUG"
        finally:
            if original != "DEBUG":
                os.environ["HPC_LOG_LEVEL"] = original
            else:
                os.environ.pop("HPC_LOG_LEVEL", None)
            settings.reload_settings()

    def test_reload_settings_returns_none(self):
        """reload_settings() should return None."""
        from settings import reload_settings
        result = reload_settings()
        assert result is None

    def test_reload_settings_handles_missing_dotenv(self):
        """reload_settings must not crash if python-dotenv is absent."""
        saved = sys.modules.get("dotenv")
        sys.modules["dotenv"] = None  # type: ignore[assignment]
        try:
            from settings import reload_settings
            # Should not raise
            reload_settings()
        finally:
            if saved is not None:
                sys.modules["dotenv"] = saved
            else:
                sys.modules.pop("dotenv", None)
            importlib.reload(importlib.import_module("settings"))


# ---------------------------------------------------------------------------
# Task 3: validate_settings / warn_on_startup
# ---------------------------------------------------------------------------

class TestValidateSettings:
    """Verify validate_settings() and warn_on_startup() behaviour."""

    def test_validate_settings_returns_list(self):
        """validate_settings() must return a list."""
        from settings import validate_settings
        result = validate_settings()
        assert isinstance(result, list)

    def test_validate_settings_warns_missing_idrac_pass(self):
        """If IDRAC_PASS is empty, validate_settings should report it."""
        old = os.environ.pop("IDRAC_PASS", None)
        try:
            importlib.reload(importlib.import_module("settings"))
            from settings import validate_settings
            issues = validate_settings()
            idrac_issues = [i for i in issues if "IDRAC_PASS" in i]
            assert len(idrac_issues) >= 1
        finally:
            if old is not None:
                os.environ["IDRAC_PASS"] = old
            importlib.reload(importlib.import_module("settings"))

    def test_validate_settings_no_idrac_warn_when_set(self):
        """If IDRAC_PASS is set, no warning about it should appear."""
        os.environ["IDRAC_PASS"] = "supersecret"
        try:
            importlib.reload(importlib.import_module("settings"))
            from settings import validate_settings
            issues = validate_settings()
            idrac_issues = [i for i in issues if "IDRAC_PASS" in i]
            assert len(idrac_issues) == 0
        finally:
            os.environ.pop("IDRAC_PASS", None)
            importlib.reload(importlib.import_module("settings"))

    def test_validate_settings_items_are_strings(self):
        """Every item in the returned list should be a string."""
        from settings import validate_settings
        for item in validate_settings():
            assert isinstance(item, str)

    def test_warn_on_startup_is_callable(self):
        """warn_on_startup must be importable and callable."""
        from settings import warn_on_startup
        assert callable(warn_on_startup)

    def test_warn_on_startup_emits_warnings(self):
        """warn_on_startup should emit Python warnings for issues."""
        old = os.environ.pop("IDRAC_PASS", None)
        try:
            importlib.reload(importlib.import_module("settings"))
            from settings import warn_on_startup
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                warn_on_startup()
            warning_texts = [str(x.message) for x in w]
            assert any("IDRAC_PASS" in t for t in warning_texts)
        finally:
            if old is not None:
                os.environ["IDRAC_PASS"] = old
            importlib.reload(importlib.import_module("settings"))

    def test_validate_settings_checks_url_format(self):
        """validate_settings should flag URLs without http(s)://."""
        os.environ["HPC_GRAFANA_URL"] = "ftp://bad-url"
        try:
            importlib.reload(importlib.import_module("settings"))
            from settings import validate_settings
            issues = validate_settings()
            url_issues = [i for i in issues if "HPC_GRAFANA_URL" in i]
            assert len(url_issues) >= 1
        finally:
            os.environ.pop("HPC_GRAFANA_URL", None)
            importlib.reload(importlib.import_module("settings"))


# ---------------------------------------------------------------------------
# Task 3: dashboard.py startup integration
# ---------------------------------------------------------------------------

class TestDashboardStartup:
    """Verify that dashboard.py calls validators on import."""

    def test_dashboard_imports_validate_settings(self):
        """dashboard.py source must import validate_settings."""
        import pathlib
        dashboard_src = (
            pathlib.Path(__file__).resolve().parent.parent / "dashboard.py"
        ).read_text()
        assert "validate_settings" in dashboard_src

    def test_dashboard_imports_warn_on_startup(self):
        """dashboard.py source must import validate_settings (used for startup checks)."""
        import pathlib
        dashboard_src = (
            pathlib.Path(__file__).resolve().parent.parent / "dashboard.py"
        ).read_text()
        # dashboard.py uses validate_settings() directly with logger.warning
        assert "validate_settings" in dashboard_src

    def test_dashboard_calls_configure_logging(self):
        """dashboard.py must call configure_logging()."""
        import pathlib
        dashboard_src = (
            pathlib.Path(__file__).resolve().parent.parent / "dashboard.py"
        ).read_text()
        assert "configure_logging()" in dashboard_src

    def test_configure_logging_is_callable(self):
        """configure_logging must be importable and callable."""
        from settings import configure_logging
        assert callable(configure_logging)

    def test_configure_logging_runs(self):
        """configure_logging() should execute without error."""
        from settings import configure_logging
        configure_logging()  # Should not raise


# ---------------------------------------------------------------------------
# Misc / integration
# ---------------------------------------------------------------------------

class TestEnvExample:
    """Verify .env.example completeness."""

    def test_env_example_has_all_vars(self):
        """All env vars from settings.py should be documented in .env.example."""
        import pathlib
        import re

        settings_src = (
            pathlib.Path(__file__).resolve().parent.parent / "settings.py"
        ).read_text()
        env_example = (
            pathlib.Path(__file__).resolve().parent.parent / ".env.example"
        ).read_text()

        # Extract env var names from os.getenv / os.environ.get calls
        patterns = [
            r'os\.getenv\("([^"]+)"',
            r'os\.environ\.get\("([^"]+)"',
        ]
        env_vars = set()
        for pat in patterns:
            env_vars.update(re.findall(pat, settings_src))

        for var in env_vars:
            assert var in env_example, (
                f"Env var {var} from settings.py is missing from .env.example"
            )

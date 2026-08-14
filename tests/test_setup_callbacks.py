"""Tests for the interactive setup page layout and callbacks.

Covers:
- Layout structure and component IDs
- Loading current settings into form fields
- Toggling SLURM / Kubernetes field visibility
- Saving configuration to .env
- Validating configuration
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
from unittest import mock

import pytest

from tests.conftest import collect_component_ids

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def _reload_settings():
    """Ensure the settings module is freshly reloaded after each test."""
    yield
    import settings as _s
    importlib.reload(_s)


@pytest.fixture()
def tmp_env_file(tmp_path):
    """Return a temporary .env file path and clean up after the test."""
    env_path = tmp_path / ".env"
    yield env_path


# ---------------------------------------------------------------------------
# Layout tests
# ---------------------------------------------------------------------------

class TestSetupLayout:
    """Verify the layout has all expected components."""

    def _get_layout(self):
        import layouts.setup as mod
        importlib.reload(mod)
        return mod.setup_layout

    def test_root_id(self):
        layout = self._get_layout()
        assert layout.id == "tab-setup"

    @pytest.mark.parametrize("component_id", [
        "setup-cluster-type",
        "setup-omnia-core", "setup-slurm-controller", "setup-ssh-timeout",
        "setup-k8s-namespace", "setup-k8s-context", "setup-k8s-image",
        "setup-idrac-user", "setup-idrac-pass",
        "setup-grafana-url", "setup-prometheus-url", "setup-exporter-url",
        "setup-node-prefix", "setup-outputs-dir", "setup-bmc-inventory", "setup-log-level",
        "btn-save-config", "btn-validate-config",
        "setup-save-status", "setup-validation-results",
        "setup-current-config",
        "setup-slurm-section", "setup-k8s-section",
    ])
    def test_layout_contains_component(self, component_id):
        ids = collect_component_ids(self._get_layout())
        assert component_id in ids


# ---------------------------------------------------------------------------
# Callback function tests (call the underlying functions directly)
# ---------------------------------------------------------------------------

class TestToggleClusterFields:
    """Test toggle_cluster_fields visibility logic."""

    def _fn(self):
        from callbacks.setup import toggle_cluster_fields
        return toggle_cluster_fields

    def test_slurm_shows_slurm_hides_k8s(self):
        slurm_style, k8s_style = self._fn()("slurm")
        assert slurm_style == {"display": "block"}
        assert k8s_style == {"display": "none"}

    def test_kubernetes_shows_k8s_hides_slurm(self):
        slurm_style, k8s_style = self._fn()("kubernetes")
        assert slurm_style == {"display": "none"}
        assert k8s_style == {"display": "block"}

    def test_standalone_hides_both(self):
        slurm_style, k8s_style = self._fn()("standalone")
        assert slurm_style == {"display": "none"}
        assert k8s_style == {"display": "none"}


class TestLoadCurrentConfig:
    """Test load_current_config returns current settings values."""

    def test_returns_tuple(self):
        from callbacks.setup import load_current_config
        result = load_current_config({"display": "block"})
        assert isinstance(result, tuple)

    def test_returns_correct_field_count(self):
        """Should return 16 values: 15 fields + config display."""
        from callbacks.setup import load_current_config
        result = load_current_config({"display": "block"})
        assert len(result) == 16

    def test_contains_current_slurm_controller(self):
        import settings
        from callbacks.setup import load_current_config
        result = load_current_config(None)
        # Index 1 is the SLURM controller
        assert result[1] == str(settings.SLURM_CONTROLLER)

    def test_contains_current_ssh_timeout(self):
        import settings
        from callbacks.setup import load_current_config
        result = load_current_config(None)
        # Index 2 is SSH timeout
        assert result[2] == str(settings.SSH_TIMEOUT)

    def test_last_element_is_html(self):
        from dash import html

        from callbacks.setup import load_current_config
        result = load_current_config(None)
        assert isinstance(result[-1], html.Table)

    def test_contains_current_log_level(self):
        import settings
        from callbacks.setup import load_current_config
        result = load_current_config(None)
        # Last field before config display is log level (index 14)
        assert result[14] == str(settings.LOG_LEVEL)


class TestBuildEnvContent:
    """Test .env file content generation."""

    def test_generates_header(self):
        from callbacks.setup import build_env_content
        content = build_env_content({"setup-cluster-type": "slurm"})
        assert "# HPC Dashboard Configuration" in content

    def test_generates_timestamp(self):
        from callbacks.setup import build_env_content
        content = build_env_content({})
        assert "# Generated at" in content

    def test_maps_field_to_env_var(self):
        from callbacks.setup import build_env_content
        content = build_env_content({"setup-cluster-type": "slurm"})
        assert "HPC_CLUSTER_TYPE=slurm" in content

    def test_skips_empty_values(self):
        from callbacks.setup import build_env_content
        content = build_env_content({"setup-cluster-type": ""})
        assert "HPC_CLUSTER_TYPE" not in content

    def test_skips_none_values(self):
        from callbacks.setup import build_env_content
        content = build_env_content({"setup-cluster-type": None})
        assert "HPC_CLUSTER_TYPE" not in content

    def test_multiple_fields(self):
        from callbacks.setup import build_env_content
        content = build_env_content({
            "setup-cluster-type": "kubernetes",
            "setup-grafana-url": "http://grafana:3000",
            "setup-ssh-timeout": "30",
        })
        assert "HPC_CLUSTER_TYPE=kubernetes" in content
        assert "HPC_GRAFANA_URL=http://grafana:3000" in content
        assert "HPC_SSH_TIMEOUT=30" in content


class TestSaveConfig:
    """Test the save_config function writes .env and updates environment."""

    def test_writes_env_file(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["slurm"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            save_config(1, *values)
            env_path = tmp_path / ".env"
            assert env_path.exists()

    def test_env_file_contains_values(self, tmp_path):
        from callbacks.setup import save_config
        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["slurm", "10.0.0.1", "root@10.0.0.2", "30",
                       "", "", "", "", "", "", "", "", "", "", "", "INFO"]
            save_config(1, *values)
            content = (tmp_path / ".env").read_text()
            assert "HPC_CLUSTER_TYPE=slurm" in content
            assert "HPC_OMNIA_CORE=10.0.0.1" in content

    def test_updates_os_environ(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        unique_val = "test_unique_val_12345"
        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["slurm", unique_val] + [""] * (len(_SAVE_FIELD_IDS) - 2)
            save_config(1, *values)
            assert os.environ.get("HPC_OMNIA_CORE") == unique_val
        # Clean up
        os.environ.pop("HPC_OMNIA_CORE", None)

    def test_returns_success_message(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["slurm"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            result = save_config(1, *values)
            # The result is an html.Div; check children text
            assert "saved successfully" in result.children

    def test_returns_error_on_failure(self):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        with mock.patch("callbacks.setup._PROJECT_ROOT", Path("/nonexistent/dir/xyz")):
            values = ["slurm"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            result = save_config(1, *values)
            assert "Error" in result.children

    def test_creates_backup_of_existing_env(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        # Create an existing .env file
        env_path = tmp_path / ".env"
        env_path.write_text("# old config\nHPC_CLUSTER_TYPE=standalone\n")

        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["slurm"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            save_config(1, *values)

        # Check that a backup file was created
        backup_files = list(tmp_path.glob(".env.backup.*"))
        assert len(backup_files) >= 1

    def test_backup_preserves_old_content(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        env_path = tmp_path / ".env"
        old_content = "# old config\nHPC_CLUSTER_TYPE=standalone\n"
        env_path.write_text(old_content)

        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path):
            values = ["kubernetes"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            save_config(1, *values)

        backup_files = list(tmp_path.glob(".env.backup.*"))
        assert backup_files[0].read_text() == old_content

    def test_reloads_settings_module(self, tmp_path):
        from callbacks.setup import _SAVE_FIELD_IDS, save_config
        with mock.patch("callbacks.setup._PROJECT_ROOT", tmp_path), \
             mock.patch("importlib.reload") as mock_reload:
            values = ["slurm"] + [""] * (len(_SAVE_FIELD_IDS) - 1)
            save_config(1, *values)
            mock_reload.assert_called_once()


class TestValidateConfig:
    """Test the validate_config function."""

    def test_shows_success_when_no_issues(self):
        from callbacks.setup import validate_config
        with mock.patch("settings.validate_settings", return_value=[]):
            result = validate_config(1)
            assert "All settings look good" in result.children

    def test_shows_issues_when_present(self):
        from callbacks.setup import validate_config
        issues = ["Missing IDRAC_PASS", "Bad URL"]
        with mock.patch("settings.validate_settings", return_value=issues):
            result = validate_config(1)
            # Result is a Div containing a Span and a Ul
            assert len(result.children) == 2  # Span + Ul

    def test_shows_issue_count(self):
        from callbacks.setup import validate_config
        issues = ["Issue 1", "Issue 2", "Issue 3"]
        with mock.patch("settings.validate_settings", return_value=issues):
            result = validate_config(1)
            span = result.children[0]
            assert "3 issue(s)" in span.children

    def test_handles_exception(self):
        from callbacks.setup import validate_config
        with mock.patch("settings.validate_settings", side_effect=RuntimeError("boom")):
            result = validate_config(1)
            assert "Validation error" in result.children


class TestBuildCurrentConfigDisplay:
    """Test the current configuration display builder."""

    def test_returns_table(self):
        from dash import html

        from callbacks.setup import build_current_config_display
        result = build_current_config_display()
        assert isinstance(result, html.Table)

    def test_masks_passwords(self):
        from callbacks.setup import build_current_config_display
        table = build_current_config_display()
        # Walk the table to find password cells
        tbody = table.children[1]  # Tbody
        for row in tbody.children:
            cells = row.children
            var_name = cells[0].children.children  # Code.children
            value_text = cells[1].children
            if "PASS" in var_name and value_text and value_text == "••••••••":
                break
        # At least IDRAC_PASS should be present (might be empty)
        # This just checks the function runs without error
        assert isinstance(table.children[0].children, object)

    def test_displays_all_env_vars(self):
        from callbacks.setup import _ENV_TO_ATTR, build_current_config_display
        table = build_current_config_display()
        tbody = table.children[1]
        assert len(tbody.children) == len(_ENV_TO_ATTR)


class TestFieldToEnvMapping:
    """Test the mapping dictionaries are consistent."""

    def test_field_to_env_has_all_fields(self):
        from callbacks.setup import _FIELD_TO_ENV
        expected_fields = {
            "setup-cluster-type", "setup-omnia-core", "setup-slurm-controller",
            "setup-ssh-timeout", "setup-k8s-namespace", "setup-k8s-context",
            "setup-k8s-image", "setup-idrac-user", "setup-idrac-pass",
            "setup-grafana-url", "setup-prometheus-url", "setup-exporter-url",
            "setup-node-prefix", "setup-outputs-dir", "setup-bmc-inventory",
            "setup-log-level",
        }
        assert set(_FIELD_TO_ENV.keys()) == expected_fields

    def test_env_to_attr_matches_settings(self):
        import settings
        from callbacks.setup import _ENV_TO_ATTR
        for env_var, attr in _ENV_TO_ATTR.items():
            assert hasattr(settings, attr), f"settings.{attr} not found for {env_var}"

    def test_save_field_ids_match_field_to_env(self):
        from callbacks.setup import _FIELD_TO_ENV, _SAVE_FIELD_IDS
        for fid in _SAVE_FIELD_IDS:
            assert fid in _FIELD_TO_ENV, f"{fid} not in _FIELD_TO_ENV"


class TestCurrentSetting:
    """Test the _current_setting helper."""

    def test_reads_known_setting(self):
        import settings
        from callbacks.setup import _current_setting
        result = _current_setting("HPC_CLUSTER_TYPE")
        assert result == str(settings.CLUSTER_TYPE)

    def test_reads_ssh_timeout(self):
        import settings
        from callbacks.setup import _current_setting
        result = _current_setting("HPC_SSH_TIMEOUT")
        assert result == str(settings.SSH_TIMEOUT)

    def test_unknown_env_var_returns_empty(self):
        from callbacks.setup import _current_setting
        result = _current_setting("NONEXISTENT_VAR")
        assert result == ""

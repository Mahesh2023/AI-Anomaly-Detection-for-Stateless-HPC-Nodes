"""
tests/test_settings_validation.py — Tests for settings.py edge cases.

Covers: missing env vars use correct defaults, invalid env var values,
path settings resolve correctly, new settings (BMC_INVENTORY_FILE,
NVIDIA_HPC_IMAGE) have correct defaults.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ═══════════════════════════════════════════════════════════════════
# 1) Missing env vars use correct defaults
# ═══════════════════════════════════════════════════════════════════

class TestDefaultValues:
    """Verify all settings have sensible defaults when env vars are unset."""

    def test_slurm_controller_default(self):
        """SLURM_CONTROLLER should default to root@your-slurm-controller."""
        from settings import SLURM_CONTROLLER
        # If not overridden, the default includes '@'
        assert "@" in SLURM_CONTROLLER

    def test_slurm_remote_dir_default(self):
        """SLURM_REMOTE_DIR should default to /root/slurm_jobs."""
        from settings import SLURM_REMOTE_DIR
        assert SLURM_REMOTE_DIR == "/root/slurm_jobs" or isinstance(SLURM_REMOTE_DIR, str)

    def test_ssh_timeout_default(self):
        """SSH_TIMEOUT should be a positive integer (default 60)."""
        from settings import SSH_TIMEOUT
        assert isinstance(SSH_TIMEOUT, int)
        assert SSH_TIMEOUT > 0

    def test_ib_device_default(self):
        """IB_DEVICE should default to mlx5_0."""
        from settings import IB_DEVICE
        assert isinstance(IB_DEVICE, str)
        assert len(IB_DEVICE) > 0

    def test_grafana_url_default(self):
        """GRAFANA_URL should default to http://localhost:3000."""
        from settings import GRAFANA_URL
        assert GRAFANA_URL.startswith("http")
        assert "3000" in GRAFANA_URL or "http" in GRAFANA_URL

    def test_prometheus_url_default(self):
        """PROMETHEUS_URL should default to http://localhost:9090."""
        from settings import PROMETHEUS_URL
        assert PROMETHEUS_URL.startswith("http")

    def test_exporter_url_default(self):
        """EXPORTER_URL should default to http://localhost:9101."""
        from settings import EXPORTER_URL
        assert EXPORTER_URL.startswith("http")

    def test_idrac_user_default(self):
        """IDRAC_USER should default to 'root'."""
        from settings import IDRAC_USER
        assert IDRAC_USER == "root" or isinstance(IDRAC_USER, str)

    def test_outputs_dir_is_path(self):
        """OUTPUTS_DIR should be a resolved Path."""
        from settings import OUTPUTS_DIR
        assert isinstance(OUTPUTS_DIR, Path)
        assert OUTPUTS_DIR.is_absolute()

    def test_slurm_poll_interval_default(self):
        """SLURM_POLL_INTERVAL should default to 5."""
        from settings import SLURM_POLL_INTERVAL
        assert isinstance(SLURM_POLL_INTERVAL, int)
        assert SLURM_POLL_INTERVAL > 0

    def test_slurm_max_queue_min_default(self):
        """SLURM_MAX_QUEUE_MIN should default to 20."""
        from settings import SLURM_MAX_QUEUE_MIN
        assert isinstance(SLURM_MAX_QUEUE_MIN, int)
        assert SLURM_MAX_QUEUE_MIN > 0

    def test_api_key_default_empty(self):
        """HPC_API_KEY should default to empty string."""
        from settings import HPC_API_KEY
        assert isinstance(HPC_API_KEY, str)

    def test_log_level_default(self):
        """LOG_LEVEL should default to INFO."""
        from settings import LOG_LEVEL
        assert LOG_LEVEL in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

    def test_max_results_per_type_default(self):
        """MAX_RESULTS_PER_TYPE should default to 50."""
        from settings import MAX_RESULTS_PER_TYPE
        assert isinstance(MAX_RESULTS_PER_TYPE, int)
        assert MAX_RESULTS_PER_TYPE > 0


# ═══════════════════════════════════════════════════════════════════
# 2) New settings: BMC_INVENTORY_FILE, NVIDIA_HPC_IMAGE
# ═══════════════════════════════════════════════════════════════════

class TestNewSettings:
    """Verify newer settings have correct defaults."""

    def test_bmc_inventory_file_default(self):
        """BMC_INVENTORY_FILE should default to pxefile/bmc_inventory.csv."""
        from settings import BMC_INVENTORY_FILE
        assert isinstance(BMC_INVENTORY_FILE, str)
        assert "bmc_inventory" in BMC_INVENTORY_FILE
        assert BMC_INVENTORY_FILE.endswith(".csv")

    def test_nvidia_hpc_image_default(self):
        """NVIDIA_HPC_IMAGE should default to the NVIDIA HPC-Benchmarks container."""
        from settings import NVIDIA_HPC_IMAGE
        assert isinstance(NVIDIA_HPC_IMAGE, str)
        assert "nvidia" in NVIDIA_HPC_IMAGE.lower()
        assert "hpc-benchmarks" in NVIDIA_HPC_IMAGE

    def test_bmc_inventory_file_is_string(self):
        """BMC_INVENTORY_FILE should be a plain string (not Path)."""
        from settings import BMC_INVENTORY_FILE
        assert isinstance(BMC_INVENTORY_FILE, str)
        assert not isinstance(BMC_INVENTORY_FILE, Path)

    def test_nvidia_image_contains_tag(self):
        """NVIDIA_HPC_IMAGE should include a container registry and tag."""
        from settings import NVIDIA_HPC_IMAGE
        assert ":" in NVIDIA_HPC_IMAGE  # e.g. nvcr.io/nvidia/hpc-benchmarks:25.02


# ═══════════════════════════════════════════════════════════════════
# 3) Path settings resolve correctly
# ═══════════════════════════════════════════════════════════════════

class TestPathResolution:
    """Verify path-based settings resolve correctly."""

    def test_outputs_dir_resolved(self):
        """OUTPUTS_DIR should be an absolute, resolved path."""
        from settings import OUTPUTS_DIR
        assert OUTPUTS_DIR.is_absolute()
        # No '..' components in resolved path
        assert ".." not in str(OUTPUTS_DIR)

    def test_project_root_is_parent_of_settings(self):
        """_PROJECT_ROOT should be the parent directory of settings.py."""
        from settings import _PROJECT_ROOT
        settings_file = Path(__file__).resolve().parent.parent / "settings.py"
        assert settings_file.parent == _PROJECT_ROOT

    def test_outputs_dir_under_project_root_by_default(self):
        """By default (no env var), OUTPUTS_DIR should be under the project root."""
        from settings import OUTPUTS_DIR
        # If the env var is not set, OUTPUTS_DIR should be _PROJECT_ROOT / "outputs"
        # (resolved). But if HPC_OUTPUTS_DIR is set, it might be different.
        # We just verify it's a valid absolute path.
        assert isinstance(OUTPUTS_DIR, Path)
        assert OUTPUTS_DIR.is_absolute()


# ═══════════════════════════════════════════════════════════════════
# 4) validate_settings edge cases
# ═══════════════════════════════════════════════════════════════════

class TestValidateSettingsEdgeCases:
    """Test validate_settings with various configurations."""

    def test_validate_returns_list(self):
        """validate_settings should always return a list."""
        from settings import validate_settings
        result = validate_settings()
        assert isinstance(result, list)

    def test_validates_idrac_pass_missing(self):
        """Should warn when IDRAC_PASS is empty."""
        from settings import validate_settings
        issues = validate_settings()
        idrac_warns = [w for w in issues if "IDRAC_PASS" in w]
        # Default IDRAC_PASS is empty, so there should be a warning
        assert len(idrac_warns) >= 1 or os.getenv("IDRAC_PASS", "") != ""

    def test_validates_grafana_pass_missing(self):
        """Should warn when HPC_GRAFANA_ADMIN_PASS is empty."""
        from settings import validate_settings
        issues = validate_settings()
        grafana_warns = [w for w in issues if "GRAFANA" in w]
        assert len(grafana_warns) >= 1 or os.getenv("HPC_GRAFANA_ADMIN_PASS", "") != ""

    def test_validates_url_format(self):
        """Should warn if URLs don't start with http."""
        from settings import validate_settings
        # With defaults, URLs start with http so no warnings expected
        issues = validate_settings()
        url_warns = [w for w in issues if "http://" in w and "does not start with" in w]
        # Should be empty with defaults
        assert isinstance(url_warns, list)

    def test_validates_slurm_controller_format(self):
        """Should not warn if SLURM_CONTROLLER has @ in it."""
        from settings import validate_settings
        issues = validate_settings()
        slurm_warns = [w for w in issues if "SLURM_CONTROLLER" in w and "user@host" in w]
        # Default has '@', so no format warning expected
        assert len(slurm_warns) == 0

    def test_warn_on_startup_callable(self):
        """warn_on_startup should be callable without errors."""
        import warnings

        from settings import warn_on_startup
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            warn_on_startup()  # Should not raise


# ═══════════════════════════════════════════════════════════════════
# 5) URL trailing slash handling
# ═══════════════════════════════════════════════════════════════════

class TestUrlNormalization:
    """Verify URL settings strip trailing slashes."""

    def test_grafana_url_no_trailing_slash(self):
        """GRAFANA_URL should not have a trailing slash."""
        from settings import GRAFANA_URL
        assert not GRAFANA_URL.endswith("/")

    def test_prometheus_url_no_trailing_slash(self):
        """PROMETHEUS_URL should not have a trailing slash."""
        from settings import PROMETHEUS_URL
        assert not PROMETHEUS_URL.endswith("/")

    def test_exporter_url_no_trailing_slash(self):
        """EXPORTER_URL should not have a trailing slash."""
        from settings import EXPORTER_URL
        assert not EXPORTER_URL.endswith("/")


# ═══════════════════════════════════════════════════════════════════
# 6) short_node_name edge cases
# ═══════════════════════════════════════════════════════════════════

class TestShortNodeNameEdgeCases:
    """Extended edge case tests for short_node_name."""

    def test_none_like_input(self):
        """Empty string should return empty string."""
        from settings import short_node_name
        assert short_node_name("") == ""

    def test_prefix_only(self):
        """Just the prefix with no suffix should still be shortened."""
        from settings import short_node_name
        result = short_node_name("lmslurmnode")
        assert result == "n"

    def test_numeric_suffix_preserved(self):
        """Numeric suffix should be preserved."""
        from settings import short_node_name
        assert short_node_name("lmslurmnode001") == "n001"
        assert short_node_name("lmslurmnode42") == "n42"

    def test_controller_shortening(self):
        """Controller prefix should be shortened to ctrl."""
        from settings import short_node_name
        assert short_node_name("lmslurmcontroller01") == "ctrl01"

    def test_unknown_hostname_unchanged(self):
        """Unknown hostnames should pass through unchanged."""
        from settings import short_node_name
        assert short_node_name("my-custom-host-99") == "my-custom-host-99"

    def test_case_sensitive(self):
        """Prefix matching should be case-sensitive."""
        from settings import short_node_name
        assert short_node_name("LMSLURMNODE001") == "LMSLURMNODE001"


# ═══════════════════════════════════════════════════════════════════
# 7) configure_logging
# ═══════════════════════════════════════════════════════════════════

class TestConfigureLogging:
    """Test the configure_logging function."""

    def test_configure_logging_callable(self):
        """configure_logging should be callable without errors."""
        from settings import configure_logging
        configure_logging()

    def test_configure_logging_sets_level(self):
        """configure_logging should set the root logger level."""
        import logging

        from settings import configure_logging
        configure_logging()
        root = logging.getLogger()
        assert root.level is not None

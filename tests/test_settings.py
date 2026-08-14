"""
tests/test_settings.py — Tests for settings.py.

Covers: short_node_name and default constant values.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from settings import (
    _PREFIX_MAP,
    EXPORTER_URL,
    GRAFANA_URL,
    IB_DEVICE,
    IDRAC_USER,
    OUTPUTS_DIR,
    PROMETHEUS_URL,
    SLURM_CONTROLLER,
    SLURM_MAX_QUEUE_MIN,
    SLURM_POLL_INTERVAL,
    SLURM_REMOTE_DIR,
    SSH_TIMEOUT,
    short_node_name,
    validate_settings,
)

# =====================================================================
# short_node_name
# =====================================================================

class TestShortNodeName:
    """Tests for the short_node_name helper."""

    def test_slurm_node(self):
        """lmslurmnode003 -> n003."""
        assert short_node_name("lmslurmnode003") == "n003"

    def test_slurm_node_double_digit(self):
        """lmslurmnode42 -> n42."""
        assert short_node_name("lmslurmnode42") == "n42"

    def test_slurm_node_triple_digit(self):
        """lmslurmnode128 -> n128."""
        assert short_node_name("lmslurmnode128") == "n128"

    def test_controller(self):
        """lmslurmcontroller01 -> ctrl01."""
        assert short_node_name("lmslurmcontroller01") == "ctrl01"

    def test_compiler(self):
        """lmcompiler02 -> comp02."""
        assert short_node_name("lmcompiler02") == "comp02"

    def test_login(self):
        """lmlogin01 -> login01."""
        assert short_node_name("lmlogin01") == "login01"

    def test_unknown_prefix(self):
        """Node without a known prefix should be returned unchanged."""
        assert short_node_name("unknown-host") == "unknown-host"

    def test_empty_string(self):
        """Empty string should return empty string."""
        assert short_node_name("") == ""

    def test_bare_prefix(self):
        """The bare prefix without a suffix should still be shortened."""
        assert short_node_name("lmslurmnode") == "n"

    def test_case_sensitive(self):
        """Prefixes are case-sensitive -- LMSLURMNODE should not match."""
        assert short_node_name("LMSLURMNODE001") == "LMSLURMNODE001"

    def test_prefix_map_coverage(self):
        """Every entry in _PREFIX_MAP should work."""
        for prefix, abbrev in _PREFIX_MAP:
            result = short_node_name(f"{prefix}99")
            assert result == f"{abbrev}99", f"Failed for prefix={prefix}"

    def test_partial_prefix_no_match(self):
        """A string that is a prefix of a prefix should NOT match."""
        assert short_node_name("lmslurm") == "lmslurm"


# =====================================================================
# Defaults
# =====================================================================

class TestDefaults:
    """Verify all constants have sensible values."""

    def test_slurm_controller_format(self):
        """SLURM_CONTROLLER should look like user@host."""
        assert "@" in SLURM_CONTROLLER

    def test_slurm_remote_dir(self):
        """SLURM_REMOTE_DIR should be a non-empty string."""
        assert isinstance(SLURM_REMOTE_DIR, str) and len(SLURM_REMOTE_DIR) > 0

    def test_ssh_timeout_positive(self):
        """SSH_TIMEOUT should be a positive integer."""
        assert isinstance(SSH_TIMEOUT, int) and SSH_TIMEOUT > 0

    def test_ib_device_non_empty(self):
        """IB_DEVICE should be a non-empty string."""
        assert isinstance(IB_DEVICE, str) and len(IB_DEVICE) > 0

    def test_grafana_url_format(self):
        """GRAFANA_URL should start with http."""
        assert GRAFANA_URL.startswith("http")

    def test_prometheus_url_format(self):
        """PROMETHEUS_URL should start with http."""
        assert PROMETHEUS_URL.startswith("http")

    def test_exporter_url_format(self):
        """EXPORTER_URL should start with http."""
        assert EXPORTER_URL.startswith("http")

    def test_idrac_user_non_empty(self):
        """IDRAC_USER should default to a non-empty string."""
        assert isinstance(IDRAC_USER, str) and len(IDRAC_USER) > 0

    def test_outputs_dir_is_path(self):
        """OUTPUTS_DIR should be a Path object."""
        assert isinstance(OUTPUTS_DIR, Path)

    def test_poll_interval_positive(self):
        """SLURM_POLL_INTERVAL should be a positive integer."""
        assert isinstance(SLURM_POLL_INTERVAL, int) and SLURM_POLL_INTERVAL > 0

    def test_max_queue_min_positive(self):
        """SLURM_MAX_QUEUE_MIN should be a positive integer."""
        assert isinstance(SLURM_MAX_QUEUE_MIN, int) and SLURM_MAX_QUEUE_MIN > 0

    def test_prefix_map_non_empty(self):
        """_PREFIX_MAP should have at least one entry."""
        assert len(_PREFIX_MAP) >= 1
        for long, short in _PREFIX_MAP:
            assert isinstance(long, str) and len(long) > 0
            assert isinstance(short, str) and len(short) > 0


# =====================================================================
# validate_settings
# =====================================================================

class TestValidateSettings:
    """Tests for validate_settings function."""

    def test_returns_list(self):
        """validate_settings should return a list."""
        result = validate_settings()
        assert isinstance(result, list)

    def test_warns_on_empty_idrac_pass(self):
        """Should warn when IDRAC_PASS is empty (default)."""
        warnings = validate_settings()
        assert any("IDRAC_PASS" in w for w in warnings)

"""
Tests for checks/ modules — networking, os_system, storage, and the runner.

Covers:
  checks.helpers      — PASS/FAIL/WARN/SKIP constants, _item helper
  checks.networking   — check_networking with mocked SSH
  checks.os_system    — check_os_system with mocked SSH
  checks.storage      — check_storage with mocked SSH
  checks.__init__     — run_all_checks orchestrator
"""

from unittest.mock import patch

# ═══════════════════════════════════════════════════════════════════════════
# checks/helpers.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestHelpers:
    """Tests for checks.helpers constants and _item function."""

    def test_constants_defined(self):
        from checks.helpers import FAIL, PASS, SKIP, WARN
        assert PASS == "pass"
        assert FAIL == "fail"
        assert WARN == "warn"
        assert SKIP == "skip"

    def test_item_returns_dict(self):
        from checks.helpers import _item
        result = _item("test check", "pass", "all good")
        assert result == {"name": "test check", "status": "pass", "detail": "all good"}

    def test_item_default_detail(self):
        from checks.helpers import _item
        result = _item("name", "fail")
        assert result["detail"] == ""


# ═══════════════════════════════════════════════════════════════════════════
# checks/networking.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestCheckNetworking:
    """Tests for checks.networking.check_networking with mocked SSH."""

    def _mock_ssh_run(self, cmd, **kwargs):
        """Simulate SSH responses for networking checks."""
        if "ip -br link" in cmd:
            return (0, "eth0 UP\neth1 UP\nlo UP\n", "")
        if "google.com" in cmd:
            return (0, "200", "")
        if "df -h /opt/omnia" in cmd:
            return (0, "nfs-server:/export /opt/omnia nfs4 1.0T\n", "")
        if "ping" in cmd:
            return (0, "ok", "")
        if "network_spec.yml" in cmd and "test -f" in cmd:
            return (0, "exists", "")
        if "network_spec.yml" in cmd and "grep" in cmd:
            return (0, "admin_network: 10.0.0.0/24\n", "")
        return (0, "", "")

    def test_returns_title_and_items(self):
        from checks.networking import check_networking
        with patch("checks.networking.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.networking.get_slurm_nodes", return_value=["n1", "n2"]), \
             patch("checks.networking.ssh_run_parallel", return_value={
                 "n1": (0, "nfs4 mount", ""), "n2": (0, "nfs4 mount", "")}), \
             patch("checks.networking.get_bmc_mapping", return_value=[
                 {"bmc_ip": "10.0.0.100"}]):
            title, items = check_networking()
            assert title == "Networking Requirements"
            assert isinstance(items, list)
            assert len(items) >= 3

    def test_all_items_have_status(self):
        from checks.networking import check_networking
        with patch("checks.networking.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.networking.get_slurm_nodes", return_value=["n1"]), \
             patch("checks.networking.ssh_run_parallel", return_value={
                 "n1": (0, "nfs mount", "")}), \
             patch("checks.networking.get_bmc_mapping", return_value=[]):
            _, items = check_networking()
            for item in items:
                assert "status" in item
                assert item["status"] in ("pass", "fail", "warn", "skip")

    def test_dual_nic_detected(self):
        from checks.networking import check_networking
        with patch("checks.networking.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.networking.get_slurm_nodes", return_value=[]), \
             patch("checks.networking.ssh_run_parallel", return_value={}), \
             patch("checks.networking.get_bmc_mapping", return_value=[]):
            _, items = check_networking()
            nic_item = next(i for i in items if "dual NIC" in i["name"])
            assert nic_item["status"] == "pass"

    def test_single_nic_warns(self):
        from checks.networking import check_networking

        def ssh_one_nic(cmd, **kwargs):
            if "ip -br link" in cmd:
                # After grep -v lo, only one NIC remains
                return (0, "eth0 UP\n", "")
            return self._mock_ssh_run(cmd, **kwargs)

        with patch("checks.networking.ssh_run", side_effect=ssh_one_nic), \
             patch("checks.networking.get_slurm_nodes", return_value=[]), \
             patch("checks.networking.ssh_run_parallel", return_value={}), \
             patch("checks.networking.get_bmc_mapping", return_value=[]):
            _, items = check_networking()
            nic_item = next(i for i in items if "dual NIC" in i["name"])
            assert nic_item["status"] == "warn"


# ═══════════════════════════════════════════════════════════════════════════
# checks/os_system.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestCheckOsSystem:
    """Tests for checks.os_system.check_os_system with mocked SSH."""

    def _mock_ssh_run(self, cmd, **kwargs):
        """Simulate SSH responses for OS checks."""
        if "redhat-release" in cmd:
            return (0, "Red Hat Enterprise Linux release 10.0 (Coughlan)\n", "")
        if "gnome-session" in cmd:
            return (0, "gnome-session-44.0-1.el10.x86_64\n", "")
        if "google.com" in cmd:
            return (0, "200", "")
        if "mount | grep nfs" in cmd:
            return (0, "nfs-server:/export on /opt/omnia type nfs4\n", "")
        if "hostname -f" in cmd:
            return (0, "oim.cluster.local\n", "")
        if "chronyc" in cmd:
            return (0, "System clock is synchronized\n", "")
        if "id_rsa" in cmd:
            return (0, "key_exists\n", "")
        return (0, "", "")

    def test_returns_title_and_items(self):
        from checks.os_system import check_os_system
        with patch("checks.os_system.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.os_system.get_bmc_mapping", return_value=[]), \
             patch("checks.os_system.get_slurm_nodes", return_value=["n1"]):
            title, items = check_os_system()
            assert title == "OS & System"
            assert isinstance(items, list)
            assert len(items) >= 4

    def test_rhel_detected(self):
        from checks.os_system import check_os_system
        with patch("checks.os_system.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.os_system.get_bmc_mapping", return_value=[]), \
             patch("checks.os_system.get_slurm_nodes", return_value=[]):
            _, items = check_os_system()
            rhel_item = next(i for i in items if "RHEL" in i["name"])
            assert rhel_item["status"] == "pass"

    def test_fqdn_valid(self):
        from checks.os_system import check_os_system
        with patch("checks.os_system.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.os_system.get_bmc_mapping", return_value=[]), \
             patch("checks.os_system.get_slurm_nodes", return_value=[]):
            _, items = check_os_system()
            fqdn_item = next(i for i in items if "FQDN" in i["name"])
            assert fqdn_item["status"] == "pass"
            assert "oim.cluster.local" in fqdn_item["detail"]

    def test_ssh_key_detected(self):
        from checks.os_system import check_os_system
        with patch("checks.os_system.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.os_system.get_bmc_mapping", return_value=[]), \
             patch("checks.os_system.get_slurm_nodes", return_value=[]):
            _, items = check_os_system()
            key_item = next(i for i in items if "SSH key" in i["name"])
            assert key_item["status"] == "pass"

    def test_all_items_have_correct_structure(self):
        from checks.os_system import check_os_system
        with patch("checks.os_system.ssh_run", side_effect=self._mock_ssh_run), \
             patch("checks.os_system.get_bmc_mapping", return_value=[]), \
             patch("checks.os_system.get_slurm_nodes", return_value=["n1", "n2"]):
            _, items = check_os_system()
            for item in items:
                assert "name" in item
                assert "status" in item
                assert "detail" in item


# ═══════════════════════════════════════════════════════════════════════════
# checks/storage.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestCheckStorage:
    """Tests for checks.storage.check_storage with mocked SSH."""

    def _mock_ssh_run(self, cmd, **kwargs):
        """Simulate SSH responses for storage checks."""
        if "df -BG /opt/omnia" in cmd and "awk '{print $2}'" in cmd:
            return (0, "1000G\n", "")
        if "df -BG /opt/omnia" in cmd and "awk '{print $4}'" in cmd:
            return (0, "750G\n", "")
        if "showmount" in cmd or "exportfs" in cmd:
            return (0, "/opt/omnia *(rw,sync,no_root_squash,no_subtree_check)\n", "")
        if "stat -c" in cmd:
            return (0, "755\n", "")
        if "ls -la /opt/omnia" in cmd:
            return (0, "drwxr-xr-x 5 root root 4096 Jan 15 10:00 .\n", "")
        if ".precheck_test" in cmd:
            return (0, "writable\n", "")
        return (0, "", "")

    def test_returns_title_and_items(self):
        from checks.storage import check_storage
        with patch("checks.storage.ssh_run", side_effect=self._mock_ssh_run):
            title, items = check_storage()
            assert title == "Storage Requirements"
            assert isinstance(items, list)
            assert len(items) >= 4

    def test_nfs_size_passes(self):
        from checks.storage import check_storage
        with patch("checks.storage.ssh_run", side_effect=self._mock_ssh_run):
            _, items = check_storage()
            nfs_item = next(i for i in items if ">=500GB" in i["name"])
            assert nfs_item["status"] == "pass"
            assert "1000GB" in nfs_item["detail"]

    def test_nfs_size_too_small(self):
        from checks.storage import check_storage

        def small_ssh(cmd, **kwargs):
            if "df -BG /opt/omnia" in cmd and "awk '{print $2}'" in cmd:
                return (0, "200G\n", "")
            return self._mock_ssh_run(cmd, **kwargs)

        with patch("checks.storage.ssh_run", side_effect=small_ssh):
            _, items = check_storage()
            nfs_item = next(i for i in items if ">=500GB" in i["name"])
            assert nfs_item["status"] == "warn"

    def test_permissions_755(self):
        from checks.storage import check_storage
        with patch("checks.storage.ssh_run", side_effect=self._mock_ssh_run):
            _, items = check_storage()
            perm_item = next(i for i in items if "755" in i["name"])
            assert perm_item["status"] == "pass"

    def test_writable_check(self):
        from checks.storage import check_storage
        with patch("checks.storage.ssh_run", side_effect=self._mock_ssh_run):
            _, items = check_storage()
            write_item = next(i for i in items if "writable" in i["name"])
            assert write_item["status"] == "pass"

    def test_all_items_valid_structure(self):
        from checks.storage import check_storage
        with patch("checks.storage.ssh_run", side_effect=self._mock_ssh_run):
            _, items = check_storage()
            for item in items:
                assert "name" in item
                assert "status" in item
                assert item["status"] in ("pass", "fail", "warn", "skip")


# ═══════════════════════════════════════════════════════════════════════════
# checks/__init__.py — run_all_checks tests
# ═══════════════════════════════════════════════════════════════════════════

class TestRunAllChecks:
    """Tests for checks.run_all_checks orchestrator."""

    def test_returns_sections_and_summary(self):
        from checks import run_all_checks

        mock_items = [
            {"name": "check1", "status": "pass", "detail": "ok"},
            {"name": "check2", "status": "warn", "detail": "maybe"},
        ]

        def mock_check_fn():
            return "Mock Category", mock_items

        with patch("checks._CHECK_FUNCTIONS", [mock_check_fn]):
            result = run_all_checks()
            assert "timestamp" in result
            assert "sections" in result
            assert "summary" in result
            assert result["summary"]["total"] == 2
            assert result["summary"]["pass"] == 1
            assert result["summary"]["warn"] == 1

    def test_handles_exception_in_check(self):
        from checks import run_all_checks

        def failing_check():
            raise ConnectionError("SSH down")

        # Give a proper name attribute
        failing_check.__name__ = "check_failing_test"

        with patch("checks._CHECK_FUNCTIONS", [failing_check]):
            result = run_all_checks()
            assert result["summary"]["fail"] >= 1
            # The exception should be captured
            assert any("Exception" in item["detail"]
                       for section in result["sections"]
                       for item in section["items"])

    def test_all_sections_have_items(self):
        from checks import run_all_checks

        mock_items = [{"name": "c", "status": "pass", "detail": ""}]

        def mock_fn_1():
            return "Cat1", mock_items

        def mock_fn_2():
            return "Cat2", mock_items

        with patch("checks._CHECK_FUNCTIONS", [mock_fn_1, mock_fn_2]):
            result = run_all_checks()
            assert len(result["sections"]) == 2
            for section in result["sections"]:
                assert "title" in section
                assert "items" in section
                assert len(section["items"]) > 0


# ═══════════════════════════════════════════════════════════════════════════
# Module import tests — ensure all check modules are importable
# ═══════════════════════════════════════════════════════════════════════════

class TestCheckModuleImports:
    """Verify that all check modules can be imported successfully."""

    def test_import_helpers(self):
        from checks.helpers import _item
        assert callable(_item)

    def test_import_networking(self):
        from checks.networking import check_networking
        assert callable(check_networking)

    def test_import_os_system(self):
        from checks.os_system import check_os_system
        assert callable(check_os_system)

    def test_import_storage(self):
        from checks.storage import check_storage
        assert callable(check_storage)

    def test_import_checks_init(self):
        from checks import run_all_checks
        assert callable(run_all_checks)

    def test_import_credentials(self):
        from checks.credentials import check_credentials
        assert callable(check_credentials)

    def test_import_infrastructure(self):
        from checks.infrastructure import check_infrastructure
        assert callable(check_infrastructure)

    def test_import_software(self):
        from checks.software import check_software
        assert callable(check_software)

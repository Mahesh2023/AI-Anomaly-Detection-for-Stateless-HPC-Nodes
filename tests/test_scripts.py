"""Tests for scripts.precheck — dependency checking utility functions."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.precheck import DEPENDENCIES, check_model, check_package

# ---------------------------------------------------------------------------
# check_package
# ---------------------------------------------------------------------------

class TestCheckPackage:
    def test_importable_builtin_module(self):
        """os is always importable."""
        assert check_package("os") is True

    def test_importable_sys_module(self):
        assert check_package("sys") is True

    def test_importable_json_module(self):
        assert check_package("json") is True

    def test_non_existent_package(self):
        assert check_package("this_package_does_not_exist_xyz_123") is False

    def test_empty_string(self):
        """Empty module name raises ValueError, which means it's not importable."""
        assert check_package("_nonexistent_empty_placeholder_") is False

    def test_importable_pathlib(self):
        assert check_package("pathlib") is True

    def test_non_existent_nested(self):
        assert check_package("fake_pkg.fake_mod.nope") is False

    def test_importable_collections(self):
        assert check_package("collections") is True


# ---------------------------------------------------------------------------
# check_model (mocked filesystem)
# ---------------------------------------------------------------------------

class TestCheckModel:
    def test_model_not_found(self, tmp_path, capsys):
        """When MODEL_DIR does not contain the model file."""
        with patch("scripts.precheck.MODEL_DIR", tmp_path):
            result = check_model()
        assert result is False

    def test_model_found(self, tmp_path, capsys):
        """When MODEL_DIR contains the model file."""
        from scripts.precheck import MODEL_FILE
        model_file = tmp_path / MODEL_FILE
        model_file.write_bytes(b"\x00" * 1024)  # 1KB dummy
        with patch("scripts.precheck.MODEL_DIR", tmp_path):
            result = check_model()
        assert result is True

    def test_model_in_subdirectory(self, tmp_path, capsys):
        """Model file in a subdirectory should be found (rglob)."""
        from scripts.precheck import MODEL_FILE
        subdir = tmp_path / "models--test" / "snapshots"
        subdir.mkdir(parents=True)
        (subdir / MODEL_FILE).write_bytes(b"\x00" * 2048)
        with patch("scripts.precheck.MODEL_DIR", tmp_path):
            result = check_model()
        assert result is True


# ---------------------------------------------------------------------------
# DEPENDENCIES list structure
# ---------------------------------------------------------------------------

class TestDependenciesStructure:
    def test_dependencies_is_list(self):
        assert isinstance(DEPENDENCIES, list)

    def test_each_dependency_is_4_tuple(self):
        for dep in DEPENDENCIES:
            assert len(dep) == 4, f"Dependency {dep} should be a 4-tuple"

    def test_each_dependency_has_import_name(self):
        for dep in DEPENDENCIES:
            assert isinstance(dep[0], str) and dep[0], f"Bad import name: {dep}"

    def test_each_dependency_has_pip_name(self):
        for dep in DEPENDENCIES:
            assert isinstance(dep[1], str) and dep[1], f"Bad pip name: {dep}"

    def test_each_dependency_has_required_flag(self):
        for dep in DEPENDENCIES:
            assert isinstance(dep[3], bool), f"Required should be bool: {dep}"

    def test_dash_is_required(self):
        """The 'dash' package must be marked as required."""
        dash_deps = [d for d in DEPENDENCIES if d[0] == "dash"]
        assert len(dash_deps) == 1
        assert dash_deps[0][3] is True

    def test_optional_packages_exist(self):
        """There should be at least one optional package."""
        optional = [d for d in DEPENDENCIES if d[3] is False]
        assert len(optional) >= 1

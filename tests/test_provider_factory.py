"""Tests for the provider factory (``providers/factory.py``).

Validates singleton caching, ``HPC_CLUSTER_TYPE`` env-var selection,
reset, and error handling.
"""
from __future__ import annotations

import os
from unittest import mock

import pytest

from providers.base import ClusterType

# ── Helper: reset factory between tests ───────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_factory():
    """Ensure each test starts with a clean factory cache."""
    from providers.factory import reset_provider
    reset_provider()
    yield
    reset_provider()


# ── Tests ─────────────────────────────────────────────────────────────────


class TestGetProvider:
    """Test ``get_provider()`` with different ``HPC_CLUSTER_TYPE`` values."""

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "slurm"})
    def test_slurm_provider(self):
        from providers.factory import get_provider
        from providers.slurm import SlurmProvider
        p = get_provider()
        assert isinstance(p, SlurmProvider)
        assert p.cluster_type == ClusterType.SLURM

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_standalone_provider(self):
        from providers.factory import get_provider
        from providers.standalone import StandaloneProvider
        p = get_provider()
        assert isinstance(p, StandaloneProvider)
        assert p.cluster_type == ClusterType.STANDALONE

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "kubernetes"})
    def test_kubernetes_provider(self):
        from providers.factory import get_provider
        from providers.kubernetes import KubernetesProvider
        p = get_provider()
        assert isinstance(p, KubernetesProvider)
        assert p.cluster_type == ClusterType.KUBERNETES

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "SLURM"})
    def test_case_insensitive(self):
        """Factory should normalise to lowercase."""
        from providers.factory import get_provider
        from providers.slurm import SlurmProvider
        p = get_provider()
        assert isinstance(p, SlurmProvider)

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "Standalone"})
    def test_case_insensitive_standalone(self):
        from providers.factory import get_provider
        from providers.standalone import StandaloneProvider
        p = get_provider()
        assert isinstance(p, StandaloneProvider)

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "invalid_backend"})
    def test_invalid_type_raises(self):
        from providers.factory import get_provider
        with pytest.raises(RuntimeError, match="Unknown cluster type"):
            get_provider()


class TestSingletonBehaviour:
    """Test singleton caching of provider instance."""

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_same_instance_returned(self):
        from providers.factory import get_provider
        p1 = get_provider()
        p2 = get_provider()
        assert p1 is p2

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_reset_clears_cache(self):
        from providers.factory import get_provider, reset_provider
        p1 = get_provider()
        reset_provider()
        p2 = get_provider()
        assert p1 is not p2

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_reset_allows_type_switch(self):
        from providers.factory import get_provider, reset_provider
        from providers.standalone import StandaloneProvider
        p1 = get_provider()
        assert isinstance(p1, StandaloneProvider)

        reset_provider()
        with mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "slurm"}):
            from providers.slurm import SlurmProvider
            p2 = get_provider()
            assert isinstance(p2, SlurmProvider)


class TestDefaultType:
    """Test default when ``HPC_CLUSTER_TYPE`` is not set."""

    @mock.patch.dict(os.environ, {}, clear=False)
    def test_default_is_slurm(self):
        """If HPC_CLUSTER_TYPE is unset the default should be slurm."""
        # Remove the env var entirely if present
        env_copy = os.environ.copy()
        env_copy.pop("HPC_CLUSTER_TYPE", None)
        with mock.patch.dict(os.environ, env_copy, clear=True):
            from providers.factory import get_provider
            from providers.slurm import SlurmProvider
            p = get_provider()
            assert isinstance(p, SlurmProvider)


class TestResetProvider:
    """Test reset_provider helper."""

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_reset_makes_instance_none(self):
        from providers import factory
        factory.get_provider()
        assert factory._provider_instance is not None
        factory.reset_provider()
        assert factory._provider_instance is None

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_reset_idempotent(self):
        from providers.factory import reset_provider
        reset_provider()
        reset_provider()  # no error


class TestGetClusterTypeName:
    """Test ``get_cluster_type_name()``."""

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_returns_provider_name(self):
        from providers.factory import get_cluster_type_name
        name = get_cluster_type_name()
        assert isinstance(name, str)
        assert len(name) > 0

    @mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"})
    def test_standalone_name(self):
        from providers.factory import get_cluster_type_name
        name = get_cluster_type_name()
        assert "standalone" in name.lower() or "Standalone" in name

    def test_fallback_on_failure(self):
        """If get_provider() fails, falls back to env var or 'Cluster'."""
        from providers.factory import get_cluster_type_name, reset_provider
        reset_provider()
        with mock.patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "bad_type"}):
            name = get_cluster_type_name()
            # Should fallback to the raw env var uppercased
            assert name == "BAD_TYPE"

    def test_fallback_no_env_var(self):
        """If env var is empty, factory defaults to slurm (not 'Cluster')."""
        from providers.factory import get_cluster_type_name, reset_provider
        reset_provider()
        env = os.environ.copy()
        env.pop("HPC_CLUSTER_TYPE", None)
        with mock.patch.dict(os.environ, env, clear=True):
            name = get_cluster_type_name()
            # Factory defaults to slurm when env var is absent
            assert "SLURM" in name or "slurm" in name.lower()

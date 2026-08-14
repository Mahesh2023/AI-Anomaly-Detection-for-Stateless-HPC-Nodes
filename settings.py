"""
settings.py — Centralized configuration for the HPC Dashboard.

All infrastructure-specific values (IPs, credentials, paths) are read from
environment variables with sensible defaults.  This is the SINGLE source of
truth for deployment configuration.

Copy ``.env.example`` to ``.env`` and edit the values for your site.  The
dashboard reads these at import time via ``os.getenv()``.

Environment variables
---------------------
    HPC_SLURM_CONTROLLER   - SSH target for SLURM controller
                              (default: root@your-slurm-controller)
    HPC_OMNIA_CORE         - SSH target for Omnia core node
                              (default: omnia_core)
    HPC_SLURM_REMOTE_DIR   - Remote working directory on controller
                              (default: /root/slurm_jobs)
    HPC_OUTPUTS_DIR        - Local directory for benchmark results
                              (default: ./outputs)
    HPC_IB_DEVICE          - InfiniBand device name
                              (default: mlx5_0)
    HPC_GRAFANA_URL        - Grafana base URL
                              (default: http://localhost:3000)
    HPC_PROMETHEUS_URL     - Prometheus base URL
                              (default: http://localhost:9090)
    HPC_EXPORTER_URL       - Metrics exporter URL
                              (default: http://localhost:9101)
    IDRAC_USER             - iDRAC / BMC username
                              (default: root)
    IDRAC_PASS             - iDRAC / BMC password
                              (default: *empty* — must be set for BMC ops)
    HPC_GRAFANA_ADMIN_PASS - Grafana admin password
                              (default: *empty*)
    HPC_SSH_TIMEOUT        - SSH command timeout in seconds
                              (default: 60)
    HPC_API_KEY            - Optional API key for REST /api/v1/* endpoints
                              (default: *empty* — no auth required)
    HPC_NODE_PREFIX        - Long node-name prefix for shortening
                              (default: lmslurmnode)
    HPC_CTRL_PREFIX        - Controller-name prefix for shortening
                              (default: lmslurmcontroller)
    HPC_SLURM_POLL_INTERVAL - Seconds between squeue polls while waiting
                              for SLURM jobs (default: 5)
    HPC_SLURM_MAX_QUEUE_MIN - Max minutes a job may sit in PENDING before
                              auto-cancel (default: 20)
    HPC_LOG_LEVEL          - Python logging level
                              (default: INFO)
    HPC_MAX_RESULTS        - Max result files to keep per benchmark type
                              (default: 50)
    HPC_BMC_INVENTORY      - Path to the BMC inventory CSV file
                              (default: pxefile/bmc_inventory.csv)
    HPC_NVIDIA_IMAGE       - NVIDIA HPC-Benchmarks container image
                              (default: nvcr.io/nvidia/hpc-benchmarks:25.02)
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path

# Auto-load .env file if it exists (before any os.getenv calls)
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv(override=False)
except ImportError:
    # python-dotenv not installed — env vars must be set externally
    pass

# ── Cluster provider ──────────────────────────────────────────────────────
# Which HPC scheduler back-end to use.  Supported values:
#   "slurm"      — SLURM via SSH (default)
#   "kubernetes" — Kubernetes via kubeconfig
#   "standalone" — No scheduler (demo / dev mode)
CLUSTER_TYPE: str = os.environ.get("HPC_CLUSTER_TYPE", "slurm")

# ── Directories ──────────────────────────────────────────────────────────

# Absolute path to the project root (one level up from this file).
_PROJECT_ROOT = Path(__file__).resolve().parent

# Local directory that stores benchmark / health-check JSON outputs.
OUTPUTS_DIR: Path = Path(
    os.getenv("HPC_OUTPUTS_DIR", str(_PROJECT_ROOT / "outputs"))
).resolve()

# Remote working directory on the SLURM controller where job scripts are
# uploaded and executed.
SLURM_REMOTE_DIR: str = os.getenv("HPC_SLURM_REMOTE_DIR", "/root/slurm_jobs")

# ── SSH / SLURM ──────────────────────────────────────────────────────────

# SSH target string for the SLURM head-node (user@host).
SLURM_CONTROLLER: str = os.getenv("HPC_SLURM_CONTROLLER", "root@your-slurm-controller")

# Batch host for SLURM job submission (detected at runtime in job scripts,
# but configurable here for dashboard validation / display).
BATCH_HOST: str = os.getenv("HPC_BATCH_HOST", SLURM_CONTROLLER)

# SSH target string for the Omnia core management node.
OMNIA_CORE: str = os.getenv("HPC_OMNIA_CORE", "omnia_core")

# Default SSH command timeout (seconds).
SSH_TIMEOUT: int = int(os.getenv("HPC_SSH_TIMEOUT", "60"))

# ── Generic cluster settings ─────────────────────────────────────────────
# These allow the dashboard to work with non-SLURM schedulers.

# Generic cluster controller address (defaults to SLURM_CONTROLLER for
# backward compatibility).
CLUSTER_CONTROLLER: str = os.environ.get("HPC_CLUSTER_CONTROLLER", SLURM_CONTROLLER)

# ── InfiniBand ───────────────────────────────────────────────────────────

# InfiniBand HCA device name used by ibstat / perftest utilities.
IB_DEVICE: str = os.getenv("HPC_IB_DEVICE", "mlx5_0")

# ── Monitoring URLs ──────────────────────────────────────────────────────

# Grafana base URL (no trailing slash).
GRAFANA_URL: str = os.getenv("HPC_GRAFANA_URL", "http://localhost:3000").rstrip("/")

# Prometheus base URL.
PROMETHEUS_URL: str = os.getenv("HPC_PROMETHEUS_URL", "http://localhost:9090").rstrip("/")

# HPC metrics exporter URL.
EXPORTER_URL: str = os.getenv("HPC_EXPORTER_URL", "http://localhost:9101").rstrip("/")

# ── API ──────────────────────────────────────────────────────────────────

# Optional API key for REST endpoints.  When set, all /api/v1/* requests
# must include an ``X-API-Key`` header (or ``?api_key=`` query param)
# matching this value.  Empty string (default) = no authentication required.
HPC_API_KEY: str = os.getenv("HPC_API_KEY", "")

# ── Credentials ──────────────────────────────────────────────────────────

# iDRAC / Redfish / BMC credentials.
IDRAC_USER: str = os.getenv("IDRAC_USER", "root")
IDRAC_PASS: str = os.getenv("IDRAC_PASS", "")

# Grafana admin password (used by setup scripts).
GRAFANA_ADMIN_PASS: str = os.getenv("HPC_GRAFANA_ADMIN_PASS", "")

# ── Node-name shortening ─────────────────────────────────────────────────
#
# Cluster hostnames like ``lmslurmnode003`` are unwieldy in tables and chart
# labels.  ``short_node_name()`` condenses them to ``n003``, ``ctrl01``, etc.
# The replacement map is driven by environment variables so sites with
# different naming conventions can adapt without code changes.

# Primary prefix → short form mappings (order matters — longest prefix first).
_NODE_PREFIX: str = os.getenv("HPC_NODE_PREFIX", "lmslurmnode")
_CTRL_PREFIX: str = os.getenv("HPC_CTRL_PREFIX", "lmslurmcontroller")

_PREFIX_MAP: list[tuple[str, str]] = [
    # Longest prefixes first to avoid partial matches.
    (_CTRL_PREFIX, "ctrl"),
    (_NODE_PREFIX, "n"),
    ("lmcompiler",  "comp"),
    ("lmlogin",     "login"),
]


def short_node_name(name: str) -> str:
    """Return a compact display name for a cluster hostname.

    Replaces well-known long prefixes with short aliases::

        >>> short_node_name("lmslurmnode003")
        'n003'
        >>> short_node_name("lmslurmcontroller01")
        'ctrl01'
        >>> short_node_name("lmcompiler2")
        'comp2'
        >>> short_node_name("other-host")
        'other-host'

    The mapping is driven by ``HPC_NODE_PREFIX`` / ``HPC_CTRL_PREFIX`` env
    vars so each deployment can customise the behaviour.
    """
    for long, short in _PREFIX_MAP:
        if long and long in name:
            name = name.replace(long, short)
    return name


# ── SLURM job-queue constants ────────────────────────────────────────────

# How often (seconds) to poll squeue when waiting for job completion.
SLURM_POLL_INTERVAL: int = int(os.getenv("HPC_SLURM_POLL_INTERVAL", "5"))

# Maximum minutes a job is allowed to sit in PENDING before we timeout.
SLURM_MAX_QUEUE_MIN: int = int(os.getenv("HPC_SLURM_MAX_QUEUE_MIN", "20"))


# ── Validation ───────────────────────────────────────────────────────────

def validate_settings() -> list[str]:
    """Check for missing or potentially misconfigured settings.

    Returns a list of human-readable warning strings.  An empty list means
    everything looks reasonable.  Callers (e.g. app startup) can log these
    or surface them in the UI.

    Example::

        for w in validate_settings():
            logging.warning(w)
    """
    issues: list[str] = []

    # -- Critical: BMC password ------------------------------------------------
    if not IDRAC_PASS:
        issues.append(
            "IDRAC_PASS is not set. BMC / Redfish operations will fail. "
            "Set the IDRAC_PASS environment variable or add it to your .env file."
        )

    # -- Grafana admin password ------------------------------------------------
    if not GRAFANA_ADMIN_PASS:
        issues.append(
            "HPC_GRAFANA_ADMIN_PASS is not set. Grafana provisioning scripts "
            "may fall back to an insecure default."
        )

    # -- SLURM controller reachability (format check only) ---------------------
    if "@" not in SLURM_CONTROLLER:
        issues.append(
            f"HPC_SLURM_CONTROLLER ('{SLURM_CONTROLLER}') does not look like "
            "a 'user@host' SSH target. SSH connections will likely fail."
        )

    # -- Outputs directory exists? -------------------------------------------
    if not OUTPUTS_DIR.is_dir():
        issues.append(
            f"HPC_OUTPUTS_DIR ('{OUTPUTS_DIR}') does not exist yet. "
            "It will be created on first benchmark run, but health-check "
            "data will be unavailable until then."
        )

    # -- URL sanity -----------------------------------------------------------
    for label, url in [
        ("HPC_GRAFANA_URL", GRAFANA_URL),
        ("HPC_PROMETHEUS_URL", PROMETHEUS_URL),
        ("HPC_EXPORTER_URL", EXPORTER_URL),
    ]:
        if not url.startswith(("http://", "https://")):
            issues.append(
                f"{label} ('{url}') does not start with http:// or https://."
            )

    return issues


def warn_on_startup() -> None:
    """Emit ``warnings.warn()`` for every issue found by ``validate_settings``.

    Call this once during application initialisation (e.g. in ``app.py``)::

        from settings import warn_on_startup
        warn_on_startup()
    """
    for msg in validate_settings():
        warnings.warn(msg, stacklevel=2)


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
import logging

LOG_LEVEL: str = os.getenv("HPC_LOG_LEVEL", "INFO").upper()
LOG_FORMAT: str = "%(asctime)s  %(name)-28s  %(levelname)-7s  %(message)s"


def configure_logging() -> None:
    """Configure root logger. Call once at startup (dashboard.py)."""
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        format=LOG_FORMAT,
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Quiet noisy third-party loggers
    for name in ("urllib3", "werkzeug", "dash"):
        logging.getLogger(name).setLevel(logging.WARNING)


# ── BMC inventory ────────────────────────────────────────────────────────
# Path to the CSV file containing BMC IP addresses, profiles, and groups.
BMC_INVENTORY_FILE: str = os.environ.get(
    "HPC_BMC_INVENTORY", "pxefile/bmc_inventory.csv"
)

# ── NVIDIA container image ───────────────────────────────────────────────
# Official NVIDIA HPC-Benchmarks container image tag.
NVIDIA_HPC_IMAGE: str = os.environ.get(
    "HPC_NVIDIA_IMAGE", "nvcr.io/nvidia/hpc-benchmarks:25.02"
)

# Apptainer/Singularity .sif image path (for clusters using Apptainer
# instead of pyxis/enroot, e.g. Belton).  When set, benchmark modules
# that detect ``apptainer`` as the container runtime will use this path.
NVIDIA_HPC_SIF_IMAGE: str = os.environ.get(
    "HPC_NVIDIA_SIF_IMAGE", ""
)

# ── RoCE / RDMA defaults ─────────────────────────────────────────────────
# Default InfiniBand HCA device for RoCE environment.
ROCE_IB_DEVICE: str = os.environ.get("HPC_ROCE_IB_DEVICE", "mlx5_1")

# Default GID index for RoCE v2 (IPv4-mapped).
ROCE_GID_INDEX: str = os.environ.get("HPC_ROCE_GID_INDEX", "1")

# ── Kubernetes ────────────────────────────────────────────────────────────
# Default K8s namespace for HPC workloads.
K8S_NAMESPACE: str = os.environ.get("HPC_K8S_NAMESPACE", "default")

# K8s context to use (empty = current context).
K8S_CONTEXT: str = os.environ.get("HPC_K8S_CONTEXT", "")

# Default container image for K8s HPC jobs.
K8S_JOB_IMAGE: str = os.environ.get("HPC_K8S_JOB_IMAGE", "ubuntu:22.04")

# ── Output rotation ──────────────────────────────────────────────────────
# Maximum number of result files to keep per benchmark type.
MAX_RESULTS_PER_TYPE: int = int(os.getenv("HPC_MAX_RESULTS", "50"))


def reload_settings() -> None:
    """Reload all settings from environment variables.

    Call this after updating os.environ (e.g., from the setup UI)
    to pick up new values without restarting the dashboard.
    """
    import importlib

    import settings as _self

    # Re-load .env if dotenv is available
    try:
        from dotenv import load_dotenv
        load_dotenv(override=True)
    except ImportError:
        pass

    # Re-read all env vars
    importlib.reload(_self)

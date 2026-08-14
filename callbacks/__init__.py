"""
Import all callback modules so their @app.callback decorators are registered
when this package is imported.
"""
from __future__ import annotations

from . import (
    alerts,  # noqa: F401
    bmc_config,  # noqa: F401
    bmc_firmware,  # noqa: F401
    cluster_refresh,  # noqa: F401  (shared cluster-status-store refresh)
    comparison,  # noqa: F401
    grafana_dashboard,  # noqa: F401
    history,  # noqa: F401
    ib_network,  # noqa: F401
    max_power,  # noqa: F401
    navigation,  # noqa: F401  (includes sidebar toggle)
    node_compare,  # noqa: F401
    nvidia_benchmarks,  # noqa: F401
    overview,  # noqa: F401  (includes anomaly toggle)
    overview_hw,  # noqa: F401  (hardware health on overview)
    pre_install,  # noqa: F401
    setup,  # noqa: F401
    stress_test,  # noqa: F401
    telemetry,  # noqa: F401
)

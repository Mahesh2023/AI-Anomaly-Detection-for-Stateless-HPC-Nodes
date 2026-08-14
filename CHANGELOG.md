# Changelog

All notable changes to the AI-Anomaly-Detection HPC Dashboard are documented here.

## [6.0.0] — v6-improvements branch

### Round 1 — Foundation
- Centralized configuration in `settings.py`
- Security: removed hardcoded credentials, added env-var-based auth
- Initial test suite (~50 tests)
- Structured logging setup
- UI component library

### Round 2 — Infrastructure (227 tests)
- Consolidated SSH operations into `ssh_utils.py`
- Parser modules for health/benchmark data
- Benchmark orchestration framework
- Test infrastructure with conftest.py fixtures

### Round 3 — Features (356 tests)
- GPU monitoring (`data/gpu_info.py`, `data/nvidia_history.py`)
- Alerting system (`data/alerts.py`, `callbacks/alerts.py`, `layouts/alerts.py`)
- Job history timeline view
- Node comparison view
- REST API with 8 endpoints, API key auth, rate limiting
- Performance instrumentation

### Round 4 — Quality (696 tests)
- Dead code removal (6 legacy files deleted, net -1,109 lines)
- Security hardening: removed all hardcoded credentials
- Observability: 49 `print()` → structured `logging` across 17 files
- Type safety: type hints on 13 core modules
- Configuration consolidation
- 340 new tests

### Round 5 — Compatibility (696 tests)
- Python 3.12 compatibility: fixed 16 `datetime.utcnow()` deprecations
- `from __future__ import annotations` on all 89 source files
- Code quality polish

### Round 6 — Resilience (850 tests)
- Type hints round 2: 55 functions across 15 modules (callbacks, predictor, benchmarks)
- Graceful degradation in 3 callback modules
- Enhanced `/api/v1/health` with version, uptime, component checks
- `.env.example` updated with new config vars
- `pyproject.toml` Python 3.9 compatibility fix
- 154 new tests (cluster, data modules, layouts)

### Round 7 — Coverage (1085 tests)
- Full callback test coverage: all 15 callback modules now tested
- Externalized 12 hardcoded BMC IPs to `pxefile/bmc_inventory.csv`
- Externalized NVIDIA HPC image path to settings
- Fixed duplicate `legend` keyword bug in `callbacks/max_power.py`
- Module `__init__.py` exports for components, layouts, predictor, utils, grafana
- Converted 30 remaining `print()` → `logging`
- Updated README, AGENTS.md, IMPROVEMENT_PLAN.md
- Ruff auto-fixed 25 import issues
- 235 new tests

### Round 8 — Cloud Patterns (1407 tests)
- Circuit breaker (`utils/circuit_breaker.py`): Netflix Hystrix-style with SSH integration
- Retry with exponential backoff (`utils/retry.py`): AWS SDK-style decorator
- Structured metrics (`utils/metrics.py`): Prometheus-style Counter/Gauge/Histogram
- Token bucket rate limiter (`utils/rate_limiter.py`): API Gateway-style per-key limiting
- Request context (`utils/request_context.py`): OpenTelemetry-style correlation IDs
- Structured errors (`utils/errors.py`): gRPC-style error categories
- GET `/api/v1/metrics` endpoint
- SSH + API middleware instrumented with metrics
- Integration tests (data pipeline, callback chains)
- Smoke tests (app construction, callback registration)
- 322 new tests

### Round 9 — Operations (1622 tests)
- Event bus (`utils/event_bus.py`): AWS SNS-inspired pub/sub with history
- Task queue (`utils/task_queue.py`): Celery-inspired background task runner
- Config validator (`utils/config_validator.py`): Spring Boot-style startup validation
- Graceful shutdown (`utils/shutdown.py`): Kubernetes-style SIGTERM handling
- Responsive sidebar with CSS media queries (3 breakpoints)
- DataTable deprecation wrapper (`components/data_table.py`)
- API enhancements: task management, events, OpenAPI 3.0.3 spec
- X-API-Version and X-Request-Id headers
- 215 new tests

### Round 10 — Polish
- Final type hints pass
- Connection pooling
- Cache optimization with metrics
- CHANGELOG.md
- Final documentation updates
- **1678 tests passing**

### Round 11 — Generic Cluster Support (2112 tests)
- Provider abstraction layer (`providers/base.py`): ClusterProvider, HardwareProvider interfaces
- SLURM provider (`providers/slurm.py`): wraps existing SLURM functionality
- Kubernetes provider (`providers/kubernetes.py`): kubectl-based K8s integration
- Standalone provider (`providers/standalone.py`): for demo/testing without cluster
- Hardware providers: Dell iDRAC + Generic IPMI abstractions
- Provider factory with env-var-based selection (`HPC_CLUSTER_TYPE`)
- Data layer + callbacks updated for provider-agnostic operation
- Backward compatible — existing SLURM setups work unchanged
- Comprehensive provider test suite (base, factory, SLURM, standalone)

### Round 12 — Benchmark & Agent Abstraction (2356 tests)
- **Benchmark Runner Abstraction** (`benchmarks/runner.py`): `BenchmarkType` enum (12 types), `BenchmarkConfig`/`BenchmarkResult` dataclasses, `BenchmarkRunner` with provider-agnostic job submission
- **K8s Job Templates** (`benchmarks/k8s_templates.py`): STREAM, stress-ng, FIO, GPU benchmark K8s Job generators
- **Health Collector Agents** (`agents/collector.py`): Multi-strategy collection (SSH/HTTP/kubectl/local), `NodeHealth` dataclass, parallel `collect_all()`
- **Node Health Server** (`agents/health_server.py`): Stdlib-only HTTP health agent, K8s DaemonSet YAML
- **UI: Cluster Badge & Setup Page**: Dynamic cluster type badge in header, Configuration wizard page with env var reference
- **Navigation**: Added Setup/Configuration tab
- Tests: 2356 total (244 new)

### Round 13 — Checks & API Expansion (2461 tests)
- **Checks Abstraction** (`checks/helpers.py`): `run_check_command()` routing through provider, `checks/adapters.py` with scheduler-specific checks (SLURM/K8s/Standalone)
- **API Enhancements**: `/api/v1/benchmarks`, `/api/v1/agents/health`, `/api/v1/agents/method` endpoints
- **Grafana Cluster Metrics** (`grafana/collectors/cluster.py`): Provider-aware `hpc_cluster_*` Prometheus metrics
- Tests: 2461 total

### Round 14 — Interactive Setup, BMC Config UI, Two-Phase Pre-Checks, Startup Validation (2620 tests)
- **Interactive Setup Page** (`layouts/setup.py`, `callbacks/setup.py`): Complete rewrite from static display to interactive configuration form — Cluster Type radio selector (SLURM/Kubernetes/Standalone), 5-group accordion (Connection, Kubernetes, Credentials, Monitoring, Advanced), BMC/iDRAC inventory table, Save & Validate buttons, read-only current config display. Callbacks: load settings into form, toggle SLURM/K8s fields, save to `.env` with backup, validate config
- **BMC IP Input Form** (`layouts/bmc_config.py`, `callbacks/bmc_config.py`): Interactive table for adding/editing/removing BMC entries with pattern-matching IDs, CSV load/save with IPv4 validation, 6 callbacks (add row, render table, remove row, save CSV, load CSV, validate BMCs), supports 3-column and 4-column CSV formats
- **Two-Phase Pre-Check System** (`checks/__init__.py`, `layouts/pre_install.py`, `callbacks/pre_install.py`): Split 11 check modules into Phase 1 (BMC/head-node, 7 modules) and Phase 2 (compute nodes, 4 modules). Phase 1 runs without OS on compute nodes (infrastructure, storage, OS, credentials, config, BIOS, CSI). Phase 2 requires OS + SSH (networking, software, ports/hardware, pre-provision). New functions: `run_phase1_checks()`, `run_phase2_checks()`, `run_phased_checks()`. Layout: 3 buttons (Run All, Phase 1, Phase 2) with phase banner. Context-aware trigger routing
- **Startup Validation & dotenv** (`settings.py`, `dashboard.py`): Auto-load `.env` via python-dotenv (graceful fallback), `validate_settings()` checks IDRAC_PASS, GRAFANA_ADMIN_PASS, URL formats, SLURM_CONTROLLER format, OUTPUTS_DIR. `reload_settings()` for runtime config changes from setup UI. `dashboard.py` calls `validate_settings()` at startup. Added python-dotenv to requirements.txt and pyproject.toml. Updated `.env.example` with all 27 env vars
- Tests: 2620 total (159 new across 4 test files)

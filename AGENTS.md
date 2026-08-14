# AGENTS.md — AI Agent Guidance for HPC Dashboard

## Quick Reference

### Build & Run
- Start dashboard: `python dashboard.py --port 8050`
- Start with debug: `python dashboard.py --debug`
- Run tests: `python3 -m pytest tests/ -v --tb=short` (2620 tests)
- Run single test: `python3 -m pytest tests/test_parsers.py -v`
- Lint: `ruff check .`
- Lint fix: `ruff check . --fix`
- API health: `curl http://localhost:8050/api/v1/health`
- API spec: `curl http://localhost:8050/api/v1/openapi.json`
- API metrics: `curl http://localhost:8050/api/v1/metrics`

### Project Structure
```
dashboard.py          — Entry point (configures logging, imports callbacks, starts server)
app.py               — Dash instance + inline CSS
config.py            — Theme constants (colors, chart layout, card styles)
settings.py          — Infrastructure config (env vars, validation, logging, validate_settings(),
                       reload_settings(), python-dotenv auto-load)
state.py             — Background job state management (dict+lock pairs per feature)
.env.example         — Template for environment variables

components/          — Reusable UI components
  header.py          — Top bar with alert bell, last-updated
  sidebar.py         — Left nav with 12 tab links
  cluster_info.py    — Dynamic cluster type badge (SLURM/K8s/Standalone)
  ui_helpers.py      — chart_card(), content_card(), page_banner(), skeleton_loading(),
                       skeleton_fig(), empty_fig(), render_ai_text(), styled_dropdown(),
                       action_bar(), status_badge(), flag_badges()

layouts/             — One module per tab (pure layout, no logic)
  main.py            — Root layout shell (sidebar + content area + alert panel)
  overview.py        — tab_overview: cluster status, health, events, utilization
  stress_test.py     — tab_stress: sequential + max power stress tests
  benchmarking.py    — tab_benchmarking: STREAM, HPL, FIO sections
  nvidia_benchmarks.py — tab_nvidia_benchmarks: GPU benchmark cards, GPU info
  ib_network.py      — tab_network: IB validation, perftest, heatmap
  bmc_firmware.py    — tab_bmc: BMC inventory, firmware, health issues
  pre_install.py     — tab_checklist: two-phase pre-deployment validation
                       (Phase 1: BMC/head-node, Phase 2: compute nodes, Run All / Phase 1 / Phase 2 buttons)
  grafana_dashboard.py — tab_grafana: embedded Grafana iframe
  resources.py       — tab_resources: CPU load, memory utilization
  comparison.py      — tab_comparison: Run A vs Run B comparison
  history.py         — tab_history: job timeline, date filter, detail panel
  alerts.py          — alert_bell + alert_panel: sliding overlay
  node_compare.py    — tab_node_compare: node A vs B radar + diff
  setup.py           — tab_setup: Interactive configuration form (cluster type, 5-group accordion,
                       BMC inventory table, save/validate buttons, current config display)
  bmc_config.py      — BMC/iDRAC IP input table (add/edit/remove rows, CSV load/save, IPv4 validation)

callbacks/           — Dash callbacks (one module per feature area)
  navigation.py      — Tab switching: _TAB_MAP, _LABELS, _TABS dicts
  overview.py        — Cluster refresh (10s interval), stat cards, charts, events
  stress_test.py     — Submit/poll stress test, history dropdown, CSV export
  max_power.py       — Launch/poll max power test, thermal charts
  benchmarking.py    — STREAM/HPL/FIO submit/poll, AI analysis, CSV export
  nvidia_benchmarks.py — 6 benchmark launchers, polling, GPU metrics, history, AI analysis
  ib_network.py      — IB validation, perftest submit/poll
  bmc_firmware.py    — BMC collection, inventory display
  pre_install.py     — Two-phase checklist runner (Phase 1: BMC/head-node, Phase 2: compute nodes),
                       context-aware trigger routing (Run All / Phase 1 / Phase 2)
  setup.py           — Load settings into form, toggle SLURM/K8s fields, save .env with backup,
                       validate config
  bmc_config.py      — 6 callbacks: add row, render table, remove row, save CSV, load CSV, validate BMCs
  anomaly.py         — Anomaly injection toggle
  grafana_dashboard.py — Grafana URL/reload management
  comparison.py      — Benchmark comparison (diff charts, delta table)
  history.py         — Job history loading, timeline click handler
  alerts.py          — Alert panel open/close, bell badge, filter, clear
  node_compare.py    — Node comparison logic, radar chart, diff table

benchmarks/          — SLURM benchmark orchestrators (run on controller via SSH)
  _slurm.py          — Shared: run_ssh(), run_local(), scp_from(), sbatch(), wait_for_completion()
                       Has retry logic, exponential backoff, timeout, scancel on stuck jobs
  _parsers.py        — Shared: parse_interleaved_slurm_log() for <<<BEGIN_NODE>>> markers
  runner.py          — Provider-agnostic BenchmarkRunner: BenchmarkType enum (12 types),
                       BenchmarkConfig/BenchmarkResult dataclasses, routes jobs to provider
  k8s_templates.py   — K8s Job YAML generators: STREAM, stress-ng, FIO, GPU benchmarks
  stress.py          — CPU/disk/memory stress test
  stream.py          — STREAM memory bandwidth (CPU + GPU)
  hpl.py             — HPL LINPACK
  fio.py             — FIO storage I/O (seq R/W, random 4K, latency)
  health.py          — Health check collection
  perftest.py        — IB bandwidth testing (all pairs)
  max_power.py       — Max power stress test (all stressors simultaneous)
  nvidia_common.py   — Shared: container image, save_benchmark_json(), GPU detection
  nvidia_hpl.py      — NVIDIA HPL (container-based)
  nvidia_hpl_mxp.py  — NVIDIA HPL-MxP
  nvidia_hpcg.py     — NVIDIA HPCG
  nvidia_nccl.py     — NVIDIA NCCL
  nvidia_osu.py      — NVIDIA OSU MPI
  nvidia_stream.py   — NVIDIA STREAM

data/                — Data loading, caching, parsing
  health.py          — load_health_json(), consolidate_nodes()
  parsers.py         — Per-field extractors (OS, CPU, GPU, network, disk, etc.)
  cluster.py         — get_full_cluster_status() — cached 15s
  loaders.py         — Result file loaders (latest_*.json)
  alerts.py          — AlertStore (thread-safe), check_cluster_alerts()
  baselines.py       — Benchmark pass/fail thresholds (configurable)
  cache.py           — @cached("key", ttl_seconds=N) decorator, clear_all()
  gpu_info.py        — get_gpu_summary() — cached 60s
  nvidia_history.py  — NVIDIA benchmark result history scanning
  rotation.py        — rotate_output_files() — keeps MAX_RESULTS_PER_TYPE

api/                 — REST API
  routes.py          — 14 Flask routes under /api/v1/*
  middleware.py       — API key auth (HPC_API_KEY), rate limiting, CORS, request logging,
                       X-API-Version and X-Request-Id headers
  openapi.py         — OpenAPI 3.0.3 specification generator

utils/               — Shared utilities & cloud-native patterns
  timing.py          — @timed decorator: logs execution time of functions
  circuit_breaker.py — Netflix Hystrix-style circuit breaker (CircuitBreaker, CircuitState)
                       States: CLOSED → OPEN → HALF_OPEN. get_circuit("name") for named instances.
  retry.py           — @retry decorator: exponential backoff with jitter (AWS SDK-style)
                       Params: max_retries, base_delay, max_delay, retryable_exceptions
  metrics.py         — Prometheus-style metrics: Counter, Gauge, Histogram, MetricsRegistry
                       Global registry at utils.metrics.registry. Exposed via /api/v1/metrics.
  rate_limiter.py    — Token bucket rate limiter: TokenBucket, RateLimiter (per-key)
                       Used in API middleware for per-IP rate limiting.
  request_context.py — Request context propagation: correlation_id, request_id, user
                       Thread-local storage for distributed tracing context.
  errors.py          — Structured error hierarchy: HpcError → SshError, DataError, BenchmarkError
                       ErrorCategory enum for gRPC-style error classification.
  event_bus.py       — Pub/sub event bus: EventBus, Event. Global bus at utils.event_bus.bus
                       subscribe(topic, callback), publish(topic, data), get_history(topic)
  task_queue.py      — Background task queue: TaskQueue, Task, TaskStatus, TaskResult
                       Global queue at utils.task_queue.queue. submit(fn, args), cancel(id).
  config_validator.py — Config validation: validate_config() → ValidationReport
                       Checks required env vars, paths, network settings at startup.
  shutdown.py        — Graceful shutdown: ShutdownHandler, register_signals()
                       Kubernetes-style SIGTERM handler with cleanup hook registration.

predictor/           — AI/LLM analysis (TinyLlama 1.1B)
  llm.py             — Model loading, prompt formatting, generation
  health.py          — Health prediction
  stress.py          — Stress result analysis
  benchmarks.py      — Benchmark result analysis
  bmc.py             — BMC analysis
  anomaly.py         — Anomaly injection for testing
  runner.py          — Orchestrator for prediction runs

checks/              — Pre-install validation checks (12 category modules)
  __init__.py        — Two-phase orchestration: PHASE1_MODULES (7), PHASE2_MODULES (4),
                       run_phase1_checks(), run_phase2_checks(), run_phased_checks()
  helpers.py         — run_check_command() routing through provider abstraction
  adapters.py        — Scheduler-specific check adapters (SLURM/K8s/Standalone)
grafana/             — Prometheus metrics exporter + Grafana setup scripts
  collectors/
    cluster.py       — Provider-aware hpc_cluster_* Prometheus metrics

agents/              — Health collection agents
  collector.py       — Multi-strategy collection (SSH/HTTP/kubectl/local), NodeHealth dataclass,
                       parallel collect_all()
  health_server.py   — Stdlib-only HTTP health agent for node-level health reporting
  k8s_daemonset.yaml — K8s DaemonSet manifest for deploying health agents

providers/           — Cluster provider abstraction layer
  base.py            — ClusterProvider ABC, HardwareProvider ABC
  slurm.py           — SLURM provider (SSH-based)
  kubernetes.py      — Kubernetes provider (kubectl-based)
  standalone.py      — Standalone/demo provider (no-op)
  factory.py         — Singleton factory, env-var-based selection (HPC_CLUSTER_TYPE)
  hardware/          — BMC hardware providers (Dell iDRAC, Generic IPMI)

scripts/             — Legacy/utility scripts
tests/               — pytest test suite (2620 tests)
systemd/             — Deployment: hpc-dashboard.service, hpc-healthcheck.timer, etc.
docs/                — DEPLOYMENT.md
assets/              — theme.css (CSS custom properties, animations)
```

### Adding a New Benchmark
1. Create `benchmarks/my_bench.py` — orchestrator (submit, collect, parse)
2. Create `my_bench.sh` — shell script for SLURM nodes
3. Add state dict in `state.py` (e.g., `my_bench_state = {}; my_bench_lock = threading.Lock()`)
4. Create layout section in `layouts/` (or add to existing tab)
5. Create callbacks in `callbacks/`
6. Register callback in `callbacks/__init__.py`
7. Add tests in `tests/`
8. Add `dcc.Interval` for polling, `dcc.Download` for CSV export

### Adding a New Tab
1. Create `layouts/my_tab.py` with `tab_mytab = html.Div([...], id="tab-mytab")`
2. Import in `layouts/main.py` and add to content div
3. Add NavLink in `components/sidebar.py`
4. Add to `_TAB_MAP`, `_LABELS`, `_TABS` in `callbacks/navigation.py`
5. Add 3 Outputs (tab style, nav active, nav style) and 1 Input (n_clicks)
6. Create `callbacks/my_tab.py` and register in `callbacks/__init__.py`

### UI Conventions
- Every `dcc.Graph` must have `config={"displayModeBar": False}` unless interactive
- Use `page_banner()` for tab headers (icon, title, description)
- Use `chart_card()` / `content_card()` from `ui_helpers.py` for consistent cards
- Use `NV_CARD_STYLE` and `NV_HEADER_STYLE` from `config.py` for card styling
- Add `html.Div(id="<tab>-last-updated", className="text-muted small text-end mb-2")` for timestamp
- Wrap data-loading sections in `dcc.Loading(type="circle", color="#FF9900", ...)`
- Component IDs follow `{tab}-{noun}` or `{tab}-{verb}-{noun}` convention

### API Endpoints
All return JSON with CORS headers. Optional API key auth via `HPC_API_KEY` env var.
All responses include `X-API-Version` and `X-Request-Id` headers.

**Core:**
- `GET /api/v1/health` — Service health check (status, version, uptime, component checks)
- `GET /api/v1/metrics` — Prometheus-style metrics snapshot (counters, gauges, histograms)
- `GET /api/v1/openapi.json` — OpenAPI 3.0.3 specification

**Cluster:**
- `GET /api/v1/cluster/status` — Full cluster status
- `GET /api/v1/cluster/nodes` — Node list with basic status
- `GET /api/v1/cluster/nodes/<name>` — Detailed node info
- `GET /api/v1/cluster/jobs` — Historical job list

**Benchmarks:**
- `GET /api/v1/benchmarks/history` — Benchmark results grouped by type
- `GET /api/v1/benchmarks/compare` — Compare two benchmark runs (query: type, run_a, run_b)

**Alerts:**
- `GET /api/v1/alerts` — Current alerts

**Tasks:**
- `GET /api/v1/tasks` — List background tasks with status
- `GET /api/v1/tasks/<task_id>` — Get specific task status and result
- `POST /api/v1/tasks/<task_id>/cancel` — Cancel a running background task

**Events:**
- `GET /api/v1/events` — Event bus history (query: topic, limit)

**Benchmarks (extended):**
- `GET /api/v1/benchmarks` — Benchmark runner status and supported types

**Agents:**
- `GET /api/v1/agents/health` — Aggregated node health from collector agents
- `GET /api/v1/agents/method` — Current collection method (SSH/HTTP/kubectl/local)

### Configuration
All infrastructure config is in `settings.py` reading from env vars.
See `.env.example` for all available settings. Key variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `HPC_SLURM_CONTROLLER` | `root@your-slurm-controller` | SSH target for SLURM |
| `HPC_OUTPUTS_DIR` | `./outputs` | Benchmark results directory |
| `HPC_GRAFANA_URL` | `http://localhost:3000` | Grafana URL |
| `HPC_PROMETHEUS_URL` | `http://localhost:9090` | Prometheus URL |
| `HPC_API_KEY` | *(empty)* | REST API auth key |
| `HPC_LOG_LEVEL` | `INFO` | Python log level |
| `HPC_MAX_RESULTS` | `50` | Output rotation limit |
| `HPC_SSH_TIMEOUT` | `60` | SSH timeout (seconds) |
| `HPC_NODE_PREFIX` | `lmslurmnode` | Node name prefix for shortening |
| `IDRAC_USER` / `IDRAC_PASS` | `root` / *(empty)* | BMC credentials |

### SSH Pattern
All SSH goes through `ssh_utils.ssh_run()` (ControlMaster) or
`benchmarks/_slurm.run_ssh()` (simple with retry). The SLURM controller
address comes from `settings.SLURM_CONTROLLER`.

`run_ssh()` has retry with exponential backoff (default 2 retries, 2s backoff).
`run_local()` has timeout=300s default.

### Caching
Use `@cached("key", ttl_seconds=N)` from `data.cache`. Clear with
`data.cache.clear_all()`. Tests should clear cache in fixtures.

Current cached data:
- `data.cluster.get_full_cluster_status()` — 15s TTL
- `data.gpu_info.get_gpu_summary()` — 60s TTL

### Logging
All modules use `logger = logging.getLogger(__name__)`.
Configure at startup via `settings.configure_logging()`.
Use `@timed` from `utils.timing` for performance-critical functions.

### Testing
- Run: `python3 -m pytest tests/ -v --tb=short`
- 2620 tests across 59+ test files
- Tests mock SSH, file I/O, and external dependencies
- `conftest.py` provides shared fixtures (sample data, temp directories)
- Always run tests after modifying layout or callback files
- Test categories:
  - Unit: parsers, health, settings, cache, state, components, layouts
  - Callback: all 15+ callback modules (alerts, benchmarking, bmc, comparison, setup, bmc_config, etc.)
  - API: routes, middleware, extended API tests
  - Cloud patterns: circuit breaker, retry, metrics, rate limiter, event bus, task queue, config validator, shutdown, request context, errors
  - Providers: base, factory, SLURM, K8s, standalone, hardware
  - Agents: collector, health server
  - Benchmarks: runner abstraction, K8s templates
  - Checks: adapters, helpers, phased checks
  - Setup: setup callbacks, BMC config, startup validation
  - Integration: data pipeline, callback chains, smoke tests

### Remote Server
- OIM: root@your-oim-server (RHEL 10, AMD EPYC 9745, 256 threads, 754GB RAM)
- SLURM controller: your-slurm-controller (may be unreachable)
- Dashboard runs on port 8050
- Prometheus on port 9090
- Grafana on port 3000
- Metrics exporter on port 9101

### Cloud-Native Utilities

The `utils/` package provides production-ready patterns. Import from `utils` directly:

```python
from utils import CircuitBreaker, get_circuit, retry, HpcError, SshError
from utils.metrics import registry as metrics_registry
from utils.event_bus import bus
from utils.task_queue import queue
from utils.request_context import get_correlation_id
from utils import validate_config, register_signals
```

**Circuit Breaker** — Wrap unreliable calls (SSH, external APIs):
```python
cb = get_circuit("ssh_controller", failure_threshold=5, recovery_timeout=30)
result = cb.call(ssh_run, "hostname")
```

**Retry** — Decorate functions for automatic retry:
```python
@retry(max_retries=3, base_delay=1.0, retryable_exceptions=(ConnectionError, TimeoutError))
def fetch_data():
    ...
```

**Metrics** — Track counters, gauges, histograms:
```python
from utils.metrics import registry
counter = registry.counter("api_requests", "Total API requests")
counter.increment(labels={"method": "GET", "path": "/api/v1/health"})
```

**Event Bus** — Publish/subscribe for decoupled communication:
```python
from utils.event_bus import bus
bus.subscribe("alerts", my_handler)
bus.publish("alerts", {"severity": "critical", "message": "Node down"})
```

**Task Queue** — Submit background work:
```python
from utils.task_queue import queue
task = queue.submit(long_running_fn, args=(arg1,), name="my-task")
status = queue.get_status(task.id)
```

### Provider Architecture

The dashboard supports multiple cluster backends via a provider abstraction layer.
Set `HPC_CLUSTER_TYPE` env var to select the provider (`slurm`, `kubernetes`, `standalone`).

```
providers/
  base.py          — ClusterProvider ABC: defines get_nodes(), get_jobs(), run_command(),
                     submit_job(), get_job_status(). HardwareProvider ABC for BMC access.
  slurm.py         — SLURM via SSH: wraps sinfo/squeue/sbatch/scancel commands
  kubernetes.py    — K8s via kubectl: wraps kubectl get nodes/pods/jobs, kubectl apply
  standalone.py    — No-op provider for demo/testing without any real cluster
  factory.py       — get_provider() singleton factory, reads HPC_CLUSTER_TYPE env var
  hardware/        — BMC hardware providers
    dell_idrac.py  — Dell iDRAC Redfish API
    generic_ipmi.py — Generic IPMI tool interface
```

**Usage pattern:**
```python
from providers.factory import get_provider

provider = get_provider()           # Returns singleton based on HPC_CLUSTER_TYPE
nodes = provider.get_nodes()        # Works for SLURM, K8s, or standalone
result = provider.run_command(cmd)  # Routes to SSH, kubectl, or local exec
```

**Provider selection:**
| `HPC_CLUSTER_TYPE` | Provider | Backend |
|---------------------|----------|---------|
| `slurm` (default) | `SlurmProvider` | SSH to SLURM controller |
| `kubernetes` | `KubernetesProvider` | kubectl commands |
| `standalone` | `StandaloneProvider` | No-op / demo data |

### Python Version
- Target: Python 3.9+ (avoid 3.10+ syntax like `match/case`, `X | Y` union types)
- Use `from __future__ import annotations` for modern type hint syntax
- Use `list[str]` not `List[str]` (with future annotations import)

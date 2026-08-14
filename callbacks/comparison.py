"""
callbacks/comparison.py — Benchmark comparison callbacks.

Populates run dropdowns based on benchmark type, runs side-by-side
comparison, builds delta table and summary cards.
"""
from __future__ import annotations

import csv
import io
import json
import logging
from pathlib import Path
from typing import Any

import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, dcc, html, no_update

from app import app
from config import CARD_BORDER, CHART_LAYOUT
from settings import OUTPUTS_DIR

logger = logging.getLogger(__name__)

_SAFE_OUTPUT_DIR = OUTPUTS_DIR.resolve()


# ── Helpers ──────────────────────────────────────────────────────


def _get_runs_for_type(bench_type: str) -> list[dict[str, str]]:
    """Return dropdown options for a benchmark type."""
    pattern = f"{bench_type}_*.json"
    files = sorted(OUTPUTS_DIR.glob(pattern), reverse=True)
    options = []
    for f in files:
        if f.name.startswith("latest_") or f.name.endswith("_raw.json"):
            continue
        try:
            data = json.loads(f.read_text(errors="replace"))
            job_id = data.get("job_id", "?")
            ts = data.get("timestamp", "")[:19]
            n_nodes = data.get("node_count", len(data.get("nodes", {})))
            options.append({
                "label": f"Job {job_id} \u2014 {ts} ({n_nodes} nodes)",
                "value": str(f),
            })
        except Exception:
            continue
    return options


def _load_run(filepath: str) -> dict[str, Any] | None:
    """Load and return benchmark data from a JSON file."""
    try:
        resolved = Path(filepath).resolve()
        if not str(resolved).startswith(str(_SAFE_OUTPUT_DIR)):
            logger.warning("Blocked path traversal attempt: %s", filepath)
            return None
        return json.loads(resolved.read_text(errors="replace"))
    except Exception as e:
        logger.error("Failed to load run: %s", e)
        return None


def _safe_float(val: Any) -> float:
    """Convert to float, returning 0.0 on failure."""
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def _extract_metrics(data: dict[str, Any], bench_type: str) -> dict[str, dict[str, float]]:
    """Extract per-node metrics dict from benchmark data.

    Returns: {node_name: {metric_name: value, ...}}
    """
    nodes = data.get("nodes", {})
    result = {}

    if bench_type == "stress":
        for name, sections in nodes.items():
            cpu = sections.get("CPU_BENCH", {})
            cpu_p = cpu.get("parsed", {}) if isinstance(cpu, dict) else {}
            disk = sections.get("DISK_BENCH", {})
            disk_p = disk.get("parsed", {}) if isinstance(disk, dict) else {}
            mem = sections.get("MEM_BENCH", {})
            mem_p = mem.get("parsed", {}) if isinstance(mem, dict) else {}
            result[name] = {
                "CPU Multi-core (ms)": _safe_float(cpu_p.get("cpu_elapsed_ms", 0)),
                "CPU Single-core (ms)": _safe_float(cpu_p.get("single_core_ms", 0)),
                "Disk Write (MB/s)": _safe_float(disk_p.get("seq_write_mbps", 0)),
                "Disk Read (MB/s)": _safe_float(disk_p.get("seq_read_mbps", 0)),
                "Disk 4K IOPS": _safe_float(disk_p.get("random_4k_iops", 0)),
                "Memory 512MB (ms)": _safe_float(mem_p.get("mem_512mb_throughput_ms", 0)),
            }

    elif bench_type == "stream":
        for name, nd in nodes.items():
            if isinstance(nd, dict):
                # Support both nested {cpu: {triad_mbs: ...}} and flat {cpu_kernels: ...}
                cpu = nd.get("cpu", {})
                cpu_kernels = nd.get("cpu_kernels", {})
                result[name] = {
                    "Copy (MB/s)": _safe_float(
                        cpu_kernels.get("Copy", cpu.get("copy_mbs", 0))
                    ),
                    "Scale (MB/s)": _safe_float(
                        cpu_kernels.get("Scale", cpu.get("scale_mbs", 0))
                    ),
                    "Add (MB/s)": _safe_float(
                        cpu_kernels.get("Add", cpu.get("add_mbs", 0))
                    ),
                    "Triad (MB/s)": _safe_float(
                        cpu_kernels.get("Triad", cpu.get("triad_mbs", 0))
                    ),
                    "GPU Triad (GB/s)": _safe_float(nd.get("gpu_triad_gbs", 0)),
                }

    elif bench_type == "hpl":
        for name, nd in nodes.items():
            if isinstance(nd, dict):
                result[name] = {
                    "GFlops": _safe_float(nd.get("gflops", 0)),
                    "N (problem size)": _safe_float(nd.get("n", 0)),
                    "Elapsed (s)": _safe_float(nd.get("elapsed_sec", 0)),
                }

    return result


def _compute_deltas(metrics_a: dict[str, dict[str, float]], metrics_b: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    """Compute % change from A to B for each node and metric.

    Returns: list of dicts with Node, Metric, Run A, Run B, Delta, % Change
    """
    rows = []
    all_nodes = sorted(set(metrics_a) | set(metrics_b))
    for node in all_nodes:
        ma = metrics_a.get(node, {})
        mb = metrics_b.get(node, {})
        all_metrics = sorted(set(ma) | set(mb))
        for metric in all_metrics:
            va = ma.get(metric, 0)
            vb = mb.get(metric, 0)
            delta = vb - va
            pct = (delta / va * 100) if va != 0 else 0
            rows.append({
                "Node": node,
                "Metric": metric,
                "Run A": round(va, 2),
                "Run B": round(vb, 2),
                "Delta": round(delta, 2),
                "% Change": round(pct, 1),
            })
    return rows


# ── Callbacks ──────────────────────────────────────────────────────


@app.callback(
    [Output("compare-run-a", "options"),
     Output("compare-run-b", "options")],
    Input("compare-bench-type", "value"),
)
def update_run_dropdowns(bench_type):
    """Populate run dropdowns when bench type changes."""
    if not bench_type:
        return [], []
    options = _get_runs_for_type(bench_type)
    return options, options


@app.callback(
    Output("compare-results", "children"),
    Input("btn-compare", "n_clicks"),
    [State("compare-bench-type", "value"),
     State("compare-run-a", "value"),
     State("compare-run-b", "value")],
    prevent_initial_call=True,
)
def run_comparison(n_clicks, bench_type, run_a_path, run_b_path):
    """Compare two benchmark runs and render results."""
    if not n_clicks or not run_a_path or not run_b_path:
        return html.P("Please select both runs.",
                      className="text-warning text-center py-3")

    data_a = _load_run(run_a_path)
    data_b = _load_run(run_b_path)

    if not data_a or not data_b:
        return html.P("Failed to load one or both runs.",
                      className="text-danger text-center py-3")

    metrics_a = _extract_metrics(data_a, bench_type)
    metrics_b = _extract_metrics(data_b, bench_type)

    if not metrics_a and not metrics_b:
        return html.P("No comparable data found in selected runs.",
                      className="text-muted text-center py-3")

    deltas = _compute_deltas(metrics_a, metrics_b)

    # Summary counts (>1% threshold)
    improved = sum(1 for r in deltas if r["% Change"] > 1)
    regressed = sum(1 for r in deltas if r["% Change"] < -1)
    unchanged = len(deltas) - improved - regressed

    job_a = data_a.get("job_id", "?")
    job_b = data_b.get("job_id", "?")

    # ── Build comparison charts ──────────────────────────────────
    all_nodes = sorted(set(metrics_a) | set(metrics_b))
    if not all_nodes:
        return html.P("No nodes to compare.", className="text-muted")

    # Determine metric names from whichever run has data
    sample = metrics_a.get(all_nodes[0], {}) or metrics_b.get(all_nodes[0], {})
    metric_names = list(sample.keys())

    charts = []
    for metric in metric_names[:4]:  # Show top 4 metrics as charts
        vals_a = [metrics_a.get(n, {}).get(metric, 0) for n in all_nodes]
        vals_b = [metrics_b.get(n, {}).get(metric, 0) for n in all_nodes]

        fig = go.Figure()
        fig.add_trace(go.Bar(
            name=f"Run A (Job {job_a})", x=all_nodes, y=vals_a,
            marker_color="#3498db", opacity=0.8,
            hovertemplate="%{x}<br>Run A: %{y:,.2f}<extra></extra>",
        ))
        fig.add_trace(go.Bar(
            name=f"Run B (Job {job_b})", x=all_nodes, y=vals_b,
            marker_color="#FF9900", opacity=0.8,
            hovertemplate="%{x}<br>Run B: %{y:,.2f}<extra></extra>",
        ))
        fig.update_layout(
            **{**CHART_LAYOUT, "barmode": "group", "height": 280,
               "title": {"text": metric, "font": {"size": 13, "color": "#d1d9e2"}},
               "margin": dict(t=40, b=40),
               "legend": {"orientation": "h", "y": -0.22,
                          "font": {"color": "#8da8c4", "size": 10}}},
        )
        charts.append(
            dbc.Col(dcc.Graph(figure=fig, config={"displayModeBar": False}), md=6)
        )

    # ── Delta table ──────────────────────────────────────────────
    import pandas as pd  # lazy import — only needed during comparison rendering
    df = pd.DataFrame(deltas)

    def _color_pct(val):
        if val > 1:
            return {"color": "#2ecc71"}   # green = improved
        elif val < -1:
            return {"color": "#e74c3c"}   # red = regressed
        return {"color": "#8da8c4"}        # neutral

    table_rows = []
    for _, row in df.iterrows():
        table_rows.append(html.Tr([
            html.Td(row["Node"]),
            html.Td(row["Metric"]),
            html.Td(f"{row['Run A']:,.2f}"),
            html.Td(f"{row['Run B']:,.2f}"),
            html.Td(f"{row['Delta']:+,.2f}"),
            html.Td(f"{row['% Change']:+.1f}%",
                     style=_color_pct(row["% Change"])),
        ]))

    # ── Assemble result layout ───────────────────────────────────
    result = html.Div([
        # Summary badges
        dbc.Row([
            dbc.Col(dbc.Card([
                dbc.CardBody([
                    html.H3(str(improved), className="text-success mb-0"),
                    html.Small("Improved", className="text-muted"),
                ], className="text-center py-2"),
            ], style={"backgroundColor": "#192537",
                      "border": f"1px solid {CARD_BORDER}"}), md=3),
            dbc.Col(dbc.Card([
                dbc.CardBody([
                    html.H3(str(regressed), className="text-danger mb-0"),
                    html.Small("Regressed", className="text-muted"),
                ], className="text-center py-2"),
            ], style={"backgroundColor": "#192537",
                      "border": f"1px solid {CARD_BORDER}"}), md=3),
            dbc.Col(dbc.Card([
                dbc.CardBody([
                    html.H3(str(unchanged), className="text-info mb-0"),
                    html.Small("Unchanged", className="text-muted"),
                ], className="text-center py-2"),
            ], style={"backgroundColor": "#192537",
                      "border": f"1px solid {CARD_BORDER}"}), md=3),
            dbc.Col(dbc.Card([
                dbc.CardBody([
                    html.H3(f"Job {job_a} vs {job_b}",
                             style={"fontSize": "14px"}, className="mb-0"),
                    html.Small(bench_type.upper(), className="text-muted"),
                ], className="text-center py-2"),
            ], style={"backgroundColor": "#192537",
                      "border": f"1px solid {CARD_BORDER}"}), md=3),
        ], className="mb-3"),

        # Charts
        dbc.Row(charts, className="mb-3"),

        # Delta table
        dbc.Card([
            dbc.CardHeader("Detailed Comparison",
                           style={"backgroundColor": "#1a2b40",
                                  "color": "#d1d9e2"}),
            dbc.CardBody([
                html.Div([
                    dbc.Table([
                        html.Thead(html.Tr([
                            html.Th("Node"), html.Th("Metric"),
                            html.Th("Run A"), html.Th("Run B"),
                            html.Th("Delta"), html.Th("% Change"),
                        ])),
                        html.Tbody(table_rows),
                    ], bordered=True, dark=True, hover=True,
                       responsive=True, size="sm"),
                ], style={"maxHeight": "400px", "overflowY": "auto"}),
            ], style={"padding": "0"}),
        ], style={"backgroundColor": "#192537",
                  "border": f"1px solid {CARD_BORDER}"}),
    ])

    return result


@app.callback(
    Output("compare-download", "data"),
    Input("btn-compare", "n_clicks"),
    [State("compare-bench-type", "value"),
     State("compare-run-a", "value"),
     State("compare-run-b", "value")],
    prevent_initial_call=True,
)
def download_comparison_csv(n_clicks, bench_type, run_a_path, run_b_path):
    """Export comparison as CSV on every compare click."""
    if not n_clicks or not run_a_path or not run_b_path:
        return no_update

    data_a = _load_run(run_a_path)
    data_b = _load_run(run_b_path)
    if not data_a or not data_b:
        return no_update

    metrics_a = _extract_metrics(data_a, bench_type)
    metrics_b = _extract_metrics(data_b, bench_type)
    deltas = _compute_deltas(metrics_a, metrics_b)

    if not deltas:
        return no_update

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=deltas[0].keys())
    writer.writeheader()
    writer.writerows(deltas)

    job_a = data_a.get("job_id", "?")
    job_b = data_b.get("job_id", "?")
    return dict(
        content=buf.getvalue(),
        filename=f"compare_{bench_type}_{job_a}_vs_{job_b}.csv",
    )

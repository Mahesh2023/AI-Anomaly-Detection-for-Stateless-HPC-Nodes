"""Callbacks for the BMC/iDRAC configuration form.

Handles add/remove/load/save/validate operations for the BMC inventory
table on the Setup page.
"""
from __future__ import annotations

import csv
import logging
import re
from pathlib import Path

import dash
from dash import ALL, Input, Output, State, html

from app import app
from layouts.bmc_config import _bmc_row
from settings import BMC_INVENTORY_FILE

logger = logging.getLogger(__name__)

# Pre-compiled IPv4 validation pattern
_IPV4_RE = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)$"
)


def is_valid_ipv4(ip: str) -> bool:
    """Return *True* if *ip* is a syntactically valid IPv4 address."""
    return bool(_IPV4_RE.match(ip.strip())) if ip else False


def _load_bmc_csv() -> list[dict]:
    """Load BMC entries from the inventory CSV file.

    Returns a list of dicts with keys: ``ip``, ``hostname``, ``profile``,
    ``group``.  The CSV on disk has columns ``ip,profile,group`` (no
    hostname column), so *hostname* defaults to an empty string.
    """
    path = Path(BMC_INVENTORY_FILE)
    if not path.exists():
        return []
    entries: list[dict] = []
    with open(path, newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            return []
        # Normalise header names so look-ups are resilient to whitespace
        header = [h.strip().lower() for h in header]
        for row in reader:
            if not row or not row[0].strip():
                continue
            entry: dict = {
                "ip": row[0].strip() if len(row) > 0 else "",
                "hostname": "",
                "profile": "slurm_node_x86_64",
                "group": "",
            }
            # Map by header position — support both old (ip,profile,group)
            # and new (ip,hostname,profile,group) CSV layouts.
            if "hostname" in header:
                idx_h = header.index("hostname")
                if idx_h < len(row):
                    entry["hostname"] = row[idx_h].strip()
            if "profile" in header:
                idx_p = header.index("profile")
                if idx_p < len(row):
                    entry["profile"] = row[idx_p].strip()
            if "group" in header:
                idx_g = header.index("group")
                if idx_g < len(row):
                    entry["group"] = row[idx_g].strip()
            entries.append(entry)
    return entries


def _save_bmc_csv(entries: list[dict]) -> None:
    """Write BMC entries to the inventory CSV file.

    Always writes the four-column header ``ip,hostname,profile,group``.
    """
    path = Path(BMC_INVENTORY_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["ip", "hostname", "profile", "group"])
        for e in entries:
            writer.writerow([
                e.get("ip", ""),
                e.get("hostname", ""),
                e.get("profile", "slurm_node_x86_64"),
                e.get("group", ""),
            ])


# ── Callback 1 & 6: update the data store (add row / load CSV) ──────────

@app.callback(
    Output("bmc-data-store", "data"),
    [
        Input("btn-add-bmc-row", "n_clicks"),
        Input("btn-load-bmc-csv", "n_clicks"),
    ],
    State("bmc-data-store", "data"),
    prevent_initial_call=True,
)
def update_bmc_store(
    add_clicks: int | None,
    load_clicks: int | None,
    current_data: list[dict],
) -> list[dict]:
    """Add an empty row or reload all rows from the CSV file."""
    ctx = dash.callback_context
    if not ctx.triggered:
        return current_data
    trigger = ctx.triggered[0]["prop_id"].split(".")[0]

    if trigger == "btn-add-bmc-row":
        return (current_data or []) + [
            {"ip": "", "hostname": "", "profile": "slurm_node_x86_64", "group": ""}
        ]
    if trigger == "btn-load-bmc-csv":
        return _load_bmc_csv()
    return current_data


# ── Callback 2: render table body from the store ────────────────────────

@app.callback(
    Output("bmc-table-body", "children"),
    Input("bmc-data-store", "data"),
)
def render_bmc_table(data: list[dict] | None) -> list:
    """Render BMC table rows from store data."""
    if not data:
        return [
            html.Tr(
                html.Td(
                    "No BMC entries. Click '+ Add Node' or 'Load from CSV' to begin.",
                    colSpan=5,
                    style={
                        "color": "#4a6480",
                        "padding": "20px",
                        "textAlign": "center",
                    },
                )
            )
        ]
    rows: list = []
    for i, entry in enumerate(data):
        rows.append(
            _bmc_row(
                i,
                entry.get("ip", ""),
                entry.get("hostname", ""),
                entry.get("profile", "slurm_node_x86_64"),
                entry.get("group", ""),
            )
        )
    return rows


# ── Callback 3: remove a row ────────────────────────────────────────────

@app.callback(
    Output("bmc-data-store", "data", allow_duplicate=True),
    Input({"type": "bmc-remove", "index": ALL}, "n_clicks"),
    State("bmc-data-store", "data"),
    prevent_initial_call=True,
)
def remove_bmc_row(
    n_clicks_list: list[int | None],
    current_data: list[dict],
) -> list[dict]:
    """Remove the row whose '×' button was clicked."""
    ctx = dash.callback_context
    if not ctx.triggered:
        return current_data

    # Determine which button actually fired
    import json as _json

    prop_id = ctx.triggered[0]["prop_id"]
    # prop_id looks like '{"index":2,"type":"bmc-remove"}.n_clicks'
    try:
        id_part = prop_id.split(".")[0]
        id_dict = _json.loads(id_part)
        idx = id_dict["index"]
    except (ValueError, KeyError):
        return current_data

    if current_data and 0 <= idx < len(current_data):
        return [e for i, e in enumerate(current_data) if i != idx]
    return current_data


# ── Callback 4: save to CSV ─────────────────────────────────────────────

@app.callback(
    Output("bmc-config-status", "children"),
    Input("btn-save-bmc-csv", "n_clicks"),
    [
        State({"type": "bmc-ip", "index": ALL}, "value"),
        State({"type": "bmc-hostname", "index": ALL}, "value"),
        State({"type": "bmc-profile", "index": ALL}, "value"),
        State({"type": "bmc-group", "index": ALL}, "value"),
    ],
    prevent_initial_call=True,
)
def save_bmc_csv(
    n_clicks: int | None,
    ips: list[str],
    hostnames: list[str],
    profiles: list[str],
    groups: list[str],
) -> html.Div | str:
    """Validate inputs and write to the BMC inventory CSV."""
    if not ips:
        return html.Div(
            "Nothing to save \u2014 add at least one BMC entry first.",
            style={"color": "#f39c12"},
        )

    entries: list[dict] = []
    errors: list[str] = []
    for i, ip in enumerate(ips):
        ip_val = (ip or "").strip()
        if not ip_val:
            # skip completely empty rows
            continue
        if not is_valid_ipv4(ip_val):
            errors.append(f"Row {i + 1}: '{ip_val}' is not a valid IPv4 address")
            continue
        entries.append({
            "ip": ip_val,
            "hostname": (hostnames[i] if i < len(hostnames) else "").strip(),
            "profile": (profiles[i] if i < len(profiles) else "slurm_node_x86_64") or "slurm_node_x86_64",
            "group": (groups[i] if i < len(groups) else "").strip(),
        })

    if errors:
        return html.Div(
            [
                html.Div(
                    f"Validation failed ({len(errors)} issue(s)):",
                    style={"color": "#e74c3c", "fontWeight": "bold", "marginBottom": "4px"},
                ),
            ]
            + [html.Div(e, style={"color": "#e74c3c", "fontSize": "0.85rem"}) for e in errors],
        )

    if not entries:
        return html.Div(
            "No valid entries to save \u2014 all rows were empty.",
            style={"color": "#f39c12"},
        )

    try:
        _save_bmc_csv(entries)
        return html.Div(
            f"\u2713 Saved {len(entries)} BMC entries to {BMC_INVENTORY_FILE}",
            style={"color": "#2ecc71", "fontWeight": "bold"},
        )
    except Exception as exc:
        logger.exception("Failed to save BMC CSV")
        return html.Div(
            f"Error saving CSV: {exc}",
            style={"color": "#e74c3c"},
        )


# ── Callback 5: validate BMCs ───────────────────────────────────────────

@app.callback(
    Output("bmc-validation-results", "children"),
    Input("btn-validate-bmcs", "n_clicks"),
    State({"type": "bmc-ip", "index": ALL}, "value"),
    prevent_initial_call=True,
)
def validate_bmcs(
    n_clicks: int | None,
    ips: list[str],
) -> html.Div | str:
    """Validate each BMC IP address format and display results."""
    if not ips:
        return html.Div(
            "No BMC entries to validate.",
            style={"color": "#f39c12"},
        )

    results: list = []
    valid_count = 0
    invalid_count = 0
    skipped_count = 0

    for _i, ip in enumerate(ips):
        ip_val = (ip or "").strip()
        if not ip_val:
            skipped_count += 1
            continue
        if is_valid_ipv4(ip_val):
            valid_count += 1
            results.append(
                html.Div(
                    [
                        html.Span("\u2713 ", style={"color": "#2ecc71"}),
                        html.Span(
                            ip_val,
                            style={"fontFamily": "monospace", "marginRight": "8px"},
                        ),
                        html.Span(
                            "Valid IPv4 format",
                            style={"color": "#4a6480", "fontSize": "0.85rem"},
                        ),
                    ],
                    style={"padding": "2px 0"},
                )
            )
        else:
            invalid_count += 1
            results.append(
                html.Div(
                    [
                        html.Span("\u2717 ", style={"color": "#e74c3c"}),
                        html.Span(
                            ip_val,
                            style={"fontFamily": "monospace", "marginRight": "8px"},
                        ),
                        html.Span(
                            "Invalid IPv4 format",
                            style={"color": "#e74c3c", "fontSize": "0.85rem"},
                        ),
                    ],
                    style={"padding": "2px 0"},
                )
            )

    summary_color = "#2ecc71" if invalid_count == 0 else "#e74c3c"
    summary = html.Div(
        f"Validation: {valid_count} valid, {invalid_count} invalid"
        + (f", {skipped_count} skipped (empty)" if skipped_count else ""),
        style={
            "color": summary_color,
            "fontWeight": "bold",
            "marginBottom": "8px",
            "fontSize": "0.9rem",
        },
    )

    return html.Div(
        [summary] + results,
        style={
            "backgroundColor": "#1a1a2e",
            "borderRadius": "8px",
            "padding": "12px",
            "marginBottom": "16px",
        },
    )


# ── Callback 6: bulk-add IPs from textarea ──────────────────────────────

def _parse_bulk_ips(text: str) -> list[str]:
    """Parse IPs from free-form text (newline / comma / space separated)."""
    # Replace commas and semicolons with spaces, then split on whitespace
    normalised = text.replace(",", " ").replace(";", " ")
    return [tok.strip() for tok in normalised.split() if tok.strip()]


@app.callback(
    [
        Output("bmc-data-store", "data", allow_duplicate=True),
        Output("bmc-quick-add-status", "children", allow_duplicate=True),
        Output("bmc-bulk-ips", "value"),
    ],
    Input("btn-bulk-add-ips", "n_clicks"),
    [
        State("bmc-bulk-ips", "value"),
        State("bmc-data-store", "data"),
    ],
    prevent_initial_call=True,
)
def bulk_add_ips(
    n_clicks: int | None,
    raw_text: str | None,
    current_data: list[dict],
) -> tuple[list[dict], html.Div | str, str]:
    """Parse the textarea and add all valid IPs to the BMC store."""
    if not raw_text or not raw_text.strip():
        return (
            current_data or [],
            html.Div("No IPs entered.", style={"color": "#f39c12"}),
            raw_text or "",
        )

    tokens = _parse_bulk_ips(raw_text)
    added: list[str] = []
    invalid: list[str] = []
    existing_ips = {e.get("ip", "") for e in (current_data or [])}
    new_data = list(current_data or [])

    for tok in tokens:
        if not is_valid_ipv4(tok):
            invalid.append(tok)
            continue
        if tok in existing_ips:
            # skip duplicates
            continue
        new_data.append({
            "ip": tok,
            "hostname": "",
            "profile": "slurm_node_x86_64",
            "group": "",
        })
        existing_ips.add(tok)
        added.append(tok)

    parts: list = []
    if added:
        parts.append(
            html.Div(
                f"Added {len(added)} iDRAC IP(s).",
                style={"color": "#2ecc71", "fontWeight": "bold"},
            )
        )
    if invalid:
        parts.append(
            html.Div(
                f"Skipped {len(invalid)} invalid: {', '.join(invalid)}",
                style={"color": "#e74c3c", "fontSize": "0.85rem"},
            )
        )
    if not added and not invalid:
        parts.append(
            html.Div("All IPs already in the table.", style={"color": "#f39c12"}),
        )

    status = html.Div(parts) if parts else ""
    # Clear the textarea on success
    return new_data, status, "" if added else (raw_text or "")


# ── Callback 7: generate IP range and add ───────────────────────────────

@app.callback(
    [
        Output("bmc-data-store", "data", allow_duplicate=True),
        Output("bmc-quick-add-status", "children"),
    ],
    Input("btn-range-add-ips", "n_clicks"),
    [
        State("bmc-range-base", "value"),
        State("bmc-range-start", "value"),
        State("bmc-range-end", "value"),
        State("bmc-data-store", "data"),
    ],
    prevent_initial_call=True,
)
def range_add_ips(
    n_clicks: int | None,
    base: str | None,
    start: int | None,
    end: int | None,
    current_data: list[dict],
) -> tuple[list[dict], html.Div | str]:
    """Generate an IP range and add all IPs to the BMC store."""
    base = (base or "").strip().rstrip(".")
    if not base:
        return (
            current_data or [],
            html.Div(
                "Enter a base IP prefix (e.g. 10.44.7).",
                style={"color": "#f39c12"},
            ),
        )
    if start is None or end is None:
        return (
            current_data or [],
            html.Div(
                "Enter both start and end values for the range.",
                style={"color": "#f39c12"},
            ),
        )

    start_int = int(start)
    end_int = int(end)
    if start_int > end_int:
        start_int, end_int = end_int, start_int
    if start_int < 0 or end_int > 255:
        return (
            current_data or [],
            html.Div(
                "Range values must be between 0 and 255.",
                style={"color": "#e74c3c"},
            ),
        )
    if (end_int - start_int + 1) > 256:
        return (
            current_data or [],
            html.Div(
                "Range too large (max 256 addresses).",
                style={"color": "#e74c3c"},
            ),
        )

    existing_ips = {e.get("ip", "") for e in (current_data or [])}
    new_data = list(current_data or [])
    added = 0
    skipped = 0

    for octet in range(start_int, end_int + 1):
        ip = f"{base}.{octet}"
        if not is_valid_ipv4(ip):
            continue
        if ip in existing_ips:
            skipped += 1
            continue
        new_data.append({
            "ip": ip,
            "hostname": "",
            "profile": "slurm_node_x86_64",
            "group": "",
        })
        existing_ips.add(ip)
        added += 1

    parts: list = []
    if added:
        parts.append(
            html.Div(
                f"Added {added} iDRAC IP(s) from range "
                f"{base}.{start_int} - {base}.{end_int}.",
                style={"color": "#2ecc71", "fontWeight": "bold"},
            )
        )
    if skipped:
        parts.append(
            html.Div(
                f"Skipped {skipped} duplicate(s).",
                style={"color": "#f39c12", "fontSize": "0.85rem"},
            )
        )
    if not added and not skipped:
        parts.append(
            html.Div(
                "No valid IPs generated. Check your base prefix.",
                style={"color": "#e74c3c"},
            ),
        )

    return new_data, html.Div(parts) if parts else ""

#!/usr/bin/env bash
#
# setup_grafana.sh — Install & configure Prometheus + Grafana on the OIM node.
#
# Deploys:
#   1. HPC metrics exporter   (port 9101)  — reads JSON outputs, exposes /metrics
#   2. Prometheus              (port 9091)  — scrapes the exporter
#   3. Grafana                 (port 3000)  — visualises with a provisioned dashboard
#
# Usage:
#   chmod +x grafana/setup_grafana.sh
#   sudo ./grafana/setup_grafana.sh
#
# The script is idempotent — safe to re-run.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

PROM_VERSION="2.51.2"
PROM_ARCH="linux-arm64"       # change to linux-amd64 for x86
GRAFANA_VERSION="11.4.0"

PROM_PORT=9091                # avoid conflict with cockpit on 9090
EXPORTER_PORT=9101
GRAFANA_PORT=3000

PROM_DIR="/opt/prometheus"
GRAFANA_CONF="/etc/grafana"
GRAFANA_DASH="/etc/grafana/dashboards"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
info()  { echo -e "\033[1;32m[INFO]\033[0m $*"; }
warn()  { echo -e "\033[1;33m[WARN]\033[0m $*"; }
err()   { echo -e "\033[1;31m[ERR ]\033[0m $*"; exit 1; }

need_root() {
    [[ $EUID -eq 0 ]] || err "This script must be run as root (try: sudo $0)"
}

detect_arch() {
    local arch
    arch="$(uname -m)"
    case "$arch" in
        x86_64)  PROM_ARCH="linux-amd64" ;;
        aarch64) PROM_ARCH="linux-arm64" ;;
        *)       warn "Unknown arch $arch — defaulting to linux-amd64"
                 PROM_ARCH="linux-amd64" ;;
    esac
    info "Detected architecture: $arch -> $PROM_ARCH"
}

# ---------------------------------------------------------------------------
# 1. Metrics Exporter
# ---------------------------------------------------------------------------
setup_exporter() {
    info "Setting up HPC metrics exporter on port ${EXPORTER_PORT}..."

    cat > /etc/systemd/system/hpc-metrics-exporter.service << EOFUNIT
[Unit]
Description=HPC Prometheus Metrics Exporter
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=${PROJECT_DIR}
ExecStart=/usr/bin/python3 ${SCRIPT_DIR}/metrics_exporter.py --port ${EXPORTER_PORT}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOFUNIT

    systemctl daemon-reload
    systemctl enable --now hpc-metrics-exporter
    info "Metrics exporter running on :${EXPORTER_PORT}/metrics"
}

# ---------------------------------------------------------------------------
# 2. Prometheus
# ---------------------------------------------------------------------------
setup_prometheus() {
    info "Setting up Prometheus ${PROM_VERSION}..."

    if command -v prometheus &>/dev/null; then
        info "Prometheus binary already exists, skipping download"
    else
        local tarball="prometheus-${PROM_VERSION}.${PROM_ARCH}.tar.gz"
        local url="https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/${tarball}"

        if [[ -f "/tmp/${tarball}" ]]; then
            info "Using cached /tmp/${tarball}"
        else
            info "Downloading Prometheus from ${url}..."
            if ! curl -fSL -o "/tmp/${tarball}" "${url}" 2>/dev/null; then
                warn "Download failed (DNS may be broken). Trying offline fallback..."
                if [[ -f "${SCRIPT_DIR}/${tarball}" ]]; then
                    cp "${SCRIPT_DIR}/${tarball}" "/tmp/${tarball}"
                else
                    warn "No offline tarball found at ${SCRIPT_DIR}/${tarball}"
                    warn "Please download Prometheus manually and place at /tmp/${tarball}"
                    warn "URL: ${url}"
                    warn "Skipping Prometheus installation."
                    return 1
                fi
            fi
        fi

        mkdir -p "${PROM_DIR}"
        tar -xzf "/tmp/${tarball}" -C "${PROM_DIR}" --strip-components=1
        ln -sf "${PROM_DIR}/prometheus" /usr/local/bin/prometheus
        ln -sf "${PROM_DIR}/promtool"   /usr/local/bin/promtool
    fi

    # Write config (adjust exporter port)
    mkdir -p "${PROM_DIR}"
    sed "s/localhost:9101/localhost:${EXPORTER_PORT}/g; s/localhost:9090/localhost:${PROM_PORT}/g" \
        "${SCRIPT_DIR}/prometheus.yml" > "${PROM_DIR}/prometheus.yml"

    mkdir -p "${PROM_DIR}/data"

    cat > /etc/systemd/system/prometheus.service << EOFUNIT
[Unit]
Description=Prometheus Monitoring
After=network.target

[Service]
Type=simple
User=root
ExecStart=/usr/local/bin/prometheus \\
    --config.file=${PROM_DIR}/prometheus.yml \\
    --storage.tsdb.path=${PROM_DIR}/data \\
    --web.listen-address=:${PROM_PORT} \\
    --storage.tsdb.retention.time=30d
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOFUNIT

    systemctl daemon-reload
    systemctl enable --now prometheus
    info "Prometheus running on :${PROM_PORT}"
}

# ---------------------------------------------------------------------------
# 3. Grafana
# ---------------------------------------------------------------------------
setup_grafana() {
    info "Setting up Grafana..."

    if command -v grafana-server &>/dev/null; then
        info "Grafana already installed"
    else
        # Try RPM install
        local rpm_url="https://dl.grafana.com/oss/release/grafana-${GRAFANA_VERSION}-1.$(uname -m).rpm"
        if [[ "$(uname -m)" == "aarch64" ]]; then
            rpm_url="https://dl.grafana.com/oss/release/grafana-${GRAFANA_VERSION}-1.aarch64.rpm"
        else
            rpm_url="https://dl.grafana.com/oss/release/grafana-${GRAFANA_VERSION}-1.x86_64.rpm"
        fi

        if [[ -f "/tmp/grafana.rpm" ]]; then
            info "Using cached /tmp/grafana.rpm"
        else
            info "Downloading Grafana from ${rpm_url}..."
            if ! curl -fSL -o "/tmp/grafana.rpm" "${rpm_url}" 2>/dev/null; then
                warn "Download failed (DNS may be broken)."
                if [[ -f "${SCRIPT_DIR}/grafana.rpm" ]]; then
                    cp "${SCRIPT_DIR}/grafana.rpm" "/tmp/grafana.rpm"
                else
                    warn "No offline RPM found at ${SCRIPT_DIR}/grafana.rpm"
                    warn "Please download Grafana RPM manually and place at /tmp/grafana.rpm"
                    warn "URL: ${rpm_url}"
                    warn "Skipping Grafana installation."
                    return 1
                fi
            fi
        fi

        rpm -Uvh /tmp/grafana.rpm || dnf install -y /tmp/grafana.rpm || yum install -y /tmp/grafana.rpm
    fi

    # Grafana config overrides
    mkdir -p /etc/grafana
    cat > /etc/grafana/grafana.ini << EOFINI
[server]
http_port = ${GRAFANA_PORT}
root_url = http://%(domain)s:${GRAFANA_PORT}/

[security]
admin_user = admin
admin_password = CHANGE_ME_IN_PRODUCTION

[auth.anonymous]
enabled = true
org_role = Viewer

[paths]
provisioning = /etc/grafana/provisioning

[dashboards]
default_home_dashboard_path = /etc/grafana/dashboards/hpc_cluster_overview.json
EOFINI

    # Provisioning
    mkdir -p /etc/grafana/provisioning/datasources
    mkdir -p /etc/grafana/provisioning/dashboards
    mkdir -p /etc/grafana/dashboards

    # Datasource — point to our Prometheus on custom port
    sed "s|http://localhost:9090|http://localhost:${PROM_PORT}|g" \
        "${SCRIPT_DIR}/provisioning/datasources/prometheus.yml" \
        > /etc/grafana/provisioning/datasources/prometheus.yml

    cp "${SCRIPT_DIR}/provisioning/dashboards/hpc.yml" \
       /etc/grafana/provisioning/dashboards/hpc.yml

    cp "${SCRIPT_DIR}/dashboards/hpc_cluster_overview.json" \
       /etc/grafana/dashboards/hpc_cluster_overview.json

    systemctl daemon-reload
    systemctl enable --now grafana-server
    info "Grafana running on :${GRAFANA_PORT}"
    info "  Login: admin / hpcadmin"
    info "  Dashboard: http://localhost:${GRAFANA_PORT}/d/hpc-cluster-overview"
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
main() {
    need_root
    detect_arch

    echo ""
    info "=== HPC Monitoring Stack Setup ==="
    info "  Project:    ${PROJECT_DIR}"
    info "  Exporter:   :${EXPORTER_PORT}/metrics"
    info "  Prometheus:  :${PROM_PORT}"
    info "  Grafana:     :${GRAFANA_PORT}"
    echo ""

    setup_exporter

    if ! setup_prometheus; then
        warn "Prometheus setup incomplete — exporter is running standalone"
    fi

    if ! setup_grafana; then
        warn "Grafana setup incomplete — Prometheus + exporter are running"
    fi

    echo ""
    info "=== Setup Complete ==="
    info ""
    info "Services:"
    info "  systemctl status hpc-metrics-exporter"
    info "  systemctl status prometheus"
    info "  systemctl status grafana-server"
    info ""
    info "Endpoints:"
    info "  Metrics:    http://$(hostname -I | awk '{print $1}'):${EXPORTER_PORT}/metrics"
    info "  Prometheus: http://$(hostname -I | awk '{print $1}'):${PROM_PORT}"
    info "  Grafana:    http://$(hostname -I | awk '{print $1}'):${GRAFANA_PORT}"
    info "  Dashboard:  http://$(hostname -I | awk '{print $1}'):${GRAFANA_PORT}/d/hpc-cluster-overview"
    info ""
    info "Grafana login: admin / hpcadmin"
}

main "$@"

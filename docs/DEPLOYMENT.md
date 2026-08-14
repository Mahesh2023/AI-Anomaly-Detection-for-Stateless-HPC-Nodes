# Deployment Guide

## Quick Deploy (Direct)

### Prerequisites
- Python 3.10+ (3.12 recommended)
- pip or uv package manager
- SSH access to SLURM controller
- ClusterShell (optional, for direct IB testing)

### Steps

1. Clone the repository:
   ```bash
   git clone <repo-url>
   cd AI-Anomaly-Detection-for-Stateless-HPC-Nodes-
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   # Optional: AI analysis
   pip install llama-cpp-python huggingface-hub
   ```

3. Configure environment:
   ```bash
   cp .env.example .env
   # Edit .env with your cluster settings:
   #   HPC_SLURM_CONTROLLER=root@your-controller
   #   IDRAC_PASS=your-bmc-password
   #   HPC_GRAFANA_URL=http://your-grafana:3000
   ```

4. Start the dashboard:
   ```bash
   python dashboard.py --port 8050
   ```

5. Open in browser: `http://<server-ip>:8050`

## Systemd Service (Production)

### Install Services

```bash
# Copy service files
sudo cp systemd/*.service systemd/*.timer /etc/systemd/system/

# Reload systemd
sudo systemctl daemon-reload

# Enable and start dashboard
sudo systemctl enable --now hpc-dashboard.service

# Enable and start metrics exporter
sudo systemctl enable --now hpc-metrics-exporter.service

# Enable periodic health checks (every 30 min)
sudo systemctl enable --now hpc-healthcheck.timer
```

### Manage Services

```bash
# Check status
sudo systemctl status hpc-dashboard

# View logs
sudo journalctl -u hpc-dashboard -f

# Restart
sudo systemctl restart hpc-dashboard
```

## Docker Deployment

### Build and Run

```bash
# Build image
docker build -t hpc-dashboard .

# Run with env file
docker run -d \
  --name hpc-dashboard \
  -p 8050:8050 \
  --env-file .env \
  -v $(pwd)/outputs:/app/outputs \
  --restart unless-stopped \
  hpc-dashboard
```

### Docker Compose

```yaml
version: '3.8'
services:
  dashboard:
    build: .
    ports:
      - "8050:8050"
    env_file: .env
    volumes:
      - ./outputs:/app/outputs
    restart: unless-stopped
    
  prometheus:
    image: prom/prometheus:latest
    ports:
      - "9090:9090"
    volumes:
      - ./grafana/prometheus.yml:/etc/prometheus/prometheus.yml
    restart: unless-stopped
    
  grafana:
    image: grafana/grafana:latest
    ports:
      - "3000:3000"
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=${HPC_GRAFANA_ADMIN_PASS:-admin}
    restart: unless-stopped
```

## Grafana + Prometheus Setup

### Start the Metrics Exporter

The built-in exporter serves Prometheus metrics on port 9101:

```bash
python grafana/metrics_exporter.py
```

### Configure Prometheus

Add to `prometheus.yml`:
```yaml
scrape_configs:
  - job_name: 'hpc-dashboard'
    static_configs:
      - targets: ['localhost:9101']
    scrape_interval: 30s
```

### Import Grafana Dashboards

1. Open Grafana (http://localhost:3000)
2. Go to Dashboards → Import
3. Upload JSON files from `grafana/dashboards/` directory

## Troubleshooting

### Dashboard won't start
- Check Python version: `python3 --version` (need 3.10+)
- Check dependencies: `pip install -r requirements.txt`
- Check port availability: `ss -tlnp | grep 8050`

### SSH/SLURM operations fail
- Verify SSH access: `ssh $HPC_SLURM_CONTROLLER hostname`
- Check that `StrictHostKeyChecking=no` is set (or add host keys)
- Verify SLURM is running: `ssh $HPC_SLURM_CONTROLLER sinfo`

### BMC operations fail
- Verify iDRAC credentials in `.env` (IDRAC_USER, IDRAC_PASS)
- Test: `curl -k -u $IDRAC_USER:$IDRAC_PASS https://<bmc-ip>/redfish/v1/`

### No benchmark results showing
- Check outputs directory: `ls -la outputs/`
- Verify SLURM controller is reachable
- Check logs: `journalctl -u hpc-dashboard -n 50`

# HPC Anomaly Detection Dashboard
# Build: docker build -t hpc-dashboard .
# Run:   docker run -d -p 8050:8050 --env-file .env hpc-dashboard

FROM python:3.12-slim AS base

# System dependencies for ClusterShell and SSH
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    ipmitool \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (better layer caching)
COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

# Create outputs directory
RUN mkdir -p outputs

# Default port
EXPOSE 8050

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8050/')" || exit 1

# Run dashboard
CMD ["python3", "dashboard.py", "--port", "8050"]

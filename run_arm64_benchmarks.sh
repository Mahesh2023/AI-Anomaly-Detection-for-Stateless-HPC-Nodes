#!/bin/bash
# Build and run containerized benchmarks for NVIDIA GB200 on ARM64 nodes

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

hr() { 
    printf '%*s\n' 80 | tr ' ' '='
    echo -e "${BLUE}$1${NC}"
    printf '%*s\n' 80 | tr ' ' '='
}

# Check ARM64 architecture
check_architecture() {
    hr "CHECKING ARCHITECTURE"
    
    local arch=$(uname -m)
    echo -e "${BLUE}System Architecture: $arch${NC}"
    
    if [ "$arch" = "aarch64" ] || [ "$arch" = "arm64" ]; then
        echo -e "${GREEN}✓ ARM64 architecture detected${NC}"
        return 0
    else
        echo -e "${YELLOW}⚠ Warning: Not ARM64 architecture ($arch)${NC}"
        echo -e "${YELLOW}⚠ These containers are optimized for ARM64${NC}"
        return 1
    fi
}

# Check prerequisites
check_prerequisites() {
    hr "CHECKING PREREQUISITES"
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        echo -e "${RED}ERROR: Docker is not installed${NC}"
        echo -e "${YELLOW}Install Docker for ARM64:${NC}"
        echo "curl -fsSL https://get.docker.com -o get-docker.sh"
        echo "sudo sh get-docker.sh"
        echo "sudo usermod -aG docker \$USER"
        exit 1
    fi
    
    # Check Docker Compose
    if ! command -v docker-compose &> /dev/null; then
        echo -e "${RED}ERROR: Docker Compose is not installed${NC}"
        exit 1
    fi
    
    # Check if we're on ARM64
    check_architecture
    
    # Check NVIDIA Docker runtime
    if ! docker run --rm --gpus all nvidia/cuda:12.4-base-ubuntu22.04-arm64 nvidia-smi &> /dev/null; then
        echo -e "${RED}ERROR: NVIDIA Docker runtime is not available${NC}"
        echo -e "${YELLOW}Please install nvidia-docker2 for ARM64 and restart Docker${NC}"
        exit 1
    fi
    
    # Check GPU
    if ! command -v nvidia-smi &> /dev/null; then
        echo -e "${RED}ERROR: nvidia-smi is not available${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}✓ All prerequisites satisfied${NC}"
    
    # Show GPU info
    echo -e "${BLUE}GPU Information:${NC}"
    nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader
}

# Build containers with ARM64 optimization
build_containers() {
    hr "BUILDING ARM64 CONTAINERS"
    
    cd "$PROJECT_ROOT"
    
    echo -e "${YELLOW}Building HPL benchmark container for ARM64...${NC}"
    docker-compose build hpl-benchmark
    
    echo -e "${YELLOW}Building STREAM benchmark container for ARM64...${NC}"
    docker-compose build stream-benchmark
    
    echo -e "${GREEN}✓ All ARM64 containers built successfully${NC}"
}

# Run HPL benchmark
run_hpl() {
    hr "RUNNING HPL BENCHMARK ON ARM64"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting HPL benchmark container (ARM64)...${NC}"
    docker-compose --profile hpl up -d
    
    echo -e "${YELLOW}Running HPL benchmark on ARM64...${NC}"
    docker-compose exec hpl-benchmark /benchmark/hpl_benchmark_container.sh
    
    echo -e "${GREEN}✓ HPL benchmark completed on ARM64${NC}"
}

# Run STREAM benchmark
run_stream() {
    hr "RUNNING STREAM BENCHMARK ON ARM64"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting STREAM benchmark container (ARM64)...${NC}"
    docker-compose --profile stream up -d
    
    echo -e "${YELLOW}Running STREAM benchmark on ARM64...${NC}"
    docker-compose exec stream-benchmark /benchmark/stream_benchmark_container.sh
    
    echo -e "${GREEN}✓ STREAM benchmark completed on ARM64${NC}"
}

# Run all benchmarks
run_all() {
    hr "RUNNING ALL BENCHMARKS ON ARM64"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting all ARM64 benchmark containers...${NC}"
    docker-compose --profile all up -d
    
    echo -e "${YELLOW}Running HPL benchmark on ARM64...${NC}"
    docker-compose exec hpl-benchmark /benchmark/hpl_benchmark_container.sh
    
    echo -e "${YELLOW}Running STREAM benchmark on ARM64...${NC}"
    docker-compose exec stream-benchmark /benchmark/stream_benchmark_container.sh
    
    echo -e "${GREEN}✓ All benchmarks completed on ARM64${NC}"
}

# Stop containers
stop_containers() {
    hr "STOPPING CONTAINERS"
    
    cd "$PROJECT_ROOT"
    
    echo -e "${YELLOW}Stopping all benchmark containers...${NC}"
    docker-compose --profile all down
    
    echo -e "${GREEN}✓ All containers stopped${NC}"
}

# Show results
show_results() {
    hr "BENCHMARK RESULTS"
    
    cd "$PROJECT_ROOT"
    
    if [ -d "outputs" ] && [ "$(ls -A outputs)" ]; then
        echo -e "${BLUE}Available result files:${NC}"
        ls -la outputs/
        
        echo -e "${BLUE}Latest HPL results:${NC}"
        find outputs -name "hpl_results_*.txt" -type f -exec ls -lt {} + | head -1 | awk '{print $9}' | xargs tail -20
        
        echo -e "${BLUE}Latest STREAM results:${NC}"
        find outputs -name "stream_results_*.txt" -type f -exec ls -lt {} + | head -1 | awk '{print $9}' | xargs tail -20
    else
        echo -e "${YELLOW}No results found. Run benchmarks first.${NC}"
    fi
}

# Clean up
cleanup() {
    hr "CLEANING UP"
    
    cd "$PROJECT_ROOT"
    
    echo -e "${YELLOW}Stopping containers...${NC}"
    docker-compose --profile all down
    
    echo -e "${YELLOW}Removing containers...${NC}"
    docker-compose --profile all rm -f
    
    echo -e "${YELLOW}Removing images...${NC}"
    docker-compose --profile all down --rmi all
    
    echo -e "${GREEN}✓ Cleanup completed${NC}"
}

# Show help
show_help() {
    echo "Usage: $0 [COMMAND]"
    echo ""
    echo "Commands:"
    echo "  check      - Check prerequisites for ARM64"
    echo "  build      - Build ARM64 containers"
    echo "  hpl        - Run HPL benchmark on ARM64"
    echo "  stream     - Run STREAM benchmark on ARM64"
    echo "  all        - Run all benchmarks on ARM64"
    echo "  stop       - Stop all containers"
    echo "  results    - Show benchmark results"
    echo "  cleanup    - Clean up containers and images"
    echo "  help       - Show this help message"
    echo ""
    echo "ARM64 Specific Notes:"
    echo "  - Uses nvidia/cuda:12.4-devel-ubuntu22.04-arm64 base images"
    echo "  - Optimized for ARM64 architecture"
    echo "  - Compatible with NVIDIA GB200 on ARM nodes"
    echo ""
    echo "Examples:"
    echo "  $0 check && $0 build && $0 all"
    echo "  $0 hpl     # Run only HPL benchmark"
    echo "  $0 stream  # Run only STREAM benchmark"
}

# Main script logic
case "${1:-help}" in
    check)
        check_prerequisites
        ;;
    build)
        check_prerequisites
        build_containers
        ;;
    hpl)
        check_prerequisites
        build_containers
        run_hpl
        show_results
        ;;
    stream)
        check_prerequisites
        build_containers
        run_stream
        show_results
        ;;
    all)
        check_prerequisites
        build_containers
        run_all
        show_results
        ;;
    stop)
        stop_containers
        ;;
    results)
        show_results
        ;;
    cleanup)
        cleanup
        ;;
    help|*)
        show_help
        ;;
esac

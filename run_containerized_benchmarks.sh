#!/bin/bash
# Build and run containerized benchmarks for NVIDIA GB200

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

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

# Check prerequisites
check_prerequisites() {
    hr "CHECKING PREREQUISITES"
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        echo -e "${RED}ERROR: Docker is not installed${NC}"
        exit 1
    fi
    
    # Check Docker Compose
    if ! command -v docker-compose &> /dev/null; then
        echo -e "${RED}ERROR: Docker Compose is not installed${NC}"
        exit 1
    fi
    
    # Check NVIDIA Docker runtime
    if ! docker run --rm --gpus all nvidia/cuda:12.4-base-ubuntu22.04 nvidia-smi &> /dev/null; then
        echo -e "${RED}ERROR: NVIDIA Docker runtime is not available${NC}"
        echo "Please install nvidia-docker2 and restart Docker"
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

# Build containers
build_containers() {
    hr "BUILDING CONTAINERS"
    
    cd "$PROJECT_ROOT"
    
    echo -e "${YELLOW}Building HPL benchmark container...${NC}"
    docker-compose build hpl-benchmark
    
    echo -e "${YELLOW}Building STREAM benchmark container...${NC}"
    docker-compose build stream-benchmark
    
    echo -e "${GREEN}✓ All containers built successfully${NC}"
}

# Run HPL benchmark
run_hpl() {
    hr "RUNNING HPL BENCHMARK"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting HPL benchmark container...${NC}"
    docker-compose --profile hpl up -d
    
    echo -e "${YELLOW}Running HPL benchmark...${NC}"
    docker-compose exec hpl-benchmark /benchmark/hpl_benchmark_container.sh
    
    echo -e "${GREEN}✓ HPL benchmark completed${NC}"
}

# Run STREAM benchmark
run_stream() {
    hr "RUNNING STREAM BENCHMARK"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting STREAM benchmark container...${NC}"
    docker-compose --profile stream up -d
    
    echo -e "${YELLOW}Running STREAM benchmark...${NC}"
    docker-compose exec stream-benchmark /benchmark/stream_benchmark_container.sh
    
    echo -e "${GREEN}✓ STREAM benchmark completed${NC}"
}

# Run all benchmarks
run_all() {
    hr "RUNNING ALL BENCHMARKS"
    
    cd "$PROJECT_ROOT"
    
    # Create output directory
    mkdir -p outputs logs
    
    echo -e "${YELLOW}Starting all benchmark containers...${NC}"
    docker-compose --profile all up -d
    
    echo -e "${YELLOW}Running HPL benchmark...${NC}"
    docker-compose exec hpl-benchmark /benchmark/hpl_benchmark_container.sh
    
    echo -e "${YELLOW}Running STREAM benchmark...${NC}"
    docker-compose exec stream-benchmark /benchmark/stream_benchmark_container.sh
    
    echo -e "${GREEN}✓ All benchmarks completed${NC}"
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
    echo "  check      - Check prerequisites"
    echo "  build      - Build all containers"
    echo "  hpl        - Run HPL benchmark"
    echo "  stream     - Run STREAM benchmark"
    echo "  all        - Run all benchmarks"
    echo "  stop       - Stop all containers"
    echo "  results    - Show benchmark results"
    echo "  cleanup    - Clean up containers and images"
    echo "  help       - Show this help message"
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

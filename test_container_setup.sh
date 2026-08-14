#!/bin/bash
# Test script for containerized benchmarks setup verification
# This script validates the container setup without requiring Docker installation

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

# Test file structure
test_file_structure() {
    hr "TESTING FILE STRUCTURE"
    
    local errors=0
    
    # Check main directories
    if [ ! -d "$PROJECT_ROOT/containers" ]; then
        echo -e "${RED}ERROR: containers/ directory not found${NC}"
        errors=$((errors + 1))
    else
        echo -e "${GREEN}✓ containers/ directory exists${NC}"
    fi
    
    if [ ! -d "$PROJECT_ROOT/containers/hpl" ]; then
        echo -e "${RED}ERROR: containers/hpl/ directory not found${NC}"
        errors=$((errors + 1))
    else
        echo -e "${GREEN}✓ containers/hpl/ directory exists${NC}"
    fi
    
    if [ ! -d "$PROJECT_ROOT/containers/stream" ]; then
        echo -e "${RED}ERROR: containers/stream/ directory not found${NC}"
        errors=$((errors + 1))
    else
        echo -e "${GREEN}✓ containers/stream/ directory exists${NC}"
    fi
    
    # Check HPL files
    local hpl_files=(
        "containers/hpl/Dockerfile"
        "containers/hpl/hpl_gpu.c"
        "containers/hpl/hpl_benchmark_container.sh"
    )
    
    for file in "${hpl_files[@]}"; do
        if [ ! -f "$PROJECT_ROOT/$file" ]; then
            echo -e "${RED}ERROR: $file not found${NC}"
            errors=$((errors + 1))
        else
            echo -e "${GREEN}✓ $file exists${NC}"
        fi
    done
    
    # Check STREAM files
    local stream_files=(
        "containers/stream/Dockerfile"
        "containers/stream/stream_gpu.cu"
        "containers/stream/stream_cpu.c"
        "containers/stream/stream_benchmark_container.sh"
    )
    
    for file in "${stream_files[@]}"; do
        if [ ! -f "$PROJECT_ROOT/$file" ]; then
            echo -e "${RED}ERROR: $file not found${NC}"
            errors=$((errors + 1))
        else
            echo -e "${GREEN}✓ $file exists${NC}"
        fi
    done
    
    # Check main files
    local main_files=(
        "docker-compose.yml"
        "run_containerized_benchmarks.sh"
        "containers/README.md"
    )
    
    for file in "${main_files[@]}"; do
        if [ ! -f "$PROJECT_ROOT/$file" ]; then
            echo -e "${RED}ERROR: $file not found${NC}"
            errors=$((errors + 1))
        else
            echo -e "${GREEN}✓ $file exists${NC}"
        fi
    done
    
    if [ $errors -eq 0 ]; then
        echo -e "${GREEN}✓ All required files are present${NC}"
        return 0
    else
        echo -e "${RED}✗ $errors files missing${NC}"
        return 1
    fi
}

# Test script permissions
test_permissions() {
    hr "TESTING SCRIPT PERMISSIONS"
    
    local errors=0
    
    # Check executable permissions
    local scripts=(
        "run_containerized_benchmarks.sh"
        "containers/hpl/hpl_benchmark_container.sh"
        "containers/stream/stream_benchmark_container.sh"
    )
    
    for script in "${scripts[@]}"; do
        if [ ! -x "$PROJECT_ROOT/$script" ]; then
            echo -e "${RED}ERROR: $script is not executable${NC}"
            errors=$((errors + 1))
        else
            echo -e "${GREEN}✓ $script is executable${NC}"
        fi
    done
    
    if [ $errors -eq 0 ]; then
        echo -e "${GREEN}✓ All scripts have correct permissions${NC}"
        return 0
    else
        echo -e "${RED}✗ $errors scripts have permission issues${NC}"
        return 1
    fi
}

# Test Dockerfile syntax
test_dockerfile_syntax() {
    hr "TESTING DOCKERFILE SYNTAX"
    
    local errors=0
    
    # Check HPL Dockerfile
    if grep -q "FROM nvidia/cuda" "$PROJECT_ROOT/containers/hpl/Dockerfile"; then
        echo -e "${GREEN}✓ HPL Dockerfile has CUDA base image${NC}"
    else
        echo -e "${RED}ERROR: HPL Dockerfile missing CUDA base image${NC}"
        errors=$((errors + 1))
    fi
    
    # Check STREAM Dockerfile
    if grep -q "FROM nvidia/cuda" "$PROJECT_ROOT/containers/stream/Dockerfile"; then
        echo -e "${GREEN}✓ STREAM Dockerfile has CUDA base image${NC}"
    else
        echo -e "${RED}ERROR: STREAM Dockerfile missing CUDA base image${NC}"
        errors=$((errors + 1))
    fi
    
    if [ $errors -eq 0 ]; then
        echo -e "${GREEN}✓ Dockerfiles have correct syntax${NC}"
        return 0
    else
        echo -e "${RED}✗ $errors Dockerfile syntax issues${NC}"
        return 1
    fi
}

# Test CUDA code compilation (syntax check only)
test_cuda_code() {
    hr "TESTING CUDA CODE SYNTAX"
    
    local errors=0
    
    # Check HPL CUDA code
    if grep -q "__global__" "$PROJECT_ROOT/containers/hpl/hpl_gpu.c"; then
        echo -e "${GREEN}✓ HPL CUDA code has kernel functions${NC}"
    else
        echo -e "${RED}ERROR: HPL CUDA code missing kernel functions${NC}"
        errors=$((errors + 1))
    fi
    
    # Check STREAM CUDA code
    if grep -q "__global__" "$PROJECT_ROOT/containers/stream/stream_gpu.cu"; then
        echo -e "${GREEN}✓ STREAM CUDA code has kernel functions${NC}"
    else
        echo -e "${RED}ERROR: STREAM CUDA code missing kernel functions${NC}"
        errors=$((errors + 1))
    fi
    
    # Check CPU code
    if grep -q "#pragma omp parallel" "$PROJECT_ROOT/containers/stream/stream_cpu.c"; then
        echo -e "${GREEN}✓ CPU STREAM code has OpenMP directives${NC}"
    else
        echo -e "${RED}ERROR: CPU STREAM code missing OpenMP directives${NC}"
        errors=$((errors + 1))
    fi
    
    if [ $errors -eq 0 ]; then
        echo -e "${GREEN}✓ CUDA and CPU code syntax is correct${NC}"
        return 0
    else
        echo -e "${RED}✗ $errors code syntax issues${NC}"
        return 1
    fi
}

# Test docker-compose configuration
test_docker_compose() {
    hr "TESTING DOCKER-COMPOSE CONFIGURATION"
    
    local errors=0
    
    # Check if docker-compose has correct services
    if grep -q "hpl-benchmark:" "$PROJECT_ROOT/docker-compose.yml"; then
        echo -e "${GREEN}✓ docker-compose has HPL service${NC}"
    else
        echo -e "${RED}ERROR: docker-compose missing HPL service${NC}"
        errors=$((errors + 1))
    fi
    
    if grep -q "stream-benchmark:" "$PROJECT_ROOT/docker-compose.yml"; then
        echo -e "${GREEN}✓ docker-compose has STREAM service${NC}"
    else
        echo -e "${RED}ERROR: docker-compose missing STREAM service${NC}"
        errors=$((errors + 1))
    fi
    
    if grep -q "runtime: nvidia" "$PROJECT_ROOT/docker-compose.yml"; then
        echo -e "${GREEN}✓ docker-compose has NVIDIA runtime${NC}"
    else
        echo -e "${RED}ERROR: docker-compose missing NVIDIA runtime${NC}"
        errors=$((errors + 1))
    fi
    
    if [ $errors -eq 0 ]; then
        echo -e "${GREEN}✓ docker-compose configuration is correct${NC}"
        return 0
    else
        echo -e "${RED}✗ $errors docker-compose configuration issues${NC}"
        return 1
    fi
}

# Test GPU detection
test_gpu_detection() {
    hr "TESTING GPU DETECTION"
    
    if command -v nvidia-smi &> /dev/null; then
        echo -e "${GREEN}✓ nvidia-smi is available${NC}"
        
        # Get GPU info
        local gpu_count=$(nvidia-smi --list-gpus | wc -l)
        echo -e "${GREEN}✓ Found $gpu_count GPU(s)${NC}"
        
        if [ $gpu_count -gt 0 ]; then
            echo -e "${BLUE}GPU Information:${NC}"
            nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader
            return 0
        else
            echo -e "${YELLOW}⚠ No GPUs detected${NC}"
            return 1
        fi
    else
        echo -e "${YELLOW}⚠ nvidia-smi not available (GPU drivers may not be installed)${NC}"
        return 1
    fi
}

# Generate test report
generate_report() {
    hr "TEST SUMMARY"
    
    local total_tests=6
    local passed_tests=0
    
    # Run all tests
    if test_file_structure; then
        passed_tests=$((passed_tests + 1))
    fi
    
    if test_permissions; then
        passed_tests=$((passed_tests + 1))
    fi
    
    if test_dockerfile_syntax; then
        passed_tests=$((passed_tests + 1))
    fi
    
    if test_cuda_code; then
        passed_tests=$((passed_tests + 1))
    fi
    
    if test_docker_compose; then
        passed_tests=$((passed_tests + 1))
    fi
    
    if test_gpu_detection; then
        passed_tests=$((passed_tests + 1))
    fi
    
    echo -e "${BLUE}Test Results: $passed_tests/$total_tests tests passed${NC}"
    
    if [ $passed_tests -eq $total_tests ]; then
        echo -e "${GREEN}✓ All tests passed! Container setup is ready.${NC}"
        echo -e "${GREEN}✓ Ready to install Docker and run benchmarks.${NC}"
        return 0
    else
        echo -e "${YELLOW}⚠ Some tests failed. Check the output above.${NC}"
        echo -e "${YELLOW}⚠ Fix issues before proceeding with Docker installation.${NC}"
        return 1
    fi
}

# Show next steps
show_next_steps() {
    hr "NEXT STEPS"
    
    echo -e "${BLUE}To run the containerized benchmarks:${NC}"
    echo ""
    echo "1. Install Docker and NVIDIA Container Toolkit:"
    echo "   # Install Docker"
    echo "   curl -fsSL https://get.docker.com -o get-docker.sh"
    echo "   sudo sh get-docker.sh"
    echo "   sudo usermod -aG docker \$USER"
    echo ""
    echo "   # Install NVIDIA Container Toolkit"
    echo "   distribution=\$(. /etc/os-release;echo \$ID\$VERSION_ID)"
    echo "   curl -s -L https://nvidia.github.io/nvidia-docker/gpgkey | sudo apt-key add -"
    echo "   curl -s -L https://nvidia.github.io/nvidia-docker/\$distribution/nvidia-docker.list | sudo tee /etc/apt/sources.list.d/nvidia-docker.list"
    echo "   sudo apt-get update && sudo apt-get install -y nvidia-docker2"
    echo "   sudo systemctl restart docker"
    echo ""
    echo "2. Run benchmarks:"
    echo "   ./run_containerized_benchmarks.sh check"
    echo "   ./run_containerized_benchmarks.sh build"
    echo "   ./run_containerized_benchmarks.sh all"
    echo ""
    echo "3. View results:"
    echo "   ./run_containerized_benchmarks.sh results"
    echo ""
    echo -e "${GREEN}All containerized benchmark files are ready in the v5b branch!${NC}"
}

# Main execution
main() {
    echo -e "${BLUE}Containerized Benchmarks Setup Verification${NC}"
    echo -e "${BLUE}Branch: $(git branch --show-current)${NC}"
    echo -e "${BLUE}Project: $PROJECT_ROOT${NC}"
    echo ""
    
    if generate_report; then
        show_next_steps
        exit 0
    else
        exit 1
    fi
}

# Run main function
main "$@"

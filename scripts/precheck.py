#!/usr/bin/env python3
"""
Dependency pre-check and installer for HPC Health Dashboard.

Verifies all required Python packages are installed and offers to
install any that are missing via pip.

Usage:
    python precheck.py            # check and prompt to install
    python precheck.py --install  # auto-install missing packages
"""
from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
from pathlib import Path

# (import_name, pip_package_name, required_by, required)
# required=True  → dashboard won't start without it
# required=False → feature-specific, dashboard still works without it
DEPENDENCIES = [
    ("dash",                       "dash>=2.11.0",                    "dashboard.py",         True),
    ("dash_bootstrap_components",  "dash-bootstrap-components>=1.4.0","dashboard.py",         True),
    ("plotly",                     "plotly>=5.15.0",                  "dashboard.py",         True),
    ("pandas",                     "pandas>=2.0.0",                   "dashboard.py",         True),
    ("yaml",                       "PyYAML",                          "ClusterShell dep",     True),
    ("ClusterShell",               "ClusterShell",                    "submit_perftest.py",   True),
    ("huggingface_hub",            "huggingface-hub>=0.20.0",         "predictor.py",         False),
    ("llama_cpp",                  "llama-cpp-python>=0.3.0",         "predictor.py",         False),
]

# System tools needed for building native packages (e.g. llama-cpp-python)
SYSTEM_TOOLS = [
    ("gcc",   "C compiler — needed to build llama-cpp-python"),
    ("g++",   "C++ compiler — needed to build llama-cpp-python"),
    ("cmake", "CMake — needed to build llama-cpp-python"),
]

# AI model config
MODEL_REPO = "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF"
MODEL_FILE = "tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf"
MODEL_DIR  = Path(__file__).parent / "models"

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"


def check_package(import_name: str) -> bool:
    """Return True if the package can be imported."""
    try:
        importlib.import_module(import_name)
        return True
    except ImportError:
        return False


def check_system_tools() -> list[str]:
    """Check for system-level build tools; return list of missing tool names."""
    missing = []
    for tool, desc in SYSTEM_TOOLS:
        found = shutil.which(tool) is not None
        status = f"{GREEN}✓ found{RESET}" if found else f"{YELLOW}✗ not found{RESET}"
        print(f"  {tool:<12s} {status}   ({desc})")
        if not found:
            missing.append(tool)
    return missing


def install_packages(packages: list[str]) -> tuple[list[str], list[str]]:
    """pip-install a list of packages. Returns (success_list, fail_list)."""
    success, failed = [], []
    for pkg in packages:
        print(f"  Installing {pkg} ...")
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", pkg],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        if result.returncode == 0:
            success.append(pkg)
        else:
            failed.append(pkg)
            # Show last few lines of error
            err_lines = result.stdout.strip().splitlines()[-5:]
            for line in err_lines:
                print(f"    {RED}{line}{RESET}")
    return success, failed


def check_model() -> bool:
    """Check if the TinyLlama GGUF model file exists."""
    # Search for the model file under MODEL_DIR
    if MODEL_DIR.exists():
        matches = list(MODEL_DIR.rglob(MODEL_FILE))
        if matches:
            size_mb = matches[0].stat().st_size / (1024 * 1024)
            print(f"  {MODEL_FILE:<40s} {GREEN}✓ found ({size_mb:.0f} MB){RESET}")
            return True
    print(f"  {MODEL_FILE:<40s} {YELLOW}✗ NOT FOUND (optional){RESET}")
    print(f"  {YELLOW}  Needed for AI Health/Stress Insights in the dashboard{RESET}")
    return False


def download_model() -> bool:
    """Download the TinyLlama GGUF model via huggingface_hub."""
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        print(f"  {RED}Cannot download: huggingface-hub is not installed.{RESET}")
        print(f"  {RED}Install it first: pip install huggingface-hub{RESET}")
        return False

    print(f"  Downloading {MODEL_FILE} from {MODEL_REPO}...")
    print("  (This is ~670 MB, may take a few minutes)")
    try:
        path = hf_hub_download(
            repo_id=MODEL_REPO,
            filename=MODEL_FILE,
            local_dir=MODEL_DIR / f"models--{MODEL_REPO.replace('/', '--')}",
            local_dir_use_symlinks=False,
        )
        print(f"  {GREEN}✓ Model downloaded to {path}{RESET}")

        # Verify the expected path that predictor.py uses
        expected = MODEL_DIR / f"models--{MODEL_REPO.replace('/', '--')}"
        matches = list(expected.rglob(MODEL_FILE))
        if not matches:
            # Also try the hf_hub default cache structure
            matches = list(MODEL_DIR.rglob(MODEL_FILE))
        if matches:
            print(f"  {GREEN}✓ Model ready at: {matches[0]}{RESET}")
        return True
    except Exception as e:
        print(f"  {RED}Download failed: {e}{RESET}")
        return False


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="HPC Dashboard dependency pre-check")
    parser.add_argument("--install", action="store_true",
                        help="Automatically install missing packages")
    args = parser.parse_args()

    print("=" * 60)
    print("  HPC Dashboard — Dependency Pre-Check")
    print("=" * 60)

    # ── Python packages ──
    print("\n[Python Packages]")
    missing_required = []
    missing_optional = []
    for import_name, pip_name, used_by, required in DEPENDENCIES:
        ok = check_package(import_name)
        tag = "required" if required else "optional"
        if ok:
            status = f"{GREEN}✓ installed{RESET}"
        else:
            status = f"{RED}✗ MISSING{RESET}" if required else f"{YELLOW}✗ MISSING (optional){RESET}"
        print(f"  {pip_name:<40s} {status}   ({used_by})")
        if not ok:
            if required:
                missing_required.append(pip_name)
            else:
                missing_optional.append(pip_name)

    # ── System build tools ──
    print("\n[System Build Tools]")
    missing_tools = check_system_tools()

    # ── Summary ──
    print()
    all_missing = missing_required + missing_optional
    if not all_missing:
        print(f"{GREEN}All dependencies are satisfied. Ready to run.{RESET}")
        return 0

    if missing_required:
        print(f"{RED}{len(missing_required)} required package(s) missing: {', '.join(missing_required)}{RESET}")
    if missing_optional:
        print(f"{YELLOW}{len(missing_optional)} optional package(s) missing: {', '.join(missing_optional)}{RESET}")
        if missing_tools:
            print(f"{YELLOW}  Note: Building optional native packages requires: {', '.join(missing_tools)}{RESET}")
            print(f"{YELLOW}  Install them with your system package manager first (e.g. dnf/apt).{RESET}")

    # ── Install ──
    if not args.install:
        answer = input("\nInstall missing packages now? [Y/n] ").strip().lower()
        if answer not in ("", "y", "yes"):
            print("Skipped. Install manually with:")
            print(f"  pip install {' '.join(all_missing)}")
            return 1

    # Install required first, then optional
    exit_code = 0
    if missing_required:
        print(f"\nInstalling {len(missing_required)} required package(s)...")
        ok, fail = install_packages(missing_required)
        if fail:
            print(f"\n{RED}Failed to install required packages: {', '.join(fail)}{RESET}")
            exit_code = 1

    if missing_optional:
        print(f"\nInstalling {len(missing_optional)} optional package(s)...")
        ok, fail = install_packages(missing_optional)
        if fail:
            print(f"\n{YELLOW}Could not install optional packages: {', '.join(fail)}{RESET}")
            print(f"{YELLOW}The dashboard will still work, but AI predictions may be unavailable.{RESET}")

    # ── AI Model ──
    print("\n[AI Model]")
    model_ok = check_model()
    if not model_ok:
        if args.install or input("\nDownload AI model now? [Y/n] ").strip().lower() in ("", "y", "yes"):
            download_model()
        else:
            print(f"{YELLOW}Skipped. AI predictions will be unavailable.{RESET}")

    # ── Final verification ──
    print("\n[Verification]")
    still_missing_req = []
    for import_name, pip_name, _, required in DEPENDENCIES:
        if not check_package(import_name):
            tag = "required" if required else "optional"
            print(f"  {RED}✗ {pip_name} ({tag}){RESET}")
            if required:
                still_missing_req.append(pip_name)

    if still_missing_req:
        print(f"\n{RED}Required packages still missing: {', '.join(still_missing_req)}{RESET}")
        return 1

    print(f"\n{GREEN}All required dependencies installed. Ready to run.{RESET}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

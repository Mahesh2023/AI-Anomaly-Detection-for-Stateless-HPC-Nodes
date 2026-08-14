"""Cluster provider abstraction layer.

Supports multiple HPC schedulers (SLURM, Kubernetes) through a
pluggable provider pattern inspired by cloud SDK architectures.
"""
from __future__ import annotations

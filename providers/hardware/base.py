"""Abstract hardware management interface.

Supports different BMC/IPMI implementations.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HardwareInfo:
    """Hardware information for a node."""

    hostname: str
    bmc_ip: str = ""
    manufacturer: str = ""
    model: str = ""
    serial: str = ""
    bios_version: str = ""
    bmc_version: str = ""
    cpu_model: str = ""
    cpu_count: int = 0
    memory_gb: int = 0
    gpu_model: str = ""
    gpu_count: int = 0
    power_state: str = ""
    health: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hostname": self.hostname,
            "bmc_ip": self.bmc_ip,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "serial": self.serial,
            "bios_version": self.bios_version,
            "bmc_version": self.bmc_version,
            "cpu_model": self.cpu_model,
            "cpu_count": self.cpu_count,
            "memory_gb": self.memory_gb,
            "gpu_model": self.gpu_model,
            "gpu_count": self.gpu_count,
            "power_state": self.power_state,
            "health": self.health,
            "extra": self.extra,
        }


class HardwareProvider(abc.ABC):
    """Abstract interface for hardware management (BMC/IPMI)."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Provider name (e.g., 'Dell iDRAC', 'Generic IPMI')."""

    @abc.abstractmethod
    def get_hardware_info(self, bmc_ip: str) -> HardwareInfo | None:
        """Get hardware info from BMC."""

    @abc.abstractmethod
    def get_firmware_inventory(self, bmc_ip: str) -> list[dict[str, str]]:
        """Get firmware versions."""

    @abc.abstractmethod
    def get_power_state(self, bmc_ip: str) -> str:
        """Get power state (On, Off, etc.)."""

    @abc.abstractmethod
    def get_thermal_info(self, bmc_ip: str) -> dict[str, Any]:
        """Get temperature/fan data."""

    @abc.abstractmethod
    def get_health_summary(self, bmc_ip: str) -> str:
        """Get overall health (OK, Warning, Critical)."""

    @abc.abstractmethod
    def is_reachable(self, bmc_ip: str) -> bool:
        """Check if BMC is reachable."""

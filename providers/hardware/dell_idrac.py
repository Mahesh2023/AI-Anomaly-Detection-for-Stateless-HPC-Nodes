"""Dell iDRAC hardware provider.

Wraps Redfish API calls through the existing ssh_utils infrastructure
(queries go via omnia_core which can reach BMC IPs).
"""
from __future__ import annotations

import logging
from typing import Any

from providers.hardware.base import HardwareInfo, HardwareProvider

logger = logging.getLogger(__name__)

# Redfish endpoint paths for Dell iDRAC
_SYSTEM_PATH = "/redfish/v1/Systems/System.Embedded.1"
_MANAGER_PATH = "/redfish/v1/Managers/iDRAC.Embedded.1"
_THERMAL_PATH = "/redfish/v1/Chassis/System.Embedded.1/Thermal"
_FIRMWARE_PATH = "/redfish/v1/UpdateService/FirmwareInventory"


class DellIDRACProvider(HardwareProvider):
    """Dell iDRAC implementation of HardwareProvider.

    Uses Redfish API via ssh_utils.redfish_get (SSH tunnel through
    omnia_core to reach BMC IPs on the management network).
    """

    def __init__(
        self,
        user: str = "root",
        password: str = "",
        redfish_get_fn: Any | None = None,
    ) -> None:
        """Initialize the Dell iDRAC provider.

        Args:
            user: BMC username (default: root).
            password: BMC password.
            redfish_get_fn: Optional callable for Redfish GET requests.
                Signature: (bmc_ip, path, user, passwd) -> dict | None.
                If not provided, uses ssh_utils.redfish_get.
        """
        self._user = user
        self._password = password
        self._redfish_get_fn = redfish_get_fn

    def _redfish_get(self, bmc_ip: str, path: str) -> dict[str, Any] | None:
        """Perform a Redfish GET request."""
        if self._redfish_get_fn is not None:
            return self._redfish_get_fn(bmc_ip, path, self._user, self._password)
        # Late import to avoid circular dependencies and allow testing
        from ssh_utils import redfish_get

        return redfish_get(bmc_ip, path, user=self._user, passwd=self._password)

    @property
    def name(self) -> str:
        return "Dell iDRAC"

    def get_hardware_info(self, bmc_ip: str) -> HardwareInfo | None:
        system = self._redfish_get(bmc_ip, _SYSTEM_PATH)
        if not system:
            return None

        idrac = self._redfish_get(bmc_ip, _MANAGER_PATH) or {}

        cpu = system.get("ProcessorSummary", {})
        mem = system.get("MemorySummary", {})

        return HardwareInfo(
            hostname=system.get("HostName", ""),
            bmc_ip=bmc_ip,
            manufacturer=system.get("Manufacturer", ""),
            model=system.get("Model", ""),
            serial=system.get("SerialNumber", ""),
            bios_version=system.get("BiosVersion", ""),
            bmc_version=idrac.get("FirmwareVersion", ""),
            cpu_model=cpu.get("Model", ""),
            cpu_count=cpu.get("Count", 0),
            memory_gb=mem.get("TotalSystemMemoryGiB", 0),
            power_state=system.get("PowerState", ""),
            health=system.get("Status", {}).get("HealthRollup", ""),
            extra={
                "idrac_model": idrac.get("Model", ""),
                "idrac_health": idrac.get("Status", {}).get("Health", ""),
                "cpu_health": cpu.get("Status", {}).get("Health", ""),
                "memory_health": mem.get("Status", {}).get("Health", ""),
            },
        )

    def get_firmware_inventory(self, bmc_ip: str) -> list[dict[str, str]]:
        data = self._redfish_get(bmc_ip, _FIRMWARE_PATH)
        if not data:
            return []

        members = data.get("Members", [])
        firmware_list: list[dict[str, str]] = []

        # Filter for Installed entries
        for member in members:
            oid = member.get("@odata.id", "")
            fw_id = oid.split("/")[-1]
            if not (fw_id.startswith("Installed-") or fw_id.startswith("Current-")):
                continue

            fw_data = self._redfish_get(bmc_ip, oid)
            if not fw_data:
                continue

            firmware_list.append({
                "id": fw_data.get("Id", ""),
                "name": fw_data.get("Name", ""),
                "version": fw_data.get("Version", ""),
                "updateable": str(fw_data.get("Updateable", False)),
                "health": fw_data.get("Status", {}).get("Health", ""),
                "release_date": fw_data.get("ReleaseDate", ""),
            })

        return firmware_list

    def get_power_state(self, bmc_ip: str) -> str:
        data = self._redfish_get(bmc_ip, _SYSTEM_PATH)
        if not data:
            return "Unknown"
        return data.get("PowerState", "Unknown")

    def get_thermal_info(self, bmc_ip: str) -> dict[str, Any]:
        data = self._redfish_get(bmc_ip, _THERMAL_PATH)
        if not data:
            return {"temperatures": [], "fans": []}

        temperatures: list[dict[str, Any]] = []
        for temp in data.get("Temperatures", []):
            temperatures.append({
                "name": temp.get("Name", ""),
                "reading_celsius": temp.get("ReadingCelsius", 0),
                "upper_threshold_critical": temp.get(
                    "UpperThresholdCritical", 0
                ),
                "upper_threshold_fatal": temp.get("UpperThresholdFatal", 0),
                "health": temp.get("Status", {}).get("Health", ""),
            })

        fans: list[dict[str, Any]] = []
        for fan in data.get("Fans", []):
            fans.append({
                "name": fan.get("Name", ""),
                "reading_rpm": fan.get("Reading", 0),
                "health": fan.get("Status", {}).get("Health", ""),
            })

        return {"temperatures": temperatures, "fans": fans}

    def get_health_summary(self, bmc_ip: str) -> str:
        data = self._redfish_get(bmc_ip, _SYSTEM_PATH)
        if not data:
            return "Unknown"
        return data.get("Status", {}).get("HealthRollup", "Unknown")

    def is_reachable(self, bmc_ip: str) -> bool:
        data = self._redfish_get(bmc_ip, _SYSTEM_PATH)
        return data is not None

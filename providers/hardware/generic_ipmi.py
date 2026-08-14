"""Generic IPMI hardware provider.

Uses standard ``ipmitool`` commands for hardware management.
Works with any IPMI-compatible server (SuperMicro, HPE, Lenovo, etc.).
"""
from __future__ import annotations

import logging
import subprocess
from typing import Any

from providers.hardware.base import HardwareInfo, HardwareProvider

logger = logging.getLogger(__name__)


class GenericIPMIProvider(HardwareProvider):
    """Generic IPMI implementation of HardwareProvider.

    Wraps ``ipmitool`` CLI commands for hardware management operations
    compatible with any IPMI 2.0 compliant BMC.
    """

    def __init__(
        self,
        user: str = "admin",
        password: str = "",
        interface: str = "lanplus",
        run_command_fn: Any | None = None,
    ) -> None:
        """Initialize the Generic IPMI provider.

        Args:
            user: IPMI username.
            password: IPMI password.
            interface: IPMI interface type (default: lanplus).
            run_command_fn: Optional callable for running shell commands.
                Signature: (cmd_list) -> (returncode, stdout, stderr).
                If not provided, uses subprocess.run.
        """
        self._user = user
        self._password = password
        self._interface = interface
        self._run_command_fn = run_command_fn

    def _ipmitool(
        self, bmc_ip: str, args: list[str], timeout: float = 15.0
    ) -> tuple[int, str, str]:
        """Run an ipmitool command. Returns (exit_code, stdout, stderr)."""
        cmd = [
            "ipmitool",
            "-I",
            self._interface,
            "-H",
            bmc_ip,
            "-U",
            self._user,
            "-P",
            self._password,
        ] + args

        if self._run_command_fn is not None:
            return self._run_command_fn(cmd)

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            return 1, "", f"ipmitool timed out after {timeout}s"
        except FileNotFoundError:
            return 1, "", "ipmitool not found in PATH"

    @property
    def name(self) -> str:
        return "Generic IPMI"

    def get_hardware_info(self, bmc_ip: str) -> HardwareInfo | None:
        # Get FRU info (contains manufacturer, model, serial, etc.)
        rc, out, err = self._ipmitool(bmc_ip, ["fru", "print", "0"])
        if rc != 0:
            logger.error("Failed to get FRU info from %s: %s", bmc_ip, err)
            return None

        fru = _parse_fru_output(out)

        # Get power state
        power_state = self.get_power_state(bmc_ip)

        # Get BMC firmware version
        rc_mc, out_mc, _ = self._ipmitool(bmc_ip, ["mc", "info"])
        bmc_version = ""
        if rc_mc == 0:
            for line in out_mc.splitlines():
                if "Firmware Revision" in line:
                    bmc_version = line.split(":")[-1].strip()
                    break

        return HardwareInfo(
            hostname="",
            bmc_ip=bmc_ip,
            manufacturer=fru.get("Product Manufacturer", ""),
            model=fru.get("Product Name", ""),
            serial=fru.get("Product Serial", fru.get("Board Serial", "")),
            bios_version="",  # Not available via standard IPMI
            bmc_version=bmc_version,
            power_state=power_state,
            health=self.get_health_summary(bmc_ip),
            extra={
                "board_manufacturer": fru.get("Board Mfg", ""),
                "board_product": fru.get("Board Product", ""),
                "chassis_type": fru.get("Chassis Type", ""),
            },
        )

    def get_firmware_inventory(self, bmc_ip: str) -> list[dict[str, str]]:
        """Get firmware info — limited via standard IPMI."""
        rc, out, err = self._ipmitool(bmc_ip, ["mc", "info"])
        if rc != 0:
            return []

        firmware: list[dict[str, str]] = []
        fw_version = ""
        manufacturer_id = ""

        for line in out.splitlines():
            if "Firmware Revision" in line:
                fw_version = line.split(":")[-1].strip()
            elif "Manufacturer ID" in line:
                manufacturer_id = line.split(":")[-1].strip()

        if fw_version:
            firmware.append({
                "name": "BMC Firmware",
                "version": fw_version,
                "component": "BMC",
                "manufacturer_id": manufacturer_id,
            })

        return firmware

    def get_power_state(self, bmc_ip: str) -> str:
        rc, out, err = self._ipmitool(bmc_ip, ["power", "status"])
        if rc != 0:
            return "Unknown"
        # Output: "Chassis Power is on" or "Chassis Power is off"
        out_lower = out.strip().lower()
        if "on" in out_lower:
            return "On"
        elif "off" in out_lower:
            return "Off"
        return "Unknown"

    def get_thermal_info(self, bmc_ip: str) -> dict[str, Any]:
        rc, out, err = self._ipmitool(bmc_ip, ["sdr", "type", "Temperature"])
        if rc != 0:
            return {"temperatures": [], "fans": []}

        temperatures: list[dict[str, Any]] = []
        for line in out.strip().splitlines():
            parsed = _parse_sdr_line(line)
            if parsed:
                temperatures.append(parsed)

        # Get fan info
        rc_fan, out_fan, _ = self._ipmitool(bmc_ip, ["sdr", "type", "Fan"])
        fans: list[dict[str, Any]] = []
        if rc_fan == 0:
            for line in out_fan.strip().splitlines():
                parsed = _parse_sdr_line(line)
                if parsed:
                    fans.append(parsed)

        return {"temperatures": temperatures, "fans": fans}

    def get_health_summary(self, bmc_ip: str) -> str:
        rc, out, err = self._ipmitool(bmc_ip, ["chassis", "status"])
        if rc != 0:
            return "Unknown"

        # Parse chassis status for health indicators
        issues: list[str] = []
        for line in out.splitlines():
            line = line.strip()
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip().lower()
            val = val.strip().lower()

            # Check for fault conditions
            if "fault" in key and val not in ("false", "0", ""):
                issues.append(key)
            if key == "system power" and val == "off":
                issues.append("power_off")

        if not issues:
            return "OK"
        elif len(issues) >= 3:
            return "Critical"
        else:
            return "Warning"

    def is_reachable(self, bmc_ip: str) -> bool:
        rc, _, _ = self._ipmitool(bmc_ip, ["mc", "info"], timeout=5.0)
        return rc == 0


# ── Module-level helpers ──────────────────────────────────────────────────


def _parse_fru_output(output: str) -> dict[str, str]:
    """Parse ipmitool fru print output into a dict."""
    result: dict[str, str] = {}
    for line in output.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if key and val:
            result[key] = val
    return result


def _parse_sdr_line(line: str) -> dict[str, Any] | None:
    """Parse a single SDR sensor line.

    Example line:
      "Inlet Temp       | 22 degrees C      | ok"
    """
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 3:
        return None

    name = parts[0]
    reading = parts[1]
    status = parts[2]

    # Extract numeric value from reading
    value: float | None = None
    unit = ""
    for word in reading.split():
        try:
            value = float(word)
        except ValueError:
            if value is not None:
                unit = word
                break

    return {
        "name": name,
        "reading": reading,
        "value": value,
        "unit": unit,
        "status": status,
    }

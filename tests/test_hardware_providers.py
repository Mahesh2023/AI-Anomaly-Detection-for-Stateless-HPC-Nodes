"""Tests for hardware providers (Dell iDRAC and Generic IPMI).

All external calls (Redfish, ipmitool) are mocked.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from providers.hardware.base import HardwareInfo, HardwareProvider
from providers.hardware.dell_idrac import DellIDRACProvider
from providers.hardware.generic_ipmi import GenericIPMIProvider, _parse_fru_output, _parse_sdr_line

# ─── HardwareInfo Dataclass ───────────────────────────────────────────────


class TestHardwareInfo:
    def test_create(self):
        info = HardwareInfo(hostname="node01", bmc_ip="10.0.0.1")
        assert info.hostname == "node01"
        assert info.bmc_ip == "10.0.0.1"
        assert info.cpu_count == 0

    def test_to_dict(self):
        info = HardwareInfo(
            hostname="node01",
            bmc_ip="10.0.0.1",
            manufacturer="Dell",
            model="PowerEdge R750",
            serial="SN123",
            bios_version="2.8.2",
            bmc_version="6.10.80",
            cpu_model="Xeon 8480+",
            cpu_count=2,
            memory_gb=512,
            gpu_model="A100",
            gpu_count=4,
            power_state="On",
            health="OK",
        )
        d = info.to_dict()
        assert d["hostname"] == "node01"
        assert d["manufacturer"] == "Dell"
        assert d["cpu_count"] == 2
        assert d["memory_gb"] == 512
        assert d["gpu_count"] == 4
        assert d["health"] == "OK"

    def test_defaults(self):
        info = HardwareInfo(hostname="x")
        assert info.extra == {}
        assert info.gpu_count == 0

    def test_extra_dict(self):
        info = HardwareInfo(hostname="x", extra={"rack": "A1"})
        assert info.extra["rack"] == "A1"
        d = info.to_dict()
        assert d["extra"]["rack"] == "A1"


# ─── HardwareProvider ABC ────────────────────────────────────────────────


class TestHardwareProviderABC:
    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            HardwareProvider()

    def test_subclass_must_implement(self):
        class Incomplete(HardwareProvider):
            pass

        with pytest.raises(TypeError):
            Incomplete()


# ─── Dell iDRAC Provider ─────────────────────────────────────────────────


class TestDellIDRACProvider:
    @pytest.fixture
    def mock_redfish(self):
        """A mock redfish_get function."""
        return MagicMock()

    @pytest.fixture
    def provider(self, mock_redfish):
        return DellIDRACProvider(
            user="root",
            password="testpass",
            redfish_get_fn=mock_redfish,
        )

    def test_name(self, provider):
        assert provider.name == "Dell iDRAC"

    def test_implements_interface(self, provider):
        assert isinstance(provider, HardwareProvider)

    def test_get_hardware_info_success(self, provider, mock_redfish):
        mock_redfish.side_effect = [
            # System endpoint
            {
                "HostName": "node01",
                "Manufacturer": "Dell Inc.",
                "Model": "PowerEdge R750",
                "SerialNumber": "SN123",
                "BiosVersion": "2.8.2",
                "PowerState": "On",
                "Status": {"HealthRollup": "OK"},
                "ProcessorSummary": {
                    "Model": "Xeon 8480+",
                    "Count": 2,
                    "Status": {"Health": "OK"},
                },
                "MemorySummary": {
                    "TotalSystemMemoryGiB": 512,
                    "Status": {"Health": "OK"},
                },
            },
            # Manager endpoint
            {
                "FirmwareVersion": "6.10.80",
                "Model": "iDRAC9",
                "Status": {"Health": "OK"},
            },
        ]
        info = provider.get_hardware_info("10.0.0.1")
        assert info is not None
        assert info.hostname == "node01"
        assert info.manufacturer == "Dell Inc."
        assert info.model == "PowerEdge R750"
        assert info.cpu_count == 2
        assert info.memory_gb == 512
        assert info.bmc_version == "6.10.80"

    def test_get_hardware_info_unreachable(self, provider, mock_redfish):
        mock_redfish.return_value = None
        info = provider.get_hardware_info("10.0.0.1")
        assert info is None

    def test_get_power_state(self, provider, mock_redfish):
        mock_redfish.return_value = {"PowerState": "On"}
        assert provider.get_power_state("10.0.0.1") == "On"

    def test_get_power_state_unreachable(self, provider, mock_redfish):
        mock_redfish.return_value = None
        assert provider.get_power_state("10.0.0.1") == "Unknown"

    def test_get_thermal_info(self, provider, mock_redfish):
        mock_redfish.return_value = {
            "Temperatures": [
                {
                    "Name": "Inlet Temp",
                    "ReadingCelsius": 22,
                    "UpperThresholdCritical": 42,
                    "UpperThresholdFatal": 47,
                    "Status": {"Health": "OK"},
                }
            ],
            "Fans": [
                {
                    "Name": "Fan.Embedded.1",
                    "Reading": 7200,
                    "Status": {"Health": "OK"},
                }
            ],
        }
        thermal = provider.get_thermal_info("10.0.0.1")
        assert len(thermal["temperatures"]) == 1
        assert thermal["temperatures"][0]["reading_celsius"] == 22
        assert len(thermal["fans"]) == 1
        assert thermal["fans"][0]["reading_rpm"] == 7200

    def test_get_thermal_info_unreachable(self, provider, mock_redfish):
        mock_redfish.return_value = None
        thermal = provider.get_thermal_info("10.0.0.1")
        assert thermal == {"temperatures": [], "fans": []}

    def test_get_health_summary(self, provider, mock_redfish):
        mock_redfish.return_value = {"Status": {"HealthRollup": "OK"}}
        assert provider.get_health_summary("10.0.0.1") == "OK"

    def test_get_health_summary_unreachable(self, provider, mock_redfish):
        mock_redfish.return_value = None
        assert provider.get_health_summary("10.0.0.1") == "Unknown"

    def test_is_reachable_true(self, provider, mock_redfish):
        mock_redfish.return_value = {"some": "data"}
        assert provider.is_reachable("10.0.0.1") is True

    def test_is_reachable_false(self, provider, mock_redfish):
        mock_redfish.return_value = None
        assert provider.is_reachable("10.0.0.1") is False

    def test_get_firmware_inventory_success(self, provider, mock_redfish):
        mock_redfish.side_effect = [
            # Firmware list
            {
                "Members": [
                    {"@odata.id": "/redfish/v1/UpdateService/FirmwareInventory/Installed-1__BIOS"},
                    {"@odata.id": "/redfish/v1/UpdateService/FirmwareInventory/Previous-1__BIOS"},
                ]
            },
            # Individual firmware entry
            {
                "Id": "Installed-1__BIOS",
                "Name": "BIOS",
                "Version": "2.8.2",
                "Updateable": True,
                "Status": {"Health": "OK"},
                "ReleaseDate": "2024-01-15",
            },
        ]
        fw = provider.get_firmware_inventory("10.0.0.1")
        assert len(fw) == 1
        assert fw[0]["name"] == "BIOS"
        assert fw[0]["version"] == "2.8.2"

    def test_get_firmware_inventory_empty(self, provider, mock_redfish):
        mock_redfish.return_value = None
        fw = provider.get_firmware_inventory("10.0.0.1")
        assert fw == []


# ─── Generic IPMI Provider ───────────────────────────────────────────────


class TestGenericIPMIProvider:
    @pytest.fixture
    def mock_run(self):
        return MagicMock()

    @pytest.fixture
    def provider(self, mock_run):
        return GenericIPMIProvider(
            user="admin",
            password="testpass",
            run_command_fn=mock_run,
        )

    def test_name(self, provider):
        assert provider.name == "Generic IPMI"

    def test_implements_interface(self, provider):
        assert isinstance(provider, HardwareProvider)

    def test_get_hardware_info_success(self, provider, mock_run):
        fru_output = (
            "Product Manufacturer  : SuperMicro\n"
            "Product Name          : SYS-123\n"
            "Product Serial        : SN456\n"
            "Board Mfg             : SuperMicro\n"
            "Board Product         : X12ABC\n"
            "Chassis Type          : Rack Mount\n"
        )
        mc_output = (
            "Device ID             : 32\n"
            "Firmware Revision     : 1.2.3\n"
            "Manufacturer ID       : 12345\n"
        )
        # Call order: fru print, power status, mc info, chassis status (health)
        mock_run.side_effect = [
            (0, fru_output, ""),                        # fru print
            (0, "Chassis Power is on", ""),              # power status
            (0, mc_output, ""),                          # mc info
            (0, "System Power Fault  : false\n", ""),    # chassis status (health)
        ]
        info = provider.get_hardware_info("10.0.0.2")
        assert info is not None
        assert info.manufacturer == "SuperMicro"
        assert info.model == "SYS-123"
        assert info.serial == "SN456"
        assert info.bmc_version == "1.2.3"

    def test_get_hardware_info_unreachable(self, provider, mock_run):
        mock_run.return_value = (1, "", "connection refused")
        info = provider.get_hardware_info("10.0.0.2")
        assert info is None

    def test_get_power_state_on(self, provider, mock_run):
        mock_run.return_value = (0, "Chassis Power is on", "")
        assert provider.get_power_state("10.0.0.2") == "On"

    def test_get_power_state_off(self, provider, mock_run):
        mock_run.return_value = (0, "Chassis Power is off", "")
        assert provider.get_power_state("10.0.0.2") == "Off"

    def test_get_power_state_unknown(self, provider, mock_run):
        mock_run.return_value = (1, "", "error")
        assert provider.get_power_state("10.0.0.2") == "Unknown"

    def test_get_thermal_info(self, provider, mock_run):
        temp_output = (
            "Inlet Temp       | 22 degrees C      | ok\n"
            "CPU Temp         | 45 degrees C      | ok\n"
        )
        fan_output = "Fan 1            | 7200 RPM          | ok\n"
        mock_run.side_effect = [
            (0, temp_output, ""),  # sdr type Temperature
            (0, fan_output, ""),   # sdr type Fan
        ]
        thermal = provider.get_thermal_info("10.0.0.2")
        assert len(thermal["temperatures"]) == 2
        assert thermal["temperatures"][0]["name"] == "Inlet Temp"
        assert thermal["temperatures"][0]["value"] == 22.0
        assert len(thermal["fans"]) == 1

    def test_get_thermal_info_failure(self, provider, mock_run):
        mock_run.return_value = (1, "", "error")
        thermal = provider.get_thermal_info("10.0.0.2")
        assert thermal == {"temperatures": [], "fans": []}

    def test_get_health_summary_ok(self, provider, mock_run):
        mock_run.return_value = (
            0,
            "System Power         : on\n"
            "Power Overload       : false\n"
            "Power Interlock      : inactive\n",
            "",
        )
        assert provider.get_health_summary("10.0.0.2") == "OK"

    def test_get_health_summary_warning(self, provider, mock_run):
        mock_run.return_value = (
            0,
            "System Power         : on\n"
            "Drive Fault          : true\n",
            "",
        )
        assert provider.get_health_summary("10.0.0.2") == "Warning"

    def test_get_health_summary_unknown(self, provider, mock_run):
        mock_run.return_value = (1, "", "error")
        assert provider.get_health_summary("10.0.0.2") == "Unknown"

    def test_is_reachable_true(self, provider, mock_run):
        mock_run.return_value = (0, "Device ID: 32", "")
        assert provider.is_reachable("10.0.0.2") is True

    def test_is_reachable_false(self, provider, mock_run):
        mock_run.return_value = (1, "", "timeout")
        assert provider.is_reachable("10.0.0.2") is False

    def test_get_firmware_inventory(self, provider, mock_run):
        mock_run.return_value = (
            0,
            "Firmware Revision     : 2.1.0\n"
            "Manufacturer ID       : 12345\n",
            "",
        )
        fw = provider.get_firmware_inventory("10.0.0.2")
        assert len(fw) == 1
        assert fw[0]["name"] == "BMC Firmware"
        assert fw[0]["version"] == "2.1.0"

    def test_get_firmware_inventory_failure(self, provider, mock_run):
        mock_run.return_value = (1, "", "error")
        fw = provider.get_firmware_inventory("10.0.0.2")
        assert fw == []


# ─── Helper function tests ───────────────────────────────────────────────


class TestParseFruOutput:
    def test_basic(self):
        output = "Product Name : Server X\nProduct Serial : SN789\n"
        result = _parse_fru_output(output)
        assert result["Product Name"] == "Server X"
        assert result["Product Serial"] == "SN789"

    def test_empty(self):
        assert _parse_fru_output("") == {}

    def test_no_colon(self):
        assert _parse_fru_output("no colon line") == {}


class TestParseSdrLine:
    def test_temperature(self):
        result = _parse_sdr_line("Inlet Temp       | 22 degrees C      | ok")
        assert result is not None
        assert result["name"] == "Inlet Temp"
        assert result["value"] == 22.0
        assert result["status"] == "ok"

    def test_fan(self):
        result = _parse_sdr_line("Fan 1            | 7200 RPM          | ok")
        assert result is not None
        assert result["value"] == 7200.0

    def test_too_few_parts(self):
        assert _parse_sdr_line("only one field") is None

    def test_no_numeric(self):
        result = _parse_sdr_line("Sensor | no reading | ok")
        assert result is not None
        assert result["value"] is None

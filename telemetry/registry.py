"""
MARCE / NERSC Telemetry Metrics Registry.

Defines all 151 metrics aligned with the NERSC SOW, organised by category
and collector.  Each metric is a :class:`MetricDef` dataclass with the
canonical variable name, official source field ID, collector type, SOW
reference, and human description.

Usage::

    from telemetry.registry import METRICS, get_metrics_by_collector, Collector

    for m in get_metrics_by_collector(Collector.IDRAC):
        print(m.name, m.source_field)
"""
from __future__ import annotations

import enum
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Collector(enum.Enum):
    """Data-source / collector that provides the metric."""

    IDRAC = "idrac"               # iDRAC Redfish Telemetry
    DCGM = "dcgm"                 # NVIDIA DCGM
    OME = "ome"                   # Dell OpenManage Enterprise
    SFM = "sfm"                   # SmartFabric Manager for SONiC
    UFM = "ufm"                   # Mellanox UFM / LDMS ibnet
    OMNIA = "omnia"               # Omnia Telemetry Agent
    POWERSCALE = "powerscale"     # Dell PowerScale OneFS API
    QSS = "qss"                   # Quick Storage System (vendor-specific)
    LDMS = "ldms"                 # LDMS (various plugins)
    SLURM = "slurm"              # Slurm sacct / squeue / sinfo
    COMPUTED = "computed"          # Derived / computed metric


class MetricCategory(enum.Enum):
    """Logical grouping of metrics."""

    CPU = "cpu"
    MEMORY = "memory"
    GPU = "gpu"
    GPU_OOB = "gpu_oob"           # GPU via iDRAC (out-of-band)
    POWER_NODE = "power_node"
    POWER_RACK = "power_rack"
    THERMAL = "thermal"
    COOLING = "cooling"
    ETHERNET = "ethernet"
    INFINIBAND = "infiniband"
    NIC_RDMA = "nic_rdma"
    STORAGE_PSS = "storage_pss"
    STORAGE_QSS = "storage_qss"
    DISK_HEALTH = "disk_health"
    HW_HEALTH = "hw_health"
    SLURM_WORKLOAD = "slurm_workload"
    JOB_LEVEL = "job_level"
    AVAILABILITY = "availability"
    K8S = "k8s"
    OS_NODE = "os_node"


class MetricType(enum.Enum):
    """Prometheus metric type."""

    GAUGE = "gauge"
    COUNTER = "counter"
    HISTOGRAM = "histogram"


# ---------------------------------------------------------------------------
# MetricDef dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MetricDef:
    """Definition of a single telemetry metric."""

    id: int                        # Unique numeric ID (1-151)
    name: str                      # Recommended variable name
    display: str                   # Human-readable label
    category: MetricCategory
    collector: Collector
    source_field: str              # Official MetricID / API path / DCGM field
    source_report: str = ""        # Telemetry report name (e.g. "SystemUsage")
    sow_ref: str = ""              # NERSC SOW section reference
    metric_type: MetricType = MetricType.GAUGE
    unit: str = ""                 # e.g. "percent", "watts", "celsius"
    description: str = ""
    labels: tuple[str, ...] = ()   # Prometheus label names
    per_device: bool = False       # True if metric is per-CPU / per-DIMM / per-GPU etc.
    tags: tuple[str, ...] = ()     # Extra tags for filtering


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def get_metrics_by_category(cat: MetricCategory) -> list[MetricDef]:
    """Return all metrics in a given category."""
    return [m for m in METRICS if m.category == cat]


def get_metrics_by_collector(coll: Collector) -> list[MetricDef]:
    """Return all metrics for a given collector."""
    return [m for m in METRICS if m.collector == coll]


def get_metric_by_name(name: str) -> MetricDef | None:
    """Lookup a single metric by variable name."""
    return _BY_NAME.get(name)


def get_metric_by_id(metric_id: int) -> MetricDef | None:
    """Lookup a single metric by numeric ID."""
    return _BY_ID.get(metric_id)


# ===================================================================
# FULL METRICS CATALOGUE (151 metrics)
# ===================================================================

METRICS: tuple[MetricDef, ...] = (

    # ── 1. CPU Metrics (iDRAC) ────────────────────────────────────────
    MetricDef(
        1, "cpu_utilization_pct", "CPU Utilization",
        MetricCategory.CPU, Collector.IDRAC,
        "CPUUsage", "SystemUsage", "§5.5",
        unit="percent",
        description="CPU utilization percentage from iDRAC SystemUsage report",
    ),
    MetricDef(
        2, "cpu_frequency_mhz", "CPU Frequency",
        MetricCategory.CPU, Collector.IDRAC,
        "AvgFrequencyAcrossCores", "CPUMemMetrics", "§5.5",
        unit="mhz",
        description="Average frequency across all CPU cores",
    ),
    MetricDef(
        3, "cpu_power_watts", "CPU Power",
        MetricCategory.CPU, Collector.IDRAC,
        "TotalCPUPower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total CPU power consumption",
    ),
    MetricDef(
        4, "cpu_temperature_c", "CPU Temperature",
        MetricCategory.CPU, Collector.IDRAC,
        "TemperatureReading", "CPUSensor", "§5.5",
        unit="celsius", per_device=True,
        labels=("cpu",),
        description="Per-CPU package temperature",
    ),
    MetricDef(
        5, "cpu_c0_residency_pct", "CPU C0 Residency",
        MetricCategory.CPU, Collector.IDRAC,
        "CPUC0ResidencyHigh", "CPUMemMetrics", "§5.5",
        unit="percent",
        description="CPU C0 (active) residency — hardware-level utilization",
    ),
    MetricDef(
        6, "cpu_throttle_count", "CPU Throttling Events",
        MetricCategory.CPU, Collector.IDRAC,
        "CPUViolationCounter", "CPUMemMetrics", "§5.5",
        metric_type=MetricType.COUNTER,
        description="CPU thermal/power throttling event count",
    ),
    MetricDef(
        7, "cpu_pkg_energy_j", "CPU Package Energy",
        MetricCategory.CPU, Collector.IDRAC,
        "CPUPkgEnergy", "CPUMemMetrics", "§8.3",
        metric_type=MetricType.COUNTER, unit="joules", per_device=True,
        labels=("cpu",),
        description="Per-CPU package cumulative energy consumption",
    ),
    MetricDef(
        8, "dram_power_watts", "DRAM Power",
        MetricCategory.CPU, Collector.IDRAC,
        "DRAMPwr", "CPUMemMetrics", "§8.3",
        unit="watts",
        description="Memory subsystem power consumption",
    ),
    MetricDef(
        9, "dram_throttle_flag", "DRAM Throttling",
        MetricCategory.CPU, Collector.IDRAC,
        "DRAMThrottling", "CPUMemMetrics", "§5.5",
        description="Memory bandwidth throttling flag",
    ),

    # ── 2. Memory Metrics (iDRAC) ─────────────────────────────────────
    MetricDef(
        10, "memory_usage_pct", "Memory Usage",
        MetricCategory.MEMORY, Collector.IDRAC,
        "MemoryUsage", "SystemUsage", "§5.5",
        unit="percent",
        description="System memory utilization percentage",
    ),
    MetricDef(
        11, "memory_ce_ecc_count", "Memory Correctable ECC Errors",
        MetricCategory.MEMORY, Collector.IDRAC,
        "CorrectableECCError", "MemoryMetrics", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("dimm",),
        description="Per-DIMM correctable ECC error count",
    ),
    MetricDef(
        12, "memory_uce_ecc_count", "Memory Uncorrectable ECC Errors",
        MetricCategory.MEMORY, Collector.IDRAC,
        "UncorrectableECCError", "MemoryMetrics", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("dimm",),
        description="Per-DIMM uncorrectable ECC error count — critical",
    ),
    MetricDef(
        13, "memory_life_pct", "Memory Life Remaining",
        MetricCategory.MEMORY, Collector.IDRAC,
        "PredictedMediaLifeLeftPercent", "MemoryMetrics", "§5.5",
        unit="percent", per_device=True,
        labels=("dimm",),
        description="Persistent memory DIMM remaining life",
    ),
    MetricDef(
        14, "memory_temperature_c", "Memory Temperature",
        MetricCategory.MEMORY, Collector.IDRAC,
        "TemperatureReading", "MemorySensor", "§5.5",
        unit="celsius", per_device=True,
        labels=("dimm",),
        description="Per-DIMM temperature",
    ),
    MetricDef(
        15, "memory_parity_error", "Memory Address Parity Error",
        MetricCategory.MEMORY, Collector.IDRAC,
        "AddressParityError", "MemoryMetrics", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("dimm",),
        description="Address parity error count — hardware fault indicator",
    ),

    # ── 3. GPU Metrics — DCGM ─────────────────────────────────────────
    MetricDef(
        16, "dcgm_gpu_utilization", "GPU Utilization",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_GPU_UTIL", "", "§5.5",
        unit="percent", per_device=True,
        labels=("gpu",),
        description="GPU SM utilization percentage",
    ),
    MetricDef(
        17, "dcgm_gpu_sm_clock_mhz", "GPU SM Clock",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_SM_CLOCK", "", "§5.5",
        unit="mhz", per_device=True,
        labels=("gpu",),
        description="GPU streaming multiprocessor clock frequency",
    ),
    MetricDef(
        18, "dcgm_gpu_power_watts", "GPU Power",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_POWER_USAGE", "", "§8.3",
        unit="watts", per_device=True,
        labels=("gpu",),
        description="GPU power draw",
    ),
    MetricDef(
        19, "dcgm_gpu_temperature_c", "GPU Temperature",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_GPU_TEMP", "", "§5.5",
        unit="celsius", per_device=True,
        labels=("gpu",),
        description="GPU die temperature",
    ),
    MetricDef(
        20, "dcgm_fb_memory_used_mb", "GPU FB Memory Used",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_FB_USED", "", "§5.5",
        unit="megabytes", per_device=True,
        labels=("gpu",),
        description="GPU framebuffer memory used",
    ),
    MetricDef(
        21, "dcgm_gpu_mem_clock_mhz", "GPU Memory Clock",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_MEM_CLOCK", "", "§5.5",
        unit="mhz", per_device=True,
        labels=("gpu",),
        description="GPU memory clock frequency",
    ),
    MetricDef(
        22, "dcgm_ecc_sbe_total", "GPU ECC SBE Aggregate",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_ECC_SBE_AGG_TOTAL", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("gpu",),
        description="Aggregate single-bit (correctable) ECC errors",
    ),
    MetricDef(
        23, "dcgm_ecc_dbe_total", "GPU ECC DBE Aggregate",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_ECC_DBE_AGG_TOTAL", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("gpu",),
        description="Aggregate double-bit (uncorrectable) ECC errors — critical",
    ),
    MetricDef(
        24, "dcgm_pcie_tx_bytes", "GPU PCIe Tx Throughput",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_PCIE_TX_THROUGHPUT", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True, unit="bytes",
        labels=("gpu",),
        description="PCIe transmit throughput to GPU",
    ),
    MetricDef(
        25, "dcgm_pcie_rx_bytes", "GPU PCIe Rx Throughput",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_PCIE_RX_THROUGHPUT", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True, unit="bytes",
        labels=("gpu",),
        description="PCIe receive throughput from GPU",
    ),
    MetricDef(
        26, "dcgm_nvlink_tx_bytes", "GPU NVLink Tx",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_NVLINK_BANDWIDTH_TX_TOTAL", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True, unit="bytes",
        labels=("gpu",),
        description="NVLink transmit bandwidth (GPU-to-GPU)",
    ),
    MetricDef(
        27, "dcgm_nvlink_rx_bytes", "GPU NVLink Rx",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_NVLINK_BANDWIDTH_RX_TOTAL", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True, unit="bytes",
        labels=("gpu",),
        description="NVLink receive bandwidth (GPU-to-GPU)",
    ),
    MetricDef(
        28, "dcgm_tensor_active_pct", "GPU Tensor Core Utilization",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_PROF_PIPE_TENSOR_ACTIVE", "", "§5.5",
        unit="percent", per_device=True,
        labels=("gpu",),
        description="Tensor core pipeline active — AI/ML workload indicator",
    ),
    MetricDef(
        29, "dcgm_retired_pages_sbe", "GPU Retired Pages (SBE)",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_RETIRED_SBE", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("gpu",),
        description="Memory pages retired due to single-bit errors",
    ),
    MetricDef(
        30, "dcgm_retired_pages_dbe", "GPU Retired Pages (DBE)",
        MetricCategory.GPU, Collector.DCGM,
        "DCGM_FI_DEV_RETIRED_DBE", "", "§5.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("gpu",),
        description="Memory pages retired due to double-bit errors — may require GPU replacement",
    ),

    # ── 3b. GPU Metrics — iDRAC OOB ──────────────────────────────────
    MetricDef(
        31, "idrac_gpu_health", "GPU Health (OOB)",
        MetricCategory.GPU_OOB, Collector.IDRAC,
        "GPUHealth", "GPUMetrics", "§5.5",
        per_device=True, labels=("gpu",),
        description="Out-of-band GPU health from iDRAC",
    ),
    MetricDef(
        32, "idrac_gpu_sm_activity", "GPU SM Activity (OOB)",
        MetricCategory.GPU_OOB, Collector.IDRAC,
        "GPUSMActivity", "GPUMetrics", "§5.5",
        unit="percent", per_device=True, labels=("gpu",),
        description="GPU SM activity via iDRAC out-of-band telemetry",
    ),
    MetricDef(
        33, "idrac_gpu_sm_occupancy", "GPU SM Occupancy (OOB)",
        MetricCategory.GPU_OOB, Collector.IDRAC,
        "GPUSMOccupancy", "GPUMetrics", "§5.5",
        unit="percent", per_device=True, labels=("gpu",),
        description="GPU SM occupancy via iDRAC out-of-band telemetry",
    ),
    MetricDef(
        34, "idrac_gpu_mem_bw_pct", "GPU Memory Bandwidth (OOB)",
        MetricCategory.GPU_OOB, Collector.IDRAC,
        "GPUMemBandwidthUsage", "GPUMetrics", "§5.5",
        unit="percent", per_device=True, labels=("gpu",),
        description="GPU memory bandwidth utilization via iDRAC",
    ),

    # ── 4a. Power Metrics — Node-Level (iDRAC) ───────────────────────
    MetricDef(
        35, "node_power_watts", "Node Total Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "SystemPowerConsumption", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total node power consumption",
    ),
    MetricDef(
        36, "node_input_power_watts", "Node Input Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "SystemInputPower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Node input power from PSUs",
    ),
    MetricDef(
        37, "node_power_headroom_watts", "Node Power Headroom",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "SystemHeadRoomInstantaneous", "PowerMetrics", "§8.3",
        unit="watts",
        description="How much more power the node can draw before capping",
    ),
    MetricDef(
        38, "fan_total_power_watts", "Fan Total Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "TotalFanPower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total fan power consumption",
    ),
    MetricDef(
        39, "memory_total_power_watts", "Memory Total Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "TotalMemoryPower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total memory subsystem power",
    ),
    MetricDef(
        40, "pcie_total_power_watts", "PCIe Total Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "TotalPciePower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total PCIe slot power (includes GPU slots)",
    ),
    MetricDef(
        41, "storage_total_power_watts", "Storage Total Power",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "TotalStoragePower", "PowerMetrics", "§8.3",
        unit="watts",
        description="Total storage subsystem power",
    ),
    MetricDef(
        42, "node_power_avg_1h", "Node Power Avg (1h)",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "LastHourAvgPower", "PowerStatistics", "§8.3",
        unit="watts",
        description="Last hour average power consumption",
    ),
    MetricDef(
        43, "node_power_max_1h", "Node Power Max (1h)",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "LastHourMaxPower", "PowerStatistics", "§8.3",
        unit="watts",
        description="Last hour peak power consumption",
    ),
    MetricDef(
        44, "node_power_avg_1d", "Node Power Avg (1d)",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "LastDayAvgPower", "PowerStatistics", "§8.3",
        unit="watts",
        description="Last day average power consumption",
    ),
    MetricDef(
        45, "psu_efficiency_pct", "PSU Efficiency",
        MetricCategory.POWER_NODE, Collector.IDRAC,
        "PSUEfficiency", "ThermalMetrics", "§8.3",
        unit="percent",
        description="Power supply unit efficiency",
    ),

    # ── 4b. Power Metrics — Rack/System (OME) ────────────────────────
    MetricDef(
        46, "rack_power_watts", "Rack Total Power",
        MetricCategory.POWER_RACK, Collector.OME,
        "/api/PowerService/PhysicalGroups/{id}/PowerMonitoring",
        "", "§8.3",
        unit="watts",
        description="Rack total power via OME Power Manager",
    ),
    MetricDef(
        47, "system_power_watts", "System Total Power",
        MetricCategory.POWER_RACK, Collector.OME,
        "PowerManager/DatacenterDashboard", "", "§8.3",
        unit="watts",
        description="Datacenter/system total power via OME Power Manager",
    ),
    MetricDef(
        48, "power_excursion_event", "Power Excursion Event",
        MetricCategory.POWER_RACK, Collector.OME,
        "AlertPolicy/PowerBudgetExceeded", "", "§8.3",
        metric_type=MetricType.COUNTER,
        description="Power budget exceedance events from OME alert policy",
    ),

    # ── 5. Thermal Metrics (iDRAC) ────────────────────────────────────
    MetricDef(
        49, "inlet_temperature_c", "Inlet Temperature",
        MetricCategory.THERMAL, Collector.IDRAC,
        "TemperatureReading", "ThermalSensor", "§2, §5.5",
        unit="celsius",
        tags=("FQDD=SystemBoardInletTemp",),
        description="System board inlet air temperature",
    ),
    MetricDef(
        50, "exhaust_temperature_c", "Exhaust Temperature",
        MetricCategory.THERMAL, Collector.IDRAC,
        "TemperatureReading", "ThermalSensor", "§2",
        unit="celsius",
        tags=("FQDD=SystemBoardExhaustTemp",),
        description="System board exhaust air temperature",
    ),
    MetricDef(
        51, "inlet_temp_avg_1h", "Inlet Temp Avg (1h)",
        MetricCategory.THERMAL, Collector.IDRAC,
        "SystemAvgInletTempHour", "AggregationMetrics", "§2",
        unit="celsius",
        description="Hourly average inlet temperature",
    ),
    MetricDef(
        52, "inlet_temp_max_1h", "Inlet Temp Max (1h)",
        MetricCategory.THERMAL, Collector.IDRAC,
        "SystemMaxInletTempHour", "AggregationMetrics", "§2",
        unit="celsius",
        description="Hourly maximum inlet temperature",
    ),
    MetricDef(
        53, "rack_temp_delta_c", "Rack Temp Delta",
        MetricCategory.THERMAL, Collector.IDRAC,
        "SysRackTempDelta", "ThermalMetrics", "§2",
        unit="celsius",
        description="Inlet-to-exhaust temperature delta",
    ),
    MetricDef(
        54, "itue", "IT Equipment Utilization Efficiency",
        MetricCategory.THERMAL, Collector.IDRAC,
        "ITUE", "ThermalMetrics", "§2, §8.3",
        description="Data center IT equipment utilization efficiency",
    ),
    MetricDef(
        55, "power_to_cool_ratio", "Power-to-Cool Ratio",
        MetricCategory.THERMAL, Collector.IDRAC,
        "PowerToCoolRatio", "ThermalMetrics", "§2, §8.3",
        description="Ratio of compute power to cooling power",
    ),
    MetricDef(
        56, "airflow_utilization_pct", "System Airflow Utilization",
        MetricCategory.THERMAL, Collector.IDRAC,
        "SysAirflowUtilization", "ThermalMetrics", "§2",
        unit="percent",
        description="System airflow utilization percentage",
    ),
    MetricDef(
        57, "sys_net_airflow_cfm", "System Net Airflow",
        MetricCategory.THERMAL, Collector.IDRAC,
        "SysNetAirflow", "ThermalMetrics", "§2",
        unit="cfm",
        description="System net airflow in cubic feet per minute",
    ),
    MetricDef(
        58, "psu_heat_dissipation_w", "PSU Heat Dissipation",
        MetricCategory.THERMAL, Collector.IDRAC,
        "TotalPSUHeatDissipation", "ThermalMetrics", "§2, §8.3",
        unit="watts",
        description="Total PSU heat dissipation",
    ),

    # ── 6. Cooling / CDU Metrics (OME) ────────────────────────────────
    MetricDef(
        59, "coolant_inlet_temp_c", "Coolant Inlet Temperature",
        MetricCategory.COOLING, Collector.OME,
        "CDU/EnvironmentData/InletTemperature", "", "§2",
        unit="celsius",
        description="CDU coolant inlet temperature",
    ),
    MetricDef(
        60, "coolant_outlet_temp_c", "Coolant Outlet Temperature",
        MetricCategory.COOLING, Collector.OME,
        "CDU/EnvironmentData/OutletTemperature", "", "§2",
        unit="celsius",
        description="CDU coolant outlet temperature",
    ),
    MetricDef(
        61, "coolant_flow_lpm", "Coolant Flow Rate",
        MetricCategory.COOLING, Collector.OME,
        "CDU/CoolantPump/FlowRate", "", "§2",
        unit="lpm",
        description="Coolant flow rate in liters per minute",
    ),
    MetricDef(
        62, "pump_rpm", "Pump Speed",
        MetricCategory.COOLING, Collector.OME,
        "CDU/CoolantPump/Speed", "", "§2",
        unit="rpm",
        description="CDU pump speed / health",
    ),
    MetricDef(
        63, "leak_detected", "Leak Detection Status",
        MetricCategory.COOLING, Collector.OME,
        "CDU/CoolantLeakDetector/Status", "", "§2",
        description="Coolant leak detection status (True/False)",
    ),
    MetricDef(
        64, "dew_point_c", "Dew Point",
        MetricCategory.COOLING, Collector.OME,
        "CDU/EnvironmentData/DewPoint", "", "§2",
        unit="celsius",
        description="CDU environment dew point",
    ),
    MetricDef(
        65, "room_temperature_c", "Room Temperature",
        MetricCategory.COOLING, Collector.OME,
        "CDU/EnvironmentData/RoomTemperature", "", "§2",
        unit="celsius",
        description="Room ambient temperature",
    ),
    MetricDef(
        66, "room_humidity_pct", "Room Humidity",
        MetricCategory.COOLING, Collector.OME,
        "CDU/EnvironmentData/RoomHumidity", "", "§2",
        unit="percent",
        description="Room relative humidity",
    ),

    # ── 7. Ethernet / SFM Metrics ─────────────────────────────────────
    MetricDef(
        67, "eth_link_state", "Ethernet Link State",
        MetricCategory.ETHERNET, Collector.SFM,
        "Interface/OperStatus", "", "§6",
        description="Switch interface operational status (Up/Down)",
    ),
    MetricDef(
        68, "eth_bytes_per_sec", "Ethernet Throughput",
        MetricCategory.ETHERNET, Collector.SFM,
        "InterfaceStatistics/BytesRxTx", "", "§6",
        unit="bytes_per_sec", per_device=True,
        labels=("interface", "direction"),
        description="Ethernet Rx/Tx bytes per second",
    ),
    MetricDef(
        69, "eth_error_count", "Ethernet Error Counters",
        MetricCategory.ETHERNET, Collector.SFM,
        "InterfaceStatistics/CRCErrors", "", "§6",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("interface",),
        description="Ethernet CRC / Rx errors",
    ),
    MetricDef(
        70, "eth_qos_queue_stats", "Ethernet QoS Queue Stats",
        MetricCategory.ETHERNET, Collector.SFM,
        "QueueCounters/QueueDropPackets", "", "§4.5",
        per_device=True, labels=("interface", "queue"),
        description="QoS queue drop packets, Tx stats, Tx rate",
    ),
    MetricDef(
        71, "eth_ecn_marked_pkts", "ECN Marked Packets",
        MetricCategory.ETHERNET, Collector.SFM,
        "WRED_ECN/ECNMarkedPackets", "", "§4.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("interface", "queue"),
        description="ECN-marked packets — congestion indicator",
    ),
    MetricDef(
        72, "eth_wred_dropped_pkts", "WRED Dropped Packets",
        MetricCategory.ETHERNET, Collector.SFM,
        "WRED_ECN/WREDDroppedPackets", "", "§4.5",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("interface", "queue"),
        description="WRED dropped packets",
    ),
    MetricDef(
        73, "eth_pfc_rx_tx", "PFC Rx/Tx Statistics",
        MetricCategory.ETHERNET, Collector.SFM,
        "PFCStatistics/PFCRxTx", "", "§4.5",
        per_device=True, labels=("interface", "priority"),
        description="Priority flow control Rx/Tx per interface/priority",
    ),
    MetricDef(
        74, "eth_pfc_storm_count", "PFC Watchdog Storms",
        MetricCategory.ETHERNET, Collector.SFM,
        "PFCWatchdog/StormDetected", "", "§4.5",
        metric_type=MetricType.COUNTER,
        description="PFC watchdog storm detection events",
    ),
    MetricDef(
        75, "eth_queue_watermark", "Queue Watermark Stats",
        MetricCategory.ETHERNET, Collector.SFM,
        "Watermark/QueueWatermarkValue", "", "§4.5",
        per_device=True, labels=("priority_group",),
        description="Queue watermark / buffer utilization",
    ),
    MetricDef(
        76, "sfm_bgp_status", "BGP Connectivity Status",
        MetricCategory.ETHERNET, Collector.SFM,
        "FabricHealth/BGPConnectivity", "", "§6",
        description="SFM fabric BGP connectivity health score",
    ),
    MetricDef(
        77, "sfm_fabric_bandwidth", "Fabric Bandwidth",
        MetricCategory.ETHERNET, Collector.SFM,
        "FabricHealth/FabricBandwidth", "", "§6",
        description="SFM fabric bandwidth health score",
    ),
    MetricDef(
        78, "sfm_switch_health", "Switch Health Score",
        MetricCategory.ETHERNET, Collector.SFM,
        "SwitchHealth/Score", "", "§6",
        description="Switch health composite score (CPU%, Mem%, Temp, PSU, Fan)",
    ),
    MetricDef(
        79, "sfm_flow_anomalies", "Fabric Flow Anomalies",
        MetricCategory.ETHERNET, Collector.SFM,
        "Topology/FlowAnomalies", "", "§4.5, §6",
        description="ECN-CE flows, ROCEv2 CNP packet anomalies",
    ),

    # ── 8. InfiniBand Metrics (UFM / LDMS) ────────────────────────────
    MetricDef(
        80, "ib_link_state", "IB Link State",
        MetricCategory.INFINIBAND, Collector.UFM,
        "PortState", "", "§6.1",
        per_device=True, labels=("port",),
        description="InfiniBand port operational state",
    ),
    MetricDef(
        81, "ib_link_rate_gbps", "IB Link Speed",
        MetricCategory.INFINIBAND, Collector.UFM,
        "PortRate", "", "§6.1",
        unit="gbps", per_device=True, labels=("port",),
        description="InfiniBand link rate",
    ),
    MetricDef(
        82, "ib_error_counter", "IB Error Counters",
        MetricCategory.INFINIBAND, Collector.UFM,
        "SymbolErrorCounter,LinkErrorRecoveryCounter,LinkDownedCounter,"
        "PortRcvErrors,PortRcvRemotePhysicalErrors,PortXmitDiscards",
        "", "§6.1",
        metric_type=MetricType.COUNTER, per_device=True, labels=("port", "counter"),
        description="InfiniBand per-port error counters",
    ),
    MetricDef(
        83, "ib_congestion_events", "IB Congestion Events",
        MetricCategory.INFINIBAND, Collector.UFM,
        "CongestionCounters", "", "§4.5, §6.1",
        metric_type=MetricType.COUNTER,
        description="InfiniBand congestion event count",
    ),
    MetricDef(
        84, "ib_data_tx_rx_bytes", "IB Data Tx/Rx",
        MetricCategory.INFINIBAND, Collector.LDMS,
        "PortXmitData,PortRcvData", "", "§6.1",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("port", "direction"),
        description="InfiniBand transmit/receive data bytes",
    ),
    MetricDef(
        85, "ib_pkt_tx_rx_count", "IB Packet Tx/Rx",
        MetricCategory.INFINIBAND, Collector.LDMS,
        "PortXmitPkts,PortRcvPkts", "", "§6.1",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("port", "direction"),
        description="InfiniBand transmit/receive packet count",
    ),

    # ── 9. NIC / RDMA Metrics (iDRAC) ────────────────────────────────
    MetricDef(
        86, "nic_link_status", "NIC Link Status",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "LinkStatus", "NICStatistics", "§6",
        per_device=True, labels=("nic",),
        description="Network interface link status",
    ),
    MetricDef(
        87, "nic_rx_tx_bytes", "NIC Rx/Tx Bytes",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "RxBytes,TxBytes", "NICStatistics", "§6",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("nic", "direction"),
        description="NIC receive/transmit byte counters",
    ),
    MetricDef(
        88, "nic_rx_fcs_errors", "NIC Rx FCS Errors",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "LanFCSRxErrors", "NICStatistics", "§6",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("nic",),
        description="NIC receive FCS (frame check sequence) errors",
    ),
    MetricDef(
        89, "rdma_rx_tx_bytes", "RDMA Rx/Tx Bytes",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "RDMARxTotalBytes,RDMATxTotalBytes", "NICStatistics", "§6.1",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("nic", "direction"),
        description="RoCE/RDMA receive/transmit byte counters",
    ),
    MetricDef(
        90, "rdma_errors", "RDMA Errors",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "RDMATotalProtectionErrors,RDMATotalProtocolErrors",
        "NICStatistics", "§6.1",
        metric_type=MetricType.COUNTER, per_device=True,
        labels=("nic", "error_type"),
        description="RDMA protection and protocol error counters",
    ),
    MetricDef(
        91, "sfp_temperature_c", "SFP Temperature",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "SFPTemperature", "SFPTransceiver", "§6",
        unit="celsius", per_device=True, labels=("port",),
        description="SFP transceiver temperature",
    ),
    MetricDef(
        92, "sfp_optical_power", "SFP Optical Power",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "TxOutputPower,RxInputPower", "SFPTransceiver", "§6",
        per_device=True, labels=("port", "direction"),
        description="SFP Tx/Rx optical power (dBm)",
    ),
    MetricDef(
        93, "nic_temperature_c", "NIC Temperature",
        MetricCategory.NIC_RDMA, Collector.IDRAC,
        "TemperatureReading", "NICSensor", "§6",
        unit="celsius", per_device=True, labels=("nic",),
        description="Network adapter temperature",
    ),

    # ── 10. Storage PSS (PowerScale) ──────────────────────────────────
    MetricDef(
        94, "pss_read_bw_gbps", "PSS Read Bandwidth",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "node.ifs.bytes.in.rate", "", "§7.1",
        unit="gbps",
        description="PowerScale parallel storage read bandwidth",
    ),
    MetricDef(
        95, "pss_write_bw_gbps", "PSS Write Bandwidth",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "node.ifs.bytes.out.rate", "", "§7.1",
        unit="gbps",
        description="PowerScale parallel storage write bandwidth",
    ),
    MetricDef(
        96, "pss_iops", "PSS IOPS",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "node.ifs.ops.in.rate,node.ifs.ops.out.rate", "", "§7.1",
        description="PowerScale I/O operations per second",
    ),
    MetricDef(
        97, "pss_capacity_used_tb", "PSS Capacity Used",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "storagepool/storagepools/UsedBytes", "", "§7.1",
        unit="terabytes",
        description="PowerScale capacity utilization",
    ),
    MetricDef(
        98, "pss_nfs_latency_ms", "PSS NFS Latency",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "node.protostats.nfs.latency", "", "§7.1",
        unit="milliseconds",
        description="PowerScale NFS operation latency",
    ),
    MetricDef(
        99, "pss_nfs_connections", "PSS NFS Connections",
        MetricCategory.STORAGE_PSS, Collector.POWERSCALE,
        "node.clientstats.active.nfs", "", "§7.1",
        description="PowerScale active NFS client connections",
    ),

    # ── 11. Storage QSS ───────────────────────────────────────────────
    MetricDef(
        100, "qss_read_bw_gbps", "QSS Read Bandwidth",
        MetricCategory.STORAGE_QSS, Collector.QSS,
        "vendor_api/read_bw", "", "§7.2",
        unit="gbps",
        description="Quick storage system read bandwidth",
    ),
    MetricDef(
        101, "qss_write_bw_gbps", "QSS Write Bandwidth",
        MetricCategory.STORAGE_QSS, Collector.QSS,
        "vendor_api/write_bw", "", "§7.2",
        unit="gbps",
        description="Quick storage system write bandwidth",
    ),
    MetricDef(
        102, "qss_iops", "QSS IOPS",
        MetricCategory.STORAGE_QSS, Collector.QSS,
        "vendor_api/iops", "", "§7.2",
        description="Quick storage system IOPS",
    ),
    MetricDef(
        103, "qss_latency_ms", "QSS Latency",
        MetricCategory.STORAGE_QSS, Collector.QSS,
        "vendor_api/latency", "", "§7.2",
        unit="milliseconds",
        description="Quick storage system I/O latency",
    ),
    MetricDef(
        104, "qss_job_io_bytes", "QSS Per-Job I/O",
        MetricCategory.STORAGE_QSS, Collector.LDMS,
        "LustreSampler/job_io", "", "§4.3, §7.2",
        unit="bytes",
        labels=("job_id",),
        description="Per-job I/O bytes via LDMS Lustre/QSS sampler",
    ),

    # ── 12. Disk Health (iDRAC) ───────────────────────────────────────
    MetricDef(
        105, "disk_temperature_c", "Disk Temperature",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "DriveTemperature", "StorageDiskSMARTData", "§7",
        unit="celsius", per_device=True, labels=("disk",),
        description="SMART disk drive temperature",
    ),
    MetricDef(
        106, "disk_life_remaining_pct", "Disk Life Remaining",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "PercentDriveLifeRemaining", "StorageDiskSMARTData", "§7",
        unit="percent", per_device=True, labels=("disk",),
        description="SMART predicted drive life remaining",
    ),
    MetricDef(
        107, "disk_uce_count", "Disk Uncorrectable Errors",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "UncorrectableErrorCount", "StorageDiskSMARTData", "§7",
        metric_type=MetricType.COUNTER, per_device=True, labels=("disk",),
        description="Disk uncorrectable error count",
    ),
    MetricDef(
        108, "disk_power_on_hours", "Disk Power-On Hours",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "PowerOnHours", "StorageDiskSMARTData", "§7",
        metric_type=MetricType.COUNTER, per_device=True, labels=("disk",),
        description="Cumulative disk power-on hours",
    ),
    MetricDef(
        109, "nvme_avail_spare_pct", "NVMe Available Spare",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "AvailableSpare", "NVMeSMARTData", "§7",
        unit="percent", per_device=True, labels=("disk",),
        description="NVMe available spare capacity",
    ),
    MetricDef(
        110, "nvme_pct_used", "NVMe Percentage Used",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "PercentageUsed", "NVMeSMARTData", "§7",
        unit="percent", per_device=True, labels=("disk",),
        description="NVMe drive percentage used (wear indicator)",
    ),
    MetricDef(
        111, "nvme_critical_warning", "NVMe Critical Warning",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "CriticalWarning", "NVMeSMARTData", "§7",
        per_device=True, labels=("disk",),
        description="NVMe critical warning bitmask",
    ),
    MetricDef(
        112, "nvme_temperature_c", "NVMe Temperature",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "CompositeTemparature", "NVMeSMARTData", "§7",
        unit="celsius", per_device=True, labels=("disk",),
        description="NVMe composite temperature (note: Dell spelling is Temparature)",
    ),
    MetricDef(
        113, "storage_sensor_temp_c", "Storage Sensor Temperature",
        MetricCategory.DISK_HEALTH, Collector.IDRAC,
        "TemperatureReading", "StorageSensor", "§7",
        unit="celsius", per_device=True, labels=("controller",),
        description="Storage controller sensor temperature",
    ),

    # ── 13. Hardware Health (iDRAC + OME) ─────────────────────────────
    MetricDef(
        114, "fan_rpm", "Fan Speed",
        MetricCategory.HW_HEALTH, Collector.IDRAC,
        "RPMReading", "FanSensor", "§5.5",
        unit="rpm", per_device=True, labels=("fan",),
        description="Fan speed in RPM",
    ),
    MetricDef(
        115, "psu_temperature_c", "PSU Temperature",
        MetricCategory.HW_HEALTH, Collector.IDRAC,
        "PSUTemperatureReading", "PSUMetrics", "§5.5",
        unit="celsius", per_device=True, labels=("psu",),
        description="Power supply unit temperature",
    ),
    MetricDef(
        116, "psu_fan_rpm", "PSU Fan Speed",
        MetricCategory.HW_HEALTH, Collector.IDRAC,
        "PSURPMReading", "PSUMetrics", "§5.5",
        unit="rpm", per_device=True, labels=("psu",),
        description="PSU internal fan speed",
    ),
    MetricDef(
        117, "voltage_reading_v", "Voltage Readings",
        MetricCategory.HW_HEALTH, Collector.IDRAC,
        "VoltageReading", "Sensor", "§5.5",
        unit="volts", per_device=True, labels=("sensor",),
        description="System voltage sensor readings",
    ),
    MetricDef(
        118, "amperage_reading_a", "Amperage Readings",
        MetricCategory.HW_HEALTH, Collector.IDRAC,
        "AmpsReading", "Sensor", "§5.5",
        unit="amps", per_device=True, labels=("sensor",),
        description="System amperage sensor readings",
    ),
    MetricDef(
        119, "ome_device_health", "OME Device Health",
        MetricCategory.HW_HEALTH, Collector.OME,
        "DeviceDetails/HealthStatus", "", "§5.5",
        description="OME device health rollup (Normal/Warning/Critical)",
    ),
    MetricDef(
        120, "ome_fw_compliance", "OME Firmware Compliance",
        MetricCategory.HW_HEALTH, Collector.OME,
        "Firmware/Compliance/CurrentVsBaseline", "", "§8.2",
        description="OME firmware compliance vs baseline",
    ),

    # ── 14. Slurm Workload (Omnia) ────────────────────────────────────
    MetricDef(
        121, "slurm_running_jobs", "Running Jobs",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "RunningJobs", "", "§5.5",
        description="Number of currently running Slurm jobs",
    ),
    MetricDef(
        122, "slurm_queued_jobs", "Queued Jobs",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "QueuedJobs", "", "§5.5",
        description="Number of pending/queued Slurm jobs",
    ),
    MetricDef(
        123, "slurm_failed_jobs", "Failed Jobs",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "FailedJobs", "", "§5.5",
        metric_type=MetricType.COUNTER,
        description="Count of failed Slurm jobs",
    ),
    MetricDef(
        124, "slurm_nodes_up", "Nodes Up",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "NodesUp", "", "§5.5, §8.1",
        description="Number of available Slurm nodes (idle/mixed/completing)",
    ),
    MetricDef(
        125, "slurm_nodes_down", "Nodes Down",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "NodesDown", "", "§5.5, §8.1",
        description="Number of unavailable Slurm nodes (down/drained/fail/maint)",
    ),
    MetricDef(
        126, "slurm_nodes_total", "Nodes Total",
        MetricCategory.SLURM_WORKLOAD, Collector.OMNIA,
        "NodesTotal", "", "§5.5",
        description="Total number of Slurm nodes",
    ),

    # ── 15. Job-Level Metrics (LDMS / sacct) ──────────────────────────
    MetricDef(
        127, "job_runtime_sec", "Job Runtime",
        MetricCategory.JOB_LEVEL, Collector.LDMS,
        "sacct/Elapsed", "", "§5.5",
        unit="seconds", labels=("job_id",),
        description="Job elapsed wall-clock time",
    ),
    MetricDef(
        128, "job_startup_time_sec", "Job Startup Time",
        MetricCategory.JOB_LEVEL, Collector.LDMS,
        "sacct/Start-Submit", "", "§3",
        unit="seconds", labels=("job_id",),
        description="Job wait time (Start - Submit)",
    ),
    MetricDef(
        129, "job_interrupt_count", "Job Interruptions",
        MetricCategory.JOB_LEVEL, Collector.LDMS,
        "sacct/ExitCode,State", "", "§8.1",
        metric_type=MetricType.COUNTER,
        description="Count of FAILED/CANCELLED/TIMEOUT job states",
    ),
    MetricDef(
        130, "job_runtime_cov", "Runtime CoV",
        MetricCategory.JOB_LEVEL, Collector.COMPUTED,
        "stdev(runtime)/mean(runtime)", "", "§4.1",
        description="Coefficient of variation of runtime across identical submissions",
    ),
    MetricDef(
        131, "job_cpu_time_sec", "Job CPU Time",
        MetricCategory.JOB_LEVEL, Collector.SLURM,
        "sacct/CPUTimeRAW", "", "§5.5",
        unit="seconds", labels=("job_id",),
        description="Total CPU time consumed by job",
    ),
    MetricDef(
        132, "job_max_rss_kb", "Job Max RSS Memory",
        MetricCategory.JOB_LEVEL, Collector.SLURM,
        "sacct/MaxRSS", "", "§5.5",
        unit="kilobytes", labels=("job_id",),
        description="Maximum resident set size of job",
    ),
    MetricDef(
        133, "job_gpu_count", "Job GPU TRES",
        MetricCategory.JOB_LEVEL, Collector.SLURM,
        "sacct/ReqTRES/gres_gpu", "", "§5.5",
        labels=("job_id",),
        description="Number of GPUs requested by job",
    ),

    # ── 16. Availability & Audit (OME + LDMS + Omnia) ────────────────
    MetricDef(
        134, "system_availability_pct", "System Availability",
        MetricCategory.AVAILABILITY, Collector.COMPUTED,
        "(total_time - downtime) / total_time * 100", "", "§8.1",
        unit="percent",
        description="Computed system availability percentage",
    ),
    MetricDef(
        135, "ome_audit_log", "OME Audit Log",
        MetricCategory.AVAILABILITY, Collector.OME,
        "/api/ApplicationService/AuditLogs", "", "§8.1",
        description="OME audit log entries",
    ),
    MetricDef(
        136, "sfm_event_log", "SFM Event Log",
        MetricCategory.AVAILABILITY, Collector.SFM,
        "Dashboard/Events", "", "§8.1",
        description="SmartFabric Manager event/alarm log",
    ),
    MetricDef(
        137, "dmesg_errors", "dmesg Error Log",
        MetricCategory.AVAILABILITY, Collector.OMNIA,
        "dmesg", "", "§5.5",
        description="Kernel dmesg error analysis — Pass/Fail/Unknown",
    ),
    MetricDef(
        138, "unique_user_login", "Unique User Logins",
        MetricCategory.AVAILABILITY, Collector.OMNIA,
        "UniqueUserLogin", "", "§5.5",
        description="Count of unique user logins",
    ),

    # ── 17. Kubernetes Health (Omnia) ─────────────────────────────────
    MetricDef(
        139, "k8s_pods_status", "K8s Pods Status",
        MetricCategory.K8S, Collector.OMNIA,
        "Kubernetespodsstatus", "", "§5.5",
        description="Kubernetes pods health — Pass when all running",
    ),
    MetricDef(
        140, "k8s_nodes_status", "K8s Nodes Status",
        MetricCategory.K8S, Collector.OMNIA,
        "kubernetesnodesstatus", "", "§5.5",
        description="Kubernetes nodes health — Pass when all Ready",
    ),
    MetricDef(
        141, "k8s_child_node_status", "K8s Child Node Status",
        MetricCategory.K8S, Collector.OMNIA,
        "Kuberneteschildnode", "", "§5.5",
        description="Kubernetes child node readiness",
    ),
    MetricDef(
        142, "k8s_components_health", "K8s Components Health",
        MetricCategory.K8S, Collector.OMNIA,
        "kubernetescomponentsstatus", "", "§5.5",
        description="Kubernetes component liveness (kubectl get --raw=/livez)",
    ),

    # ── 18. OS / Node-Level (Omnia psutil) ────────────────────────────
    MetricDef(
        143, "blocked_processes", "Blocked Processes",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "BlockedProcesses", "", "§5.5",
        description="Number of blocked processes (from /proc/stat)",
    ),
    MetricDef(
        144, "cpu_system_sec", "CPU System Time",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "CPUSystem", "", "§5.5",
        unit="seconds", metric_type=MetricType.COUNTER,
        description="Cumulative CPU time in system mode",
    ),
    MetricDef(
        145, "cpu_iowait_sec", "CPU I/O Wait Time",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "CPUWait", "", "§5.5",
        unit="seconds", metric_type=MetricType.COUNTER,
        description="Cumulative CPU time in I/O wait",
    ),
    MetricDef(
        146, "net_errors_recv", "Network Errors Received",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "ErrorsRecv", "", "§6",
        metric_type=MetricType.COUNTER,
        description="Network interface receive errors (psutil)",
    ),
    MetricDef(
        147, "net_errors_sent", "Network Errors Sent",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "ErrorsSent", "", "§6",
        metric_type=MetricType.COUNTER,
        description="Network interface send errors (psutil)",
    ),
    MetricDef(
        148, "hw_corrupted_memory_kb", "Hardware Corrupted Memory",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "HardwareCorruptedMemory", "", "§5.5",
        unit="kilobytes",
        description="Hardware-corrupted memory (from /proc/meminfo)",
    ),
    MetricDef(
        149, "smart_hda_temp_c", "SMART HDA Temperature",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "SMARTHDATemp", "", "§7",
        unit="celsius",
        description="SMART hard disk assembly temperature",
    ),
    MetricDef(
        150, "smart_disk_health", "SMART Disk Health",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "Smart", "", "§7",
        description="SMART overall health — Pass/Fail/Unknown",
    ),
    MetricDef(
        151, "beegfs_status", "BeeGFS Client Status",
        MetricCategory.OS_NODE, Collector.OMNIA,
        "beegfs-beegfsstat", "", "§7",
        description="BeeGFS client status — Pass/Fail/Unknown (if deployed)",
    ),
)

# ---------------------------------------------------------------------------
# Lookup indices (built once at import time)
# ---------------------------------------------------------------------------
_BY_NAME: dict[str, MetricDef] = {m.name: m for m in METRICS}
_BY_ID: dict[int, MetricDef] = {m.id: m for m in METRICS}

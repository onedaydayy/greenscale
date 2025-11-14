#!/usr/bin/env python3
"""
Power consumption calculation engine.
Calculates dynamic power consumption based on real CPU/memory utilization.

NO FAKE DATA - all calculations based on:
- Hardware metadata from etcd (TDP, idle/max power)
- Real utilization metrics from Prometheus node_exporter
"""

import logging
from typing import Dict

logger = logging.getLogger(__name__)


def calculate_power_consumption(
    cpu_utilization: float,
    memory_utilization: float,
    power_idle_watts: int,
    power_max_watts: int,
    memory_gb: int
) -> Dict[str, float]:
    """
    Calculate realistic power consumption based on utilization.

    Uses a linear power model (sufficient for academic demonstration):
    - CPU power scales linearly from idle to max based on utilization
    - Memory power is mostly static (~4W per 8GB DIMM)
    - Total = CPU power + memory power

    Industry references:
    - Idle power: typically 40-50% of TDP for servers
    - Memory: ~3-5W per 8GB DDR4 DIMM (mostly static)
    - Linear model is acceptable for CPUs in 20-80% utilization range

    Args:
        cpu_utilization: CPU usage ratio (0.0 to 1.0)
        memory_utilization: Memory usage ratio (0.0 to 1.0) [currently not used in calculation]
        power_idle_watts: Idle power consumption (baseline when CPU at 0%)
        power_max_watts: Maximum power consumption (at CPU 100%)
        memory_gb: Total RAM in GB

    Returns:
        Dictionary with power breakdown:
        - power_cpu_watts: CPU power consumption
        - power_memory_watts: Memory power consumption (static)
        - power_total_watts: Total power consumption
    """
    # Clamp utilization to valid range
    cpu_util = max(0.0, min(1.0, cpu_utilization))

    # CPU power: linear model
    # P_cpu = P_idle + (P_max - P_idle) * utilization
    power_cpu_dynamic_range = power_max_watts - power_idle_watts
    power_cpu = power_idle_watts + (power_cpu_dynamic_range * cpu_util)

    # Memory power: mostly static consumption
    # Conservative estimate: 4W per 8GB DIMM
    # Note: Memory power doesn't vary significantly with utilization
    power_memory = (memory_gb / 8.0) * 4.0

    # Total power
    power_total = power_cpu + power_memory

    logger.debug(
        f"Power calculation: CPU util={cpu_util:.2%}, "
        f"CPU power={power_cpu:.1f}W (idle={power_idle_watts}W, max={power_max_watts}W), "
        f"Memory power={power_memory:.1f}W ({memory_gb}GB), "
        f"Total={power_total:.1f}W"
    )

    return {
        "power_cpu_watts": round(power_cpu, 2),
        "power_memory_watts": round(power_memory, 2),
        "power_total_watts": round(power_total, 2)
    }


def calculate_energy_consumption(
    power_watts: float,
    interval_seconds: int
) -> float:
    """
    Calculate energy consumption over a time interval.

    E = P * t

    Args:
        power_watts: Average power during interval (watts)
        interval_seconds: Time interval in seconds

    Returns:
        Energy consumption in kWh
    """
    # E (kWh) = P (watts) / 1000 * t (seconds) / 3600
    energy_kwh = (power_watts / 1000.0) * (interval_seconds / 3600.0)
    return energy_kwh


def calculate_carbon_emissions(
    energy_kwh: float,
    carbon_intensity_gco2_per_kwh: float
) -> float:
    """
    Calculate carbon emissions based on energy consumption and grid carbon intensity.

    Args:
        energy_kwh: Energy consumption in kWh
        carbon_intensity_gco2_per_kwh: Carbon intensity in gCO2/kWh
            (from sustainability_signals service or default ~300 for US grid)

    Returns:
        Carbon emissions in gCO2
    """
    return energy_kwh * carbon_intensity_gco2_per_kwh

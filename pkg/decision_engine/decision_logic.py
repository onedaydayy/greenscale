"""
Decision logic for GreenScale node placement.

Implements the multi-factor cost function:
Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R

Where:
- E_cost: Energy cost (static + dynamic power consumption)
- W_cost: Wake-up penalty (high cost if node is powered-off)
- T_cost: Thermal penalty (HVAC efficiency and cooling costs) [MOCKED]
- R: Renewable mismatch penalty (carbon intensity) [MOCKED]
"""

import os
import logging
from typing import Dict, List, Optional
import numpy as np


class CostWeights:
    """Configuration for cost function weights."""

    def __init__(self):
        self.energy = float(os.getenv("WEIGHT_ENERGY", "1.0"))
        self.wakeup = float(os.getenv("WEIGHT_WAKEUP", "1.0"))
        self.thermal = float(os.getenv("WEIGHT_THERMAL", "0.5"))
        self.renewable = float(os.getenv("WEIGHT_RENEWABLE", "0.5"))

        # Power estimation constants (watts)
        self.cpu_power_delta = float(os.getenv("CPU_POWER_DELTA_WATTS", "50.0"))
        self.mem_power_delta = float(os.getenv("MEM_POWER_DELTA_WATTS", "20.0"))

        # Wake-up penalty constant (large value to discourage cold boots)
        self.wakeup_penalty = float(os.getenv("WAKEUP_PENALTY_VALUE", "1000.0"))


class NodeCandidate:
    """Represents a candidate node for placement with all relevant data."""

    def __init__(
        self,
        node_id: str,
        power_state: str,  # "running" or "stopped"
        cpu_cores: int,
        memory_gb: int,
        idle_power_watts: int,
        zone: str,
        available_cpu_cores: float,  # Cores available after current usage
        available_memory_gb: float,  # GB available after current usage
        location: str = "US",  # Country code for carbon intensity queries
        hvac_zone: str = "default",  # HVAC zone for thermal data queries
    ):
        self.node_id = node_id
        self.power_state = power_state
        self.cpu_cores = cpu_cores
        self.memory_gb = memory_gb
        self.idle_power_watts = idle_power_watts
        self.zone = zone
        self.available_cpu_cores = available_cpu_cores
        self.available_memory_gb = available_memory_gb
        self.location = location
        self.hvac_zone = hvac_zone


class WorkloadRequirements:
    """Represents resource requirements for a workload."""

    def __init__(self, cpu_cores: float, memory_gb: float):
        self.cpu_cores = cpu_cores
        self.memory_gb = memory_gb


def calculate_energy_cost(
    node: NodeCandidate,
    workload: WorkloadRequirements,
    weights: CostWeights,
) -> float:
    """
    Calculate energy cost for placing workload on node.

    E_cost = idle_power + (cpu_fraction * cpu_power_delta) + (mem_fraction * mem_power_delta)

    Args:
        node: Candidate node
        workload: Workload resource requirements
        weights: Cost weight configuration

    Returns:
        Energy cost in watts (predicted total power consumption)
    """
    # Calculate resource utilization fractions
    cpu_fraction = workload.cpu_cores / node.cpu_cores if node.cpu_cores > 0 else 0
    mem_fraction = workload.memory_gb / node.memory_gb if node.memory_gb > 0 else 0

    # Dynamic power based on resource usage
    cpu_power = cpu_fraction * weights.cpu_power_delta
    mem_power = mem_fraction * weights.mem_power_delta

    # Total energy cost: idle + dynamic
    energy_cost = node.idle_power_watts + cpu_power + mem_power

    return energy_cost


def calculate_wakeup_penalty(
    node: NodeCandidate,
    weights: CostWeights,
) -> float:
    """
    Calculate wake-up penalty for node.

    High penalty if node is powered-off (to account for boot energy and delay).
    Zero penalty if node is already running.

    Args:
        node: Candidate node
        weights: Cost weight configuration

    Returns:
        Wake-up penalty (0 if running, large value if stopped)
    """
    if node.power_state == "stopped":
        return weights.wakeup_penalty
    return 0.0


def calculate_thermal_cost(
    node: NodeCandidate,
    temperature_c: Optional[float] = None,
) -> float:
    """
    Calculate thermal penalty for node based on HVAC zone temperature.

    Higher temperature indicates less efficient cooling, resulting in higher cost.
    Temperature is used directly as the penalty value.

    Args:
        node: Candidate node
        temperature_c: Temperature in Celsius from sustainability_signals (optional)

    Returns:
        Thermal penalty cost (temperature-based)
    """
    if temperature_c is not None:
        # Higher temperature = higher cost
        # Temperature is already a good cost metric (15-30°C range)
        return temperature_c

    # Fallback: use default temperature for the zone
    # Default mock values by zone (for graceful degradation)
    default_temps = {
        "zone-a": 20.0,
        "zone-b": 22.5,
        "zone-c": 25.0,
    }
    fallback_temp = default_temps.get(node.zone, 22.0)
    logging.debug(f"No thermal data for node {node.node_id}, using fallback: {fallback_temp}°C")
    return fallback_temp


def calculate_renewable_penalty(
    carbon_intensity: Optional[float] = None,
    location: str = "US",
) -> float:
    """
    Calculate renewable mismatch penalty based on grid carbon intensity.

    Higher carbon intensity indicates dirtier grid energy, resulting in higher penalty.
    This encourages placement in regions/times with cleaner energy.

    Args:
        carbon_intensity: Carbon intensity in gCO2/kWh from sustainability signals
        location: Geographic location (for fallback logging)

    Returns:
        Renewable mismatch penalty (higher when grid is carbon-intensive)
    """
    if carbon_intensity is not None:
        # Normalize carbon intensity to a penalty value
        # Typical range: 100-600 gCO2/kWh -> 10-60 penalty units
        # Division by 10 keeps it in reasonable range for cost function
        return carbon_intensity / 10.0

    # Fallback: use default carbon intensity for location
    # These are rough estimates if sustainability signals are unavailable
    default_carbon = {
        "US": 40.8,    # ~408 gCO2/kWh / 10
        "GB": 27.2,    # ~272 gCO2/kWh / 10
        "DE": 36.3,    # ~363 gCO2/kWh / 10
        "FR": 9.1,     # ~91 gCO2/kWh / 10
        "SG": 43.1,    # ~431 gCO2/kWh / 10
        "DEFAULT": 40.0,
    }
    fallback_penalty = default_carbon.get(location, default_carbon["DEFAULT"])
    logging.debug(f"No carbon intensity for {location}, using fallback: {fallback_penalty * 10}gCO2/kWh")
    return fallback_penalty


def calculate_total_cost(
    node: NodeCandidate,
    workload: WorkloadRequirements,
    weights: CostWeights,
    temperature_c: Optional[float] = None,
    carbon_intensity: Optional[float] = None,
) -> float:
    """
    Calculate total placement cost for a node.

    Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R

    Args:
        node: Candidate node
        workload: Workload resource requirements
        weights: Cost weight configuration
        temperature_c: Temperature in Celsius from sustainability signals (optional)
        carbon_intensity: Carbon intensity in gCO2/kWh from sustainability signals (optional)

    Returns:
        Total cost for placing workload on this node
    """
    e_cost = calculate_energy_cost(node, workload, weights)
    w_cost = calculate_wakeup_penalty(node, weights)
    t_cost = calculate_thermal_cost(node, temperature_c)
    r_cost = calculate_renewable_penalty(carbon_intensity, node.location)

    total_cost = (
        weights.energy * e_cost +
        weights.wakeup * w_cost +
        weights.thermal * t_cost +
        weights.renewable * r_cost
    )

    logging.debug(
        f"Node {node.node_id}: E={e_cost:.2f}W, W={w_cost:.0f}, T={t_cost:.2f}°C, "
        f"R={r_cost:.2f} (carbon={carbon_intensity or 'fallback'}gCO2/kWh) => Total={total_cost:.2f}"
    )

    return total_cost


def select_optimal_node(
    candidates: List[NodeCandidate],
    workload: WorkloadRequirements,
    weights: CostWeights,
    node_thermal_data: Optional[Dict[str, float]] = None,
    node_carbon_intensity: Optional[Dict[str, float]] = None,
) -> Optional[NodeCandidate]:
    """
    Select the optimal node from candidates using cost function.

    Uses NumPy for efficient vectorized computation with per-node sustainability data.

    Args:
        candidates: List of candidate nodes
        workload: Workload resource requirements
        weights: Cost weight configuration
        node_thermal_data: Optional dict mapping node_id to temperature (°C)
        node_carbon_intensity: Optional dict mapping node_id to carbon intensity (gCO2/kWh)

    Returns:
        Optimal node with minimum cost, or None if no candidates
    """
    if not candidates:
        return None

    # Calculate cost for all candidates with per-node sustainability data
    costs = []
    for node in candidates:
        temp = node_thermal_data.get(node.node_id) if node_thermal_data else None
        carbon = node_carbon_intensity.get(node.node_id) if node_carbon_intensity else None
        cost = calculate_total_cost(node, workload, weights, temp, carbon)
        costs.append(cost)
        # Log each candidate for debugging
        logging.info(
            f"  Candidate {node.node_id:15s} | cost={cost:7.2f} | state={node.power_state:8s} | "
            f"cpu={node.available_cpu_cores:.1f}/{node.cpu_cores} | mem={node.available_memory_gb:.1f}/{node.memory_gb}GB | "
            f"idle_power={node.idle_power_watts}W | temp={temp:.1f}°C | zone={node.zone}"
        )

    costs = np.array(costs)

    # Find minimum cost index
    min_idx = np.argmin(costs)
    optimal_node = candidates[min_idx]

    logging.info(
        f"Selected node {optimal_node.node_id} with cost {costs[min_idx]:.2f} "
        f"(out of {len(candidates)} candidates)"
    )

    return optimal_node


def can_accommodate_workload(
    node: NodeCandidate,
    workload: WorkloadRequirements,
) -> bool:
    """
    Check if node has sufficient capacity for workload.

    Args:
        node: Candidate node
        workload: Workload resource requirements

    Returns:
        True if node can accommodate workload, False otherwise
    """
    has_cpu = node.available_cpu_cores >= workload.cpu_cores
    has_memory = node.available_memory_gb >= workload.memory_gb

    return has_cpu and has_memory

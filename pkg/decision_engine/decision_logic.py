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
    ):
        self.node_id = node_id
        self.power_state = power_state
        self.cpu_cores = cpu_cores
        self.memory_gb = memory_gb
        self.idle_power_watts = idle_power_watts
        self.zone = zone
        self.available_cpu_cores = available_cpu_cores
        self.available_memory_gb = available_memory_gb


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
    thermal_data: Optional[Dict[str, float]] = None,
) -> float:
    """
    Calculate thermal penalty for node.

    MOCKED FOR NOW: Returns a placeholder based on zone.
    Real implementation would use HVAC efficiency data from sustainability_signals.

    Args:
        node: Candidate node
        thermal_data: Optional thermal data from sustainability signals

    Returns:
        Thermal penalty cost
    """
    # Mock: Higher penalty for zones with poor cooling
    # In reality, this would query sustainability_signals for zone thermal efficiency
    if thermal_data and node.zone in thermal_data:
        # Higher temperature = higher cost
        return thermal_data[node.zone]

    # Default mock values by zone
    mock_penalties = {
        "zone-a": 10.0,
        "zone-b": 15.0,
        "zone-c": 20.0,
    }
    return mock_penalties.get(node.zone, 12.5)  # Default moderate penalty


def calculate_renewable_penalty(
    location: str = "local",
    carbon_intensity: Optional[float] = None,
) -> float:
    """
    Calculate renewable mismatch penalty.

    MOCKED FOR NOW: Returns a placeholder.
    Real implementation would use real-time grid carbon intensity.

    Args:
        location: Geographic location
        carbon_intensity: Carbon intensity in gCO2/kWh from sustainability signals

    Returns:
        Renewable mismatch penalty (higher when grid is carbon-intensive)
    """
    if carbon_intensity is not None:
        # Normalize carbon intensity to a penalty value
        # Example: 100 gCO2/kWh = low penalty, 500+ = high penalty
        return carbon_intensity / 10.0

    # Default mock value
    return 12.34  # Placeholder


def calculate_total_cost(
    node: NodeCandidate,
    workload: WorkloadRequirements,
    weights: CostWeights,
    thermal_data: Optional[Dict[str, float]] = None,
    carbon_intensity: Optional[float] = None,
) -> float:
    """
    Calculate total placement cost for a node.

    Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R

    Args:
        node: Candidate node
        workload: Workload resource requirements
        weights: Cost weight configuration
        thermal_data: Optional thermal data by zone
        carbon_intensity: Optional carbon intensity value

    Returns:
        Total cost for placing workload on this node
    """
    e_cost = calculate_energy_cost(node, workload, weights)
    w_cost = calculate_wakeup_penalty(node, weights)
    t_cost = calculate_thermal_cost(node, thermal_data)
    r_cost = calculate_renewable_penalty(carbon_intensity=carbon_intensity)

    total_cost = (
        weights.energy * e_cost +
        weights.wakeup * w_cost +
        weights.thermal * t_cost +
        weights.renewable * r_cost
    )

    logging.debug(
        f"Node {node.node_id}: E={e_cost:.2f}W, W={w_cost:.0f}, T={t_cost:.2f}, "
        f"R={r_cost:.2f} => Total={total_cost:.2f}"
    )

    return total_cost


def select_optimal_node(
    candidates: List[NodeCandidate],
    workload: WorkloadRequirements,
    weights: CostWeights,
    thermal_data: Optional[Dict[str, float]] = None,
    carbon_intensity: Optional[float] = None,
) -> Optional[NodeCandidate]:
    """
    Select the optimal node from candidates using cost function.

    Uses NumPy for efficient vectorized computation.

    Args:
        candidates: List of candidate nodes
        workload: Workload resource requirements
        weights: Cost weight configuration
        thermal_data: Optional thermal data by zone
        carbon_intensity: Optional carbon intensity value

    Returns:
        Optimal node with minimum cost, or None if no candidates
    """
    if not candidates:
        return None

    # Calculate cost for all candidates
    costs = np.array([
        calculate_total_cost(node, workload, weights, thermal_data, carbon_intensity)
        for node in candidates
    ])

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

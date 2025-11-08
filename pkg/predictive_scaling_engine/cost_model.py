"""
Multi-Cost Optimizer for Predictive Scaling Engine

Implements the same cost function as Decision Engine:
Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R

Where:
- E_cost: Energy cost (static + dynamic power consumption)
- W_cost: Wake-up penalty (high cost if node is powered-off)
- T_cost: Thermal penalty (HVAC efficiency and cooling costs)
- R: Renewable mismatch penalty (carbon intensity)

This ensures consistency between Decision Engine and Predictive Engine.
"""

import os
import logging
import numpy as np
from typing import Dict, Tuple

logger = logging.getLogger(__name__)


class CostWeights:
    """
    Configuration for cost function weights.
    Matches Decision Engine weights.
    """
    
    def __init__(self):
        # Cost function weights
        self.energy = float(os.getenv("WEIGHT_ENERGY", "1.0"))
        self.wakeup = float(os.getenv("WEIGHT_WAKEUP", "1.0"))
        self.thermal = float(os.getenv("WEIGHT_THERMAL", "0.5"))
        self.renewable = float(os.getenv("WEIGHT_RENEWABLE", "0.5"))
        
        # Power estimation constants (watts)
        self.cpu_power_delta = float(os.getenv("CPU_POWER_DELTA_WATTS", "50.0"))
        self.mem_power_delta = float(os.getenv("MEM_POWER_DELTA_WATTS", "20.0"))
        self.static_power_per_node = float(os.getenv("STATIC_POWER_PER_NODE_WATTS", "100.0"))
        
        # Wake-up penalty constant (large value to discourage cold boots)
        self.wakeup_penalty = float(os.getenv("WAKEUP_PENALTY_VALUE", "1000.0"))
        
        # Thermal constants
        self.base_temp = float(os.getenv("BASE_TEMP_C", "20.0"))  # Optimal datacenter temp
        self.temp_power_coefficient = float(os.getenv("TEMP_POWER_COEFF", "0.05"))  # 5% power increase per °C
        
        # Carbon intensity constants
        self.base_carbon = float(os.getenv("BASE_CARBON_GCO2_KWH", "300.0"))  # Average grid mix
        self.carbon_penalty_factor = float(os.getenv("CARBON_PENALTY_FACTOR", "2.0"))
        
        logger.info(
            f"Cost weights initialized: energy={self.energy}, wakeup={self.wakeup}, "
            f"thermal={self.thermal}, renewable={self.renewable}"
        )


class MultiCostOptimizer:
    """
    Multi-objective cost optimizer using the same formula as Decision Engine.
    
    Evaluates:
    1. Energy cost (CPU + memory power consumption)
    2. Wake-up cost (penalty for powering on nodes)
    3. Thermal cost (cooling efficiency based on temperature)
    4. Renewable/Carbon cost (carbon intensity penalty)
    """
    
    def __init__(self, weights: CostWeights = None):
        self.weights = weights or CostWeights()
        
        # Normalization factors (to keep costs in 0-1 range)
        self.energy_norm = 500.0  # Max expected watts per node
        self.wakeup_norm = self.weights.wakeup_penalty
        self.thermal_norm = 100.0  # Max thermal penalty
        self.carbon_norm = 1000.0  # Max carbon intensity (gCO2/kWh)
        
        logger.info(
            f"Cost optimizer initialized with weights: "
            f"{{'energy': {self.weights.energy}, 'thermal': {self.weights.thermal}, "
            f"'carbon': {self.weights.renewable}, 'wakeup': {self.weights.wakeup}}}"
        )
    
    def calculate_energy_cost(
        self, 
        cpu_util: float, 
        mem_util: float,
        num_nodes: int
    ) -> float:
        """
        Calculate energy cost: E_cost = (static + dynamic) * num_nodes
        
        Dynamic power = CPU_power_delta * cpu_util + MEM_power_delta * mem_util
        Static power = base power per node (always on)
        
        Args:
            cpu_util: CPU utilization (0.0 to 1.0)
            mem_util: Memory utilization (0.0 to 1.0)
            num_nodes: Number of active nodes
        
        Returns:
            Energy cost in watts
        """
        # Dynamic power (load-dependent)
        cpu_power = self.weights.cpu_power_delta * cpu_util
        mem_power = self.weights.mem_power_delta * mem_util
        dynamic_power = cpu_power + mem_power
        
        # Static power (always consumed when node is on)
        static_power = self.weights.static_power_per_node
        
        # Total per node
        power_per_node = static_power + dynamic_power
        
        # Total cluster
        total_power = power_per_node * num_nodes
        
        return total_power
    
    def calculate_wakeup_cost(
        self, 
        current_nodes: int, 
        target_nodes: int
    ) -> float:
        """
        Calculate wake-up penalty: W_cost = wakeup_penalty * nodes_to_wake
        
        Only applies when scaling UP (powering on nodes).
        
        Args:
            current_nodes: Current number of active nodes
            target_nodes: Proposed number of nodes
        
        Returns:
            Wake-up cost
        """
        nodes_to_wake = max(0, target_nodes - current_nodes)
        return self.weights.wakeup_penalty * nodes_to_wake
    
    def calculate_thermal_cost(
        self,
        temperature: float,
        num_nodes: int
    ) -> float:
        """
        Calculate thermal cost: T_cost = cooling_factor * nodes * temp_delta
        
        Higher temperatures increase cooling costs (HVAC efficiency drops).
        
        Args:
            temperature: Current datacenter temperature (°C)
            num_nodes: Number of active nodes
        
        Returns:
            Thermal cost
        """
        # Temperature delta from optimal
        temp_delta = max(0, temperature - self.weights.base_temp)
        
        # Power increases with temperature (HVAC works harder)
        thermal_penalty = (
            self.weights.temp_power_coefficient * 
            temp_delta * 
            num_nodes * 
            100  # Base HVAC power per node
        )
        
        return thermal_penalty
    
    def calculate_renewable_cost(
        self,
        carbon_intensity: float,
        energy_cost: float
    ) -> float:
        """
        Calculate renewable/carbon cost: R = (carbon_intensity - base) * energy * factor
        
        Penalizes operations during high carbon intensity periods.
        
        Args:
            carbon_intensity: Grid carbon intensity (gCO2/kWh)
            energy_cost: Energy consumption in watts
        
        Returns:
            Carbon penalty
        """
        # Deviation from base carbon intensity
        carbon_delta = max(0, carbon_intensity - self.weights.base_carbon)
        
        # Convert watts to kW, multiply by carbon delta
        energy_kwh = energy_cost / 1000.0
        carbon_cost = (
            carbon_delta * 
            energy_kwh * 
            self.weights.carbon_penalty_factor
        )
        
        return carbon_cost
    
    def calculate_total_cost(
        self,
        cpu_util: float,
        mem_util: float,
        num_nodes: int,
        current_nodes: int,
        carbon_intensity: float,
        temperature: float
    ) -> Tuple[float, Dict[str, float]]:
        """
        Calculate total cost using Decision Engine formula:
        Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R
        
        Args:
            cpu_util: Predicted CPU utilization (0-1)
            mem_util: Predicted memory utilization (0-1)
            num_nodes: Number of nodes to evaluate
            current_nodes: Current number of active nodes
            carbon_intensity: Grid carbon intensity (gCO2/kWh)
            temperature: Datacenter temperature (°C)
        
        Returns:
            (total_cost, cost_breakdown_dict)
        """
        # Calculate each cost component
        energy_cost = self.calculate_energy_cost(cpu_util, mem_util, num_nodes)
        wakeup_cost = self.calculate_wakeup_cost(current_nodes, num_nodes)
        thermal_cost = self.calculate_thermal_cost(temperature, num_nodes)
        renewable_cost = self.calculate_renewable_cost(carbon_intensity, energy_cost)
        
        # Normalize costs (keep in 0-1 range)
        energy_norm = energy_cost / self.energy_norm
        wakeup_norm = wakeup_cost / self.wakeup_norm
        thermal_norm = thermal_cost / self.thermal_norm
        renewable_norm = renewable_cost / self.carbon_norm
        
        # Apply weights (Decision Engine formula)
        weighted_energy = self.weights.energy * energy_norm
        weighted_wakeup = self.weights.wakeup * wakeup_norm
        weighted_thermal = self.weights.thermal * thermal_norm
        weighted_renewable = self.weights.renewable * renewable_norm
        
        # Total cost
        total_cost = (
            weighted_energy + 
            weighted_wakeup + 
            weighted_thermal + 
            weighted_renewable
        )
        
        # Cost breakdown for debugging/logging
        breakdown = {
            'energy_cost': energy_norm,
            'wakeup_cost': wakeup_norm,
            'thermal_cost': thermal_norm,
            'carbon_cost': renewable_norm,
            'total_cost': total_cost,
            'energy_watts': energy_cost,
            'nodes_to_wake': max(0, num_nodes - current_nodes)
        }
        
        return total_cost, breakdown
    
    def optimize_node_count(
        self,
        predicted_load: float,
        carbon_intensity: float,
        predicted_temp: float,
        current_nodes: int,
        min_nodes: int = 1,
        max_nodes: int = 5,
        target_cpu_util: float = 0.70
    ) -> Tuple[int, str, Dict[str, float]]:
        """
        Find optimal number of nodes by evaluating cost function for each option.
        
        Uses Decision Engine cost formula to evaluate N ∈ [min_nodes, max_nodes].
        
        Args:
            predicted_load: Predicted total cluster load (CPU * nodes)
            carbon_intensity: Carbon intensity (gCO2/kWh)
            predicted_temp: Predicted datacenter temperature (°C)
            current_nodes: Current number of active nodes
            min_nodes: Minimum nodes to consider
            max_nodes: Maximum nodes to consider
            target_cpu_util: Target CPU utilization per node
        
        Returns:
            (optimal_nodes, action, cost_breakdown)
        """
        best_nodes = current_nodes
        best_cost = float('inf')
        best_breakdown = {}
        
        # Evaluate each possible node count
        for n in range(min_nodes, max_nodes + 1):
            # Calculate expected utilization with N nodes
            cpu_util = min(predicted_load / n, 1.0)
            mem_util = cpu_util * 0.85  # Assume memory tracks CPU
            
            # Calculate total cost using Decision Engine formula
            total_cost, breakdown = self.calculate_total_cost(
                cpu_util=cpu_util,
                mem_util=mem_util,
                num_nodes=n,
                current_nodes=current_nodes,
                carbon_intensity=carbon_intensity,
                temperature=predicted_temp
            )
            
            logger.debug(
                f"Evaluating {n} nodes: cost={total_cost:.3f}, "
                f"cpu_util={cpu_util:.1%}, breakdown={breakdown}"
            )
            
            # Track best option
            if total_cost < best_cost:
                best_cost = total_cost
                best_nodes = n
                best_breakdown = breakdown
        
        # Determine action
        if best_nodes > current_nodes:
            action = "scale_up"
        elif best_nodes < current_nodes:
            action = "scale_down"
        else:
            action = "maintain"
        
        logger.info(
            f"Optimal: {best_nodes} nodes (current: {current_nodes}, action: {action}), "
            f"cost: {best_cost:.3f}"
        )
        
        return best_nodes, action, best_breakdown
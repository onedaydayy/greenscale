import numpy as np
import logging
from typing import Dict, Tuple

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MultiCostOptimizer:
    """
    Multi-objective cost function integrating:
    - Energy efficiency
    - Thermal stability
    - Carbon intensity (renewable usage)
    - Wake-up overheads
    """
    
    def __init__(self, weights: Dict[str, float] = None):
        # Default weights (tunable)
        self.weights = weights or {
            'energy': 0.3,
            'thermal': 0.2,
            'carbon': 0.35,
            'wakeup': 0.15
        }
        
        # Normalize weights to sum to 1.0
        total = sum(self.weights.values())
        self.weights = {k: v/total for k, v in self.weights.items()}
        
        logger.info(f"Cost optimizer initialized with weights: {self.weights}")
    
    def calculate_energy_cost(self, num_nodes: int, avg_utilization: float) -> float:
        """
        Energy cost based on node count and utilization
        
        Args:
            num_nodes: Number of active nodes
            avg_utilization: Average CPU utilization (0.0-1.0)
        
        Returns:
            Energy cost (normalized 0-1)
        """
        # Base power per node (watts)
        IDLE_POWER = 50
        MAX_POWER = 150
        
        # Power = base + (max - base) * utilization
        power_per_node = IDLE_POWER + (MAX_POWER - IDLE_POWER) * avg_utilization
        total_power = num_nodes * power_per_node
        
        # Normalize to 0-1 range (assume max 5 nodes * 150W = 750W)
        normalized = total_power / 750.0
        return min(normalized, 1.0)
    
    def calculate_thermal_cost(self, num_nodes: int, predicted_temp: float) -> float:
        """
        Thermal cost based on HVAC load and temperature
        
        Args:
            num_nodes: Number of active nodes
            predicted_temp: Predicted ambient temperature (Celsius)
        
        Returns:
            Thermal cost (normalized 0-1)
        """
        # Optimal temperature range: 20-24°C
        OPTIMAL_TEMP = 22.0
        TEMP_THRESHOLD = 28.0
        
        # Temperature deviation cost
        temp_deviation = abs(predicted_temp - OPTIMAL_TEMP)
        temp_cost = min(temp_deviation / (TEMP_THRESHOLD - OPTIMAL_TEMP), 1.0)
        
        # Node density cost (more nodes = more heat)
        density_cost = num_nodes / 5.0  # Assume max 5 nodes
        
        # Combined thermal cost
        thermal_cost = 0.6 * temp_cost + 0.4 * density_cost
        return min(thermal_cost, 1.0)
    
    def calculate_carbon_cost(self, carbon_intensity: float, power_usage: float) -> float:
        """
        Carbon cost based on grid carbon intensity
        
        Args:
            carbon_intensity: gCO2/kWh (grid carbon intensity)
            power_usage: Current power usage in watts
        
        Returns:
            Carbon cost (normalized 0-1)
        """
        # Carbon intensity ranges:
        # Low: 0-200 gCO2/kWh (renewable-heavy)
        # Medium: 200-400 gCO2/kWh
        # High: 400+ gCO2/kWh (fossil-heavy)
        
        LOW_CARBON = 200
        HIGH_CARBON = 600
        
        # Normalize carbon intensity
        normalized_ci = (carbon_intensity - LOW_CARBON) / (HIGH_CARBON - LOW_CARBON)
        normalized_ci = max(0.0, min(normalized_ci, 1.0))
        
        # Scale by power usage (kW)
        power_kw = power_usage / 1000.0
        
        # Carbon emissions (kg CO2)
        emissions = (carbon_intensity * power_kw) / 1000.0
        
        # Normalize (assume max 1kg CO2)
        carbon_cost = min(emissions / 1.0, 1.0)
        
        return carbon_cost
    
    def calculate_wakeup_cost(self, nodes_to_wake: int) -> float:
        """
        Wake-up overhead cost for powering on nodes
        
        Args:
            nodes_to_wake: Number of nodes to power on
        
        Returns:
            Wake-up cost (normalized 0-1)
        """
        # Boot time per node (seconds)
        BOOT_TIME = 30
        
        # Energy consumed during boot (Wh)
        BOOT_ENERGY = 100  # Watts * seconds / 3600
        
        # Time cost (delay in service)
        time_cost = (nodes_to_wake * BOOT_TIME) / 150.0  # Max 5 nodes * 30s
        
        # Energy cost during boot
        energy_cost = (nodes_to_wake * BOOT_ENERGY) / 500.0  # Max 5 nodes
        
        # Combined wake-up cost
        wakeup_cost = 0.7 * time_cost + 0.3 * energy_cost
        return min(wakeup_cost, 1.0)
    
    def calculate_total_cost(
        self,
        num_nodes: int,
        avg_utilization: float,
        carbon_intensity: float = 300.0,
        predicted_temp: float = 22.0,
        nodes_to_wake: int = 0
    ) -> Tuple[float, Dict[str, float]]:
        """
        Calculate total weighted cost
        
        Returns:
            (total_cost, cost_breakdown)
        """
        energy_cost = self.calculate_energy_cost(num_nodes, avg_utilization)
        thermal_cost = self.calculate_thermal_cost(num_nodes, predicted_temp)
        
        # Calculate power for carbon cost
        power = 50 + (150 - 50) * avg_utilization
        total_power = num_nodes * power
        carbon_cost = self.calculate_carbon_cost(carbon_intensity, total_power)
        
        wakeup_cost = self.calculate_wakeup_cost(nodes_to_wake)
        
        # Weighted total cost
        total_cost = (
            self.weights['energy'] * energy_cost +
            self.weights['thermal'] * thermal_cost +
            self.weights['carbon'] * carbon_cost +
            self.weights['wakeup'] * wakeup_cost
        )
        
        breakdown = {
            'energy_cost': energy_cost,
            'thermal_cost': thermal_cost,
            'carbon_cost': carbon_cost,
            'wakeup_cost': wakeup_cost,
            'total_cost': total_cost
        }
        
        return total_cost, breakdown
    
    def optimize_node_count(
        self,
        predicted_load: float,
        carbon_intensity: float = 300.0,
        predicted_temp: float = 22.0,
        current_nodes: int = 3
    ) -> Tuple[int, str, Dict[str, float]]:
        """
        Find optimal node count based on predicted load and cost function
        
        Returns:
            (optimal_nodes, action, cost_breakdown)
        """
        # Calculate required nodes based on load
        # Assume each node can handle 0.8 utilization optimally
        min_nodes = max(1, int(np.ceil(predicted_load / 0.8)))
        max_nodes = min(5, min_nodes + 2)  # Allow up to 2 extra nodes
        
        best_cost = float('inf')
        best_nodes = current_nodes
        best_breakdown = {}
        
        for nodes in range(min_nodes, max_nodes + 1):
            utilization = predicted_load / nodes
            nodes_to_wake = max(0, nodes - current_nodes)
            
            cost, breakdown = self.calculate_total_cost(
                num_nodes=nodes,
                avg_utilization=utilization,
                carbon_intensity=carbon_intensity,
                predicted_temp=predicted_temp,
                nodes_to_wake=nodes_to_wake
            )
            
            if cost < best_cost:
                best_cost = cost
                best_nodes = nodes
                best_breakdown = breakdown
        
        # Determine action
        if best_nodes > current_nodes:
            action = "scale_up"
        elif best_nodes < current_nodes:
            action = "scale_down"
        else:
            action = "maintain"
        
        logger.info(f"Optimal nodes: {best_nodes}, Action: {action}, Cost: {best_cost:.3f}")
        
        return best_nodes, action, best_breakdown


if __name__ == '__main__':
    # Test the cost model
    optimizer = MultiCostOptimizer()
    
    # Test scenario 1: High load, low carbon
    nodes, action, breakdown = optimizer.optimize_node_count(
        predicted_load=2.5,  # High load
        carbon_intensity=150,  # Low carbon (renewable)
        predicted_temp=22.0,
        current_nodes=3
    )
    print(f"Scenario 1: {action} to {nodes} nodes")
    print(f"Cost breakdown: {breakdown}\n")
    
    # Test scenario 2: Low load, high carbon
    nodes, action, breakdown = optimizer.optimize_node_count(
        predicted_load=0.5,  # Low load
        carbon_intensity=500,  # High carbon (fossil)
        predicted_temp=25.0,
        current_nodes=3
    )
    print(f"Scenario 2: {action} to {nodes} nodes")
    print(f"Cost breakdown: {breakdown}")
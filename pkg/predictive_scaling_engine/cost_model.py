"""
Multi-Cost Optimizer for Predictive Scaling Engine

Decision strategy (deterministic, safety-first):
  1. Compute predicted per-node load from predicted_total_load and current_nodes.
  2. If per-node load > MAX_UTILIZATION => SCALE UP:
       compute required nodes = ceil(total_load / TARGET_UTILIZATION)
  3. If per-node load < MIN_UTILIZATION => SCALE DOWN:
       compute minimal nodes = max(min_nodes, ceil(total_load / TARGET_UTILIZATION))
  4. Otherwise => MAINTAIN (recommended = current_nodes)
  5. Compute cost breakdown for the recommended node count (for logging/metrics)
This ensures predictable, explainable recommendations and avoids pathological
behavior where normalized cost pushes to 1 node regardless of utilization.
"""
import os
import logging
import math
from typing import Dict, Tuple

logger = logging.getLogger(__name__)


class CostWeights:
    def __init__(self):
        # cost weights
        self.energy = float(os.getenv("WEIGHT_ENERGY", "1.0"))
        self.wakeup = float(os.getenv("WEIGHT_WAKEUP", "1.0"))
        self.thermal = float(os.getenv("WEIGHT_THERMAL", "0.5"))
        self.renewable = float(os.getenv("WEIGHT_RENEWABLE", "0.5"))

        # power estimation (watts)
        self.cpu_power_delta = float(os.getenv("CPU_POWER_DELTA_WATTS", "50.0"))
        self.mem_power_delta = float(os.getenv("MEM_POWER_DELTA_WATTS", "20.0"))
        self.static_power_per_node = float(os.getenv("STATIC_POWER_PER_NODE_WATTS", "100.0"))

        # wakeup penalty (raw)
        self.wakeup_penalty = float(os.getenv("WAKEUP_PENALTY_VALUE", "1000.0"))

        # thermal
        self.base_temp = float(os.getenv("BASE_TEMP_C", "20.0"))
        self.temp_power_coefficient = float(os.getenv("TEMP_POWER_COEFF", "0.05"))

        # carbon
        self.base_carbon = float(os.getenv("BASE_CARBON_GCO2_KWH", "300.0"))
        self.carbon_penalty_factor = float(os.getenv("CARBON_PENALTY_FACTOR", "2.0"))

        logger.info(
            f"CostWeights: energy={self.energy}, wakeup={self.wakeup}, "
            f"thermal={self.thermal}, renewable={self.renewable}"
        )


class MultiCostOptimizer:
    def __init__(self, weights: CostWeights = None):
        self.weights = weights or CostWeights()

        # normalization constants
        self.energy_norm = float(os.getenv("ENERGY_NORM_WATTS", "500.0"))
        self.wakeup_norm = float(os.getenv("WAKEUP_NORM", str(self.weights.wakeup_penalty)))
        self.thermal_norm = float(os.getenv("THERMAL_NORM", "100.0"))
        self.carbon_norm = float(os.getenv("CARBON_NORM", "1000.0"))

        logger.info("MultiCostOptimizer initialized")

    def calculate_energy_cost(self, cpu_util: float, mem_util: float, num_nodes: int) -> float:
        cpu_power = self.weights.cpu_power_delta * cpu_util
        mem_power = self.weights.mem_power_delta * mem_util
        dynamic = cpu_power + mem_power
        static = self.weights.static_power_per_node
        per_node = static + dynamic
        total = per_node * num_nodes
        return total

    def calculate_wakeup_cost(self, current_nodes: int, target_nodes: int) -> float:
        nodes_to_wake = max(0, target_nodes - current_nodes)
        return self.weights.wakeup_penalty * nodes_to_wake

    def calculate_thermal_cost(self, temperature: float, num_nodes: int) -> float:
        temp_delta = max(0.0, temperature - self.weights.base_temp)
        thermal_penalty = self.weights.temp_power_coefficient * temp_delta * num_nodes * 100.0
        return thermal_penalty

    def calculate_renewable_cost(self, carbon_intensity: float, energy_watts: float) -> float:
        carbon_delta = max(0.0, carbon_intensity - self.weights.base_carbon)
        energy_kwh = energy_watts / 1000.0
        return carbon_delta * energy_kwh * self.weights.carbon_penalty_factor

    def calculate_total_cost(
        self,
        cpu_util: float,
        mem_util: float,
        num_nodes: int,
        current_nodes: int,
        carbon_intensity: float,
        temperature: float
    ) -> Tuple[float, Dict[str, float]]:
        # raw components
        energy_watts = self.calculate_energy_cost(cpu_util, mem_util, num_nodes)
        wakeup_raw = self.calculate_wakeup_cost(current_nodes, num_nodes)
        thermal_raw = self.calculate_thermal_cost(temperature, num_nodes)
        carbon_raw = self.calculate_renewable_cost(carbon_intensity, energy_watts)

        # normalize (avoid divide-by-zero)
        energy_norm = energy_watts / max(1.0, self.energy_norm)
        wakeup_norm = wakeup_raw / max(1.0, self.wakeup_norm)
        thermal_norm = thermal_raw / max(1.0, self.thermal_norm)
        carbon_norm = carbon_raw / max(1.0, self.carbon_norm)

        weighted_energy = self.weights.energy * energy_norm
        weighted_wakeup = self.weights.wakeup * wakeup_norm
        weighted_thermal = self.weights.thermal * thermal_norm
        weighted_carbon = self.weights.renewable * carbon_norm

        total_cost = weighted_energy + weighted_wakeup + weighted_thermal + weighted_carbon

        # Keep legacy normalized keys for callers and add raw values
        breakdown = {
            'energy_cost': energy_norm,
            'wakeup_cost': wakeup_norm,
            'thermal_cost': thermal_norm,
            'carbon_cost': carbon_norm,
            'energy_watts': energy_watts,
            'wakeup_raw': wakeup_raw,
            'thermal_raw': thermal_raw,
            'carbon_raw': carbon_raw,
            'total_cost': total_cost,
            'nodes_evaluated': num_nodes,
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
        target_cpu_util: float = 0.75
    ) -> Tuple[int, str, Dict[str, float]]:
        """
        Deterministic, threshold-first optimizer (safety-first).
        expected predicted_load = cpu_pred * current_nodes (TOTAL cluster CPU units)
        """

        # Sanity / bounds
        min_nodes = max(1, int(min_nodes))
        max_nodes = max(min_nodes, int(max_nodes))
        current_nodes = max(min_nodes, int(current_nodes))

        TARGET_UTIL = float(target_cpu_util)
        MAX_UTIL = float(os.getenv("MAX_UTILIZATION", "0.85"))
        MIN_UTIL = float(os.getenv("MIN_UTILIZATION", "0.30"))

        # Compute predicted per-node CPU (what each node would see if no node count change)
        predicted_per_node = predicted_load / max(1.0, current_nodes)

        logger.debug(
            "optimize_node_count: total_load=%.4f, per_node=%.2f, current_nodes=%d",
            predicted_load, predicted_per_node, current_nodes
        )

        # 1) Threshold-first deterministic decision
        if predicted_per_node > MAX_UTIL:
            # Need more nodes to achieve target per-node utilisation
            required_nodes = int(math.ceil(predicted_load / TARGET_UTIL))
            recommended = min(max(required_nodes, current_nodes + 1), max_nodes)
            action = "scale_up"
            logger.info("DECISION scale_up: per_node %.2f > max %.2f -> required=%d -> recommend=%d",
                        predicted_per_node, MAX_UTIL, required_nodes, recommended)

        elif predicted_per_node < MIN_UTIL and current_nodes > min_nodes:
            # Can consolidate
            required_nodes = max(min_nodes, int(math.ceil(predicted_load / TARGET_UTIL)))
            # Recommend minimal nodes supporting the predicted load (conservative)
            recommended = max(min_nodes, min(required_nodes, current_nodes - 1))
            action = "scale_down"
            logger.info("DECISION scale_down: per_node %.2f < min %.2f -> required=%d -> recommend=%d",
                        predicted_per_node, MIN_UTIL, required_nodes, recommended)

        else:
            # Load within acceptable range -> maintain
            recommended = current_nodes
            action = "maintain"
            logger.info("DECISION maintain: per_node %.2f within [%.2f, %.2f]",
                        predicted_per_node, MIN_UTIL, MAX_UTIL)

        # Clamp final recommendation
        recommended = max(min_nodes, min(max_nodes, int(recommended)))

        # Compute cost breakdown for observability using recommended nodes
        cpu_util = min(predicted_load / max(1.0, recommended), 1.0)
        mem_util = cpu_util * 0.85
        total_cost, breakdown = self.calculate_total_cost(
            cpu_util=cpu_util,
            mem_util=mem_util,
            num_nodes=recommended,
            current_nodes=current_nodes,
            carbon_intensity=carbon_intensity,
            temperature=predicted_temp
        )

        # Attach recommended metadata
        breakdown.update({
            'recommended_nodes': recommended,
            'decision_action': action,
            'predicted_per_node': predicted_per_node
        })

        logger.info("Final recommendation: %s -> %d nodes (cost=%.4f)", action, recommended, total_cost)
        return recommended, action, breakdown
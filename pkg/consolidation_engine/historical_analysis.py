# Historical Analysis and Trend Detection Module
# Analyzes past consolidation events to improve future decisions

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from collections import defaultdict
import os
import tempfile

HISTORY_FILE = os.getenv("HISTORY_FILE", os.path.join(tempfile.gettempdir(), "consolidation_history.json"))

class HistoricalAnalyzer:
    """Analyzes historical consolidation data for patterns and trends."""
    
    def __init__(self):
        self.history = []
        self.load_history()
    
    def load_history(self) -> None:
        """Load historical data from file."""
        try:
            if os.path.exists(HISTORY_FILE):
                with open(HISTORY_FILE, "r") as f:
                    for line in f:
                        try:
                            event = json.loads(line.strip())
                            event['timestamp'] = datetime.fromisoformat(event['timestamp'])
                            self.history.append(event)
                        except:
                            continue
                logging.info(f"Loaded {len(self.history)} historical events")
        except Exception as e:
            logging.warning(f"Failed to load history: {e}")
    
    def add_event(self, event: Dict) -> None:
        """Add a new consolidation event to history."""
        self.history.append(event)
        # Keep only last 30 days
        cutoff = datetime.now() - timedelta(days=30)
        self.history = [e for e in self.history if e.get('timestamp', datetime.now()) > cutoff]
    
    def get_success_rate(self, time_window_hours: int = 24) -> float:
        """Calculate consolidation success rate over time window."""
        cutoff = datetime.now() - timedelta(hours=time_window_hours)
        recent_events = [e for e in self.history if e.get('timestamp', datetime.now()) > cutoff]
        
        if not recent_events:
            return 1.0  # Assume 100% if no data
        
        successful = sum(1 for e in recent_events if e.get('success', False))
        return successful / len(recent_events)
    
    def get_peak_hours(self) -> List[int]:
        """Identify peak consolidation hours (0-23)."""
        hour_counts = defaultdict(int)
        
        for event in self.history:
            if 'timestamp' in event:
                hour = event['timestamp'].hour
                hour_counts[hour] += 1
        
        if not hour_counts:
            return []
        
        # Find hours with above-average activity
        avg_count = sum(hour_counts.values()) / 24
        peak_hours = [h for h, count in hour_counts.items() if count > avg_count]
        
        return sorted(peak_hours)
    
    def get_carbon_intensity_trend(self) -> str:
        """Analyze carbon intensity trend: increasing, decreasing, or stable."""
        if len(self.history) < 10:
            return "insufficient_data"
        
        # Get last 10 events with carbon data
        carbon_events = [e for e in self.history if 'carbon_intensity' in e][-10:]
        
        if len(carbon_events) < 2:
            return "insufficient_data"
        
        # Calculate trend
        first_half_avg = sum(e['carbon_intensity'] for e in carbon_events[:5]) / 5
        second_half_avg = sum(e['carbon_intensity'] for e in carbon_events[5:]) / 5
        
        diff_percent = (second_half_avg - first_half_avg) / first_half_avg * 100
        
        if diff_percent > 10:
            return "increasing"
        elif diff_percent < -10:
            return "decreasing"
        else:
            return "stable"
    
    def get_node_consolidation_frequency(self) -> Dict[str, int]:
        """Get frequency of each node being consolidated."""
        node_freq = defaultdict(int)
        
        for event in self.history:
            for node in event.get('source_nodes', []):
                node_freq[node] += 1
        
        return dict(node_freq)
    
    def predict_next_consolidation(self) -> Optional[datetime]:
        """Predict when next consolidation might be needed based on patterns."""
        if len(self.history) < 5:
            return None
        
        # Calculate average interval between consolidations
        sorted_events = sorted(self.history, key=lambda x: x.get('timestamp', datetime.now()))
        
        intervals = []
        for i in range(1, len(sorted_events)):
            interval = (sorted_events[i]['timestamp'] - sorted_events[i-1]['timestamp']).total_seconds()
            intervals.append(interval)
        
        if not intervals:
            return None
        
        avg_interval_seconds = sum(intervals) / len(intervals)
        last_event_time = sorted_events[-1]['timestamp']
        
        return last_event_time + timedelta(seconds=avg_interval_seconds)
    
    def get_mode_distribution(self) -> Dict[str, float]:
        """Get distribution of normal vs aggressive mode usage."""
        mode_counts = defaultdict(int)
        
        for event in self.history:
            mode = event.get('mode', 'normal')
            mode_counts[mode] += 1
        
        total = sum(mode_counts.values())
        if total == 0:
            return {"normal": 0.5, "aggressive": 0.5}
        
        return {mode: count/total for mode, count in mode_counts.items()}
    
    def get_energy_savings_summary(self) -> Dict[str, float]:
        """Calculate total energy savings from historical data."""
        total_nodes_consolidated = 0
        total_events = 0
        
        for event in self.history:
            if event.get('success', False):
                total_nodes_consolidated += len(event.get('source_nodes', []))
                total_events += 1
        
        # Estimate savings
        node_power_watts = 400  # Average server power
        hours_in_history = len(self.history) * 5 / 60  # Assuming 5-minute intervals
        
        energy_saved_kwh = (node_power_watts * total_nodes_consolidated * hours_in_history) / 1000
        cost_saved = energy_saved_kwh * 0.12  # $0.12 per kWh
        carbon_saved_kg = energy_saved_kwh * 0.25  # 250g CO2 per kWh
        
        return {
            "total_consolidations": total_events,
            "total_nodes_powered_down": total_nodes_consolidated,
            "energy_saved_kwh": energy_saved_kwh,
            "cost_saved_usd": cost_saved,
            "carbon_saved_kg": carbon_saved_kg
        }
    
    def get_recommendations(self) -> List[str]:
        """Generate recommendations based on historical analysis."""
        recommendations = []
        
        # Success rate check
        success_rate = self.get_success_rate()
        if success_rate < 0.8:
            recommendations.append(f"⚠️ Low success rate ({success_rate:.0%}) - Review consolidation parameters")
        
        # Carbon trend
        carbon_trend = self.get_carbon_intensity_trend()
        if carbon_trend == "increasing":
            recommendations.append("📈 Carbon intensity trending up - Consider more aggressive consolidation")
        elif carbon_trend == "decreasing":
            recommendations.append("📉 Carbon intensity trending down - Normal consolidation sufficient")
        
        # Peak hours
        peak_hours = self.get_peak_hours()
        if peak_hours:
            recommendations.append(f"⏰ Peak activity hours: {peak_hours} - Schedule accordingly")
        
        # Node frequency
        node_freq = self.get_node_consolidation_frequency()
        if node_freq:
            most_consolidated = max(node_freq, key=node_freq.get)
            recommendations.append(f"🎯 Most frequently consolidated: {most_consolidated} ({node_freq[most_consolidated]} times)")
        
        # Mode distribution
        mode_dist = self.get_mode_distribution()
        if mode_dist.get("aggressive", 0) > 0.7:
            recommendations.append("🔥 Aggressive mode used 70%+ - Consider infrastructure cooling improvements")
        
        # Energy savings
        savings = self.get_energy_savings_summary()
        if savings["energy_saved_kwh"] > 0:
            recommendations.append(
                f"💰 Total savings: {savings['energy_saved_kwh']:.1f} kWh, "
                f"${savings['cost_saved_usd']:.2f}, {savings['carbon_saved_kg']:.1f} kg CO2"
            )
        
        # Next prediction
        next_time = self.predict_next_consolidation()
        if next_time:
            time_until = (next_time - datetime.now()).total_seconds() / 60
            if time_until > 0:
                recommendations.append(f"🔮 Next consolidation predicted in {time_until:.0f} minutes")
        
        return recommendations


# Singleton instance
_analyzer = None

def get_analyzer() -> HistoricalAnalyzer:
    """Get or create the historical analyzer instance."""
    global _analyzer
    if _analyzer is None:
        _analyzer = HistoricalAnalyzer()
    return _analyzer

def record_consolidation_event(
    source_nodes: List[str],
    target_nodes: List[str],
    success: bool,
    carbon_intensity: float,
    temperature: float,
    mode: str
) -> None:
    """Record a consolidation event for historical analysis."""
    analyzer = get_analyzer()
    
    event = {
        "timestamp": datetime.now(),
        "source_nodes": source_nodes,
        "target_nodes": target_nodes,
        "success": success,
        "carbon_intensity": carbon_intensity,
        "temperature": temperature,
        "mode": mode
    }
    
    analyzer.add_event(event)
    
    # Also append to file
    try:
        with open(HISTORY_FILE, "a") as f:
            event_copy = event.copy()
            event_copy["timestamp"] = event_copy["timestamp"].isoformat()
            f.write(json.dumps(event_copy) + "\n")
    except Exception as e:
        logging.warning(f"Failed to write history: {e}")

def get_historical_insights() -> Dict:
    """Get comprehensive historical insights."""
    analyzer = get_analyzer()
    
    return {
        "success_rate": analyzer.get_success_rate(),
        "carbon_trend": analyzer.get_carbon_intensity_trend(),
        "peak_hours": analyzer.get_peak_hours(),
        "mode_distribution": analyzer.get_mode_distribution(),
        "energy_savings": analyzer.get_energy_savings_summary(),
        "recommendations": analyzer.get_recommendations()
    }

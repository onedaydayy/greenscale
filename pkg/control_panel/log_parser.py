"""Log parser for extracting decision and consolidation events from pod logs."""
import re
import logging
from typing import List, Dict
from datetime import datetime

logger = logging.getLogger(__name__)

# Regex patterns for log parsing
DECISION_PATTERN = r"\[([^\]]+)\].*Selected node: (\S+).*pod[:/](\S+)"
DECISION_DETAILS_PATTERN = r"cost-optimal.*carbon[=:]?\s*([\d.]+).*temp[=:]?\s*([\d.]+)"
CONSOLIDATION_PATTERN = r"\[([^\]]+)\].*(Migrat|Consolidat|Evacuat).*"


class LogParser:
    """Parser for GreenScale service logs."""

    def __init__(self, k8s_client):
        """Initialize log parser.

        Args:
            k8s_client: KubernetesClient instance
        """
        self.k8s_client = k8s_client

    def parse_decision_logs(self, limit: int = 20) -> List[Dict]:
        """Parse decision engine logs to extract placement decisions.

        Looks for log lines like:
        "Decision engine selected: k3s-agent1" (from greenscale-controller)

        Args:
            limit: Maximum number of decisions to return

        Returns:
            List of decision log entries
        """
        decisions = []

        try:
            # Get logs from greenscale-controller pods (where scheduling decisions are logged)
            logs = self.k8s_client.read_pod_logs(
                "app=greenscale-controller", tail_lines=500
            )

            if not logs:
                logger.warning("[LogParser] No greenscale-controller logs found")
                return []

            # Split into lines and parse
            lines = logs.split("\n")

            for i, line in enumerate(lines):
                # Look for "Decision engine selected" pattern (from controller logs)
                if "Decision engine selected:" in line or "selected:" in line.lower():
                    # Check if next line has "Reason:" for detailed info
                    next_line = lines[i + 1] if i + 1 < len(lines) else ""
                    decision = self._parse_decision_line(line, next_line)
                    if decision:
                        decisions.append(decision)

            # Sort by timestamp (most recent first) and limit
            decisions.sort(key=lambda x: x["timestamp"], reverse=True)
            return decisions[:limit]

        except Exception as e:
            logger.error(f"[LogParser] Failed to parse decision logs: {e}")
            return []

    def _parse_decision_line(self, line: str, reason_line: str = "") -> Dict:
        """Parse a single decision log line.

        Args:
            line: Log line with "Decision engine selected"
            reason_line: Optional next line with "Reason:" details

        Returns:
            Decision dict or None if parsing fails
        """
        try:
            # Extract timestamp (usually at start of line)
            timestamp_match = re.search(r"\[([^\]]+)\]", line)
            timestamp = timestamp_match.group(1) if timestamp_match else "unknown"

            # Extract node name (from "Decision engine selected: k3s-agent1" format)
            node_match = re.search(r"(?:Decision engine selected|Selected node):\s*(\S+)", line, re.IGNORECASE)
            if not node_match:
                return None
            selected_node = node_match.group(1)

            # Extract pod name from [namespace/pod_name] pattern at start
            pod_match = re.search(r"\[([^\]]+/[^\]]+)\]", line)
            pod_name = pod_match.group(1) if pod_match else "unknown"

            # Extract reason/details - combine both lines for parsing
            reason = "placement decision"
            details = ""
            combined = line + " " + reason_line

            if "cost-optimal" in combined.lower():
                reason = "cost-optimal"

            if "low carbon" in combined.lower() or "carbon" in combined.lower():
                carbon_match = re.search(r"carbon[=:]?\s*([\d.]+)", combined, re.IGNORECASE)
                if carbon_match:
                    details += f"carbon: {carbon_match.group(1)}gCO2/kWh "

            if "temp" in combined.lower() or "thermal" in combined.lower():
                temp_match = re.search(r"temp[=:]?\s*([\d.]+)", combined, re.IGNORECASE)
                if temp_match:
                    details += f"temp: {temp_match.group(1)}°C "

            if "zone" in combined.lower():
                zone_match = re.search(r"zone[=:]?\s*(\S+)", combined, re.IGNORECASE)
                if zone_match:
                    details += f"zone: {zone_match.group(1)}"

            if "state=" in combined.lower():
                state_match = re.search(r"state[=:]?\s*(\S+)", combined, re.IGNORECASE)
                if state_match:
                    details += f" state: {state_match.group(1)}"

            return {
                "timestamp": timestamp,
                "pod_name": pod_name,
                "selected_node": selected_node,
                "reason": reason,
                "details": details.strip() if details else None,
            }

        except Exception as e:
            logger.debug(f"[LogParser] Failed to parse decision line: {e}")
            return None

    def parse_consolidation_logs(self, limit: int = 10) -> List[Dict]:
        """Parse consolidation engine logs to extract consolidation events.

        Looks for log lines like:
        "Migrating pods from k3s-client-1 to k3s-agent1"
        "Consolidation triggered: low utilization on k3s-client-1"

        Args:
            limit: Maximum number of events to return

        Returns:
            List of consolidation event dicts
        """
        events = []

        try:
            # Get logs from consolidation-engine pods
            logs = self.k8s_client.read_pod_logs(
                "app=consolidation-engine", tail_lines=500
            )

            if not logs:
                logger.warning("[LogParser] No consolidation engine logs found")
                return []

            # Split into lines and parse
            lines = logs.split("\n")

            for line in lines:
                # Filter out noisy startup/initialization logs
                if any(
                    noise in line.lower()
                    for noise in [
                        "starting consolidation",
                        "metrics server on",
                        "initialized:",
                        "listening on port",
                        "running periodic",
                        "started periodic",
                        "using in-cluster",
                        "k8s api:",
                        "total nodes found",
                        "found 0 total pods",
                    ]
                ):
                    continue

                # Look for consolidation-related keywords
                if any(
                    keyword in line.lower()
                    for keyword in [
                        "migrat",
                        "consolidation opportunity",
                        "consolidation complete",
                        "evacuat",
                        "powered off",
                        "powered on",
                        "high carbon",
                        "aggressive consolidation",
                    ]
                ):
                    event = self._parse_consolidation_line(line)
                    if event:
                        events.append(event)

            # Sort by timestamp (most recent first) and limit
            events.sort(key=lambda x: x["timestamp"], reverse=True)
            return events[:limit]

        except Exception as e:
            logger.error(f"[LogParser] Failed to parse consolidation logs: {e}")
            return []

    def _parse_consolidation_line(self, line: str) -> Dict:
        """Parse a single consolidation log line.

        Log format: "YYYY-MM-DD HH:MM:SS,mmm - root - INFO - message"

        Args:
            line: Log line string

        Returns:
            Event dict or None if parsing fails
        """
        try:
            # Extract timestamp from Python logging format: "YYYY-MM-DD HH:MM:SS,mmm"
            timestamp_match = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", line)
            if timestamp_match:
                # Convert to more readable format (remove microseconds)
                timestamp = timestamp_match.group(1)
            else:
                timestamp = "unknown"

            # Extract clean message (after "INFO - " or "ERROR - ")
            message_match = re.search(r"(?:INFO|ERROR|WARNING)\s*-\s*(.+)", line)
            if not message_match:
                return None

            details = message_match.group(1).strip()

            # Determine action type based on message content
            action = "consolidation event"
            if "consolidation complete" in details.lower():
                action = "consolidation complete"
            elif "consolidation opportunity" in details.lower():
                action = "opportunity detected"
            elif "migrating pods from" in details.lower():
                action = "migration started"
            elif "migration summary" in details.lower():
                action = "migration summary"
            elif "evacuat" in details.lower():
                action = "evacuation"
            elif "powered off" in details.lower():
                action = "powered off"
            elif "powered on" in details.lower():
                action = "powered on"
            elif "high carbon" in details.lower() or "aggressive consolidation" in details.lower():
                action = "aggressive mode"
            elif "cooldown" in details.lower():
                action = "cooldown"

            # Extract pod/node counts
            pods_moved = None

            # Look for "N pods migrated" pattern (from "Consolidation complete" lines)
            pods_migrated_match = re.search(r"(\d+)\s+pods?\s+migrated", details, re.IGNORECASE)
            if pods_migrated_match:
                pods_moved = int(pods_migrated_match.group(1))

            # Look for "N migrated" pattern (from "Migration summary" lines)
            elif "migration summary" in details.lower():
                migrated_match = re.search(r"(\d+)\s+migrated", details)
                if migrated_match:
                    pods_moved = int(migrated_match.group(1))

            nodes_affected = None
            # Look for "N/N nodes powered down" or "N nodes" pattern
            nodes_match = re.search(r"(\d+)/\d+\s+nodes?\s+powered", details, re.IGNORECASE)
            if nodes_match:
                nodes_affected = int(nodes_match.group(1))
            else:
                nodes_match = re.search(r"(\d+)\s+nodes?(?:\s+powered|\s+affected)", details, re.IGNORECASE)
                if nodes_match:
                    nodes_affected = int(nodes_match.group(1))

            return {
                "timestamp": timestamp,
                "action": action,
                "details": details[:200],  # Limit details length
                "nodes_affected": nodes_affected,
                "pods_moved": pods_moved,
            }

        except Exception as e:
            logger.debug(f"[LogParser] Failed to parse consolidation line: {e}")
            return None

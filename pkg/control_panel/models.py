"""Pydantic models for Control Panel API."""
from typing import Optional, List
from pydantic import BaseModel, Field


class NodeStatusResponse(BaseModel):
    """Node status information."""

    node_name: str = Field(..., description="Node name")
    cpu_cores: int = Field(..., description="Total CPU cores")
    cpu_used: float = Field(..., description="CPU cores used")
    memory_total_gb: float = Field(..., description="Total memory in GB")
    memory_used_gb: float = Field(..., description="Memory used in GB")
    pod_count: int = Field(..., description="Number of pods on node")
    status: str = Field(..., description="Node status (Ready/NotReady)")
    zone: Optional[str] = Field(None, description="HVAC zone assignment")
    is_tainted: bool = Field(False, description="Whether node has NoSchedule/NoExecute taints")
    taint_info: List[str] = Field(default_factory=list, description="List of active taints")


class DecisionLogEntry(BaseModel):
    """Decision engine log entry."""

    timestamp: str = Field(..., description="Decision timestamp")
    pod_name: str = Field(..., description="Pod name")
    selected_node: str = Field(..., description="Selected node")
    reason: str = Field(..., description="Decision reason (carbon/temp/zone)")
    details: Optional[str] = Field(None, description="Additional details")


class ConsolidationEvent(BaseModel):
    """Consolidation engine event."""

    timestamp: str = Field(..., description="Event timestamp")
    action: str = Field(..., description="Consolidation action")
    details: str = Field(..., description="Event details")
    nodes_affected: Optional[int] = Field(None, description="Number of nodes affected")
    pods_moved: Optional[int] = Field(None, description="Number of pods moved")


class StressTestRequest(BaseModel):
    """Request model for starting a stress test."""

    intensity: str = Field(..., description="Stress intensity (light/medium/heavy)")
    duration_seconds: int = Field(
        300, description="Duration in seconds", ge=1, le=3600
    )
    target_node: str = Field(..., description="Target node name")


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(..., description="Service health status")
    kubernetes: str = Field(..., description="Kubernetes connectivity status")
    error: Optional[str] = Field(None, description="Error message if unhealthy")


class PodInfo(BaseModel):
    """Pod information."""

    pod_name: str = Field(..., description="Pod name")
    namespace: str = Field(..., description="Pod namespace")
    node_name: Optional[str] = Field(None, description="Node where pod is running")
    status: str = Field(..., description="Pod status (Running/Pending/Failed/etc)")
    labels: dict = Field(default_factory=dict, description="Pod labels")
    cpu_request: Optional[str] = Field(None, description="CPU request (e.g., '100m', '1')")
    memory_request: Optional[str] = Field(None, description="Memory request (e.g., '128Mi', '1Gi')")
    managed: Optional[str] = Field(None, description="Whether pod is managed by controller (e.g., 'Yes (Deployment)', 'No')")
    deployment_name: Optional[str] = Field(None, description="Parent deployment name if managed")


class NodeWithPods(BaseModel):
    """Node information with running pods."""

    node_name: str = Field(..., description="Node name")
    status: str = Field(..., description="Node status")
    cpu_cores: int = Field(..., description="Total CPU cores")
    memory_total_gb: float = Field(..., description="Total memory in GB")
    pods: List[PodInfo] = Field(default_factory=list, description="Pods running on this node")


class CustomerWorkloadRequest(BaseModel):
    """Request to deploy a customer workload."""

    workload_name: Optional[str] = Field(None, description="Workload name (auto-generated if not provided)")
    target_node: Optional[str] = Field(None, description="Target node (optional)")
    cpu_request: str = Field("100m", description="CPU request (e.g., 100m, 1)")
    memory_request: str = Field("128Mi", description="Memory request (e.g., 128Mi, 1Gi)")


class CustomerWorkloadResponse(BaseModel):
    """Response after deploying a customer workload."""

    pod_name: str = Field(..., description="Deployed pod name")
    namespace: str = Field(..., description="Namespace")
    status: str = Field(..., description="Deployment status")
    message: str = Field(..., description="Status message")


class StressJobInfo(BaseModel):
    """Stress test job information."""

    job_id: str = Field(..., description="Job ID")
    status: str = Field(..., description="Job status (running/completed/failed)")
    intensity: Optional[str] = Field(None, description="Stress intensity")
    target_node: Optional[str] = Field(None, description="Target node")
    duration_seconds: Optional[int] = Field(None, description="Job duration")
    start_time: Optional[str] = Field(None, description="Start timestamp")
    elapsed_seconds: Optional[int] = Field(None, description="Elapsed time")

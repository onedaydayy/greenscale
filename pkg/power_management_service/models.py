"""Pydantic models for Power Management Service."""
from typing import Optional
from pydantic import BaseModel, Field


class HardwareSpecs(BaseModel):
    """Hardware specifications for a node."""

    cpu_cores: int = Field(..., description="Number of CPU cores")
    cpu_model: Optional[str] = Field(None, description="CPU model name (e.g., 'Intel Xeon E5-2670 v2')")
    cpu_tdp_watts: Optional[int] = Field(None, description="CPU TDP (Thermal Design Power) in watts")
    memory_gb: int = Field(..., description="RAM in GB")
    disk_gb: int = Field(..., description="Disk size in GB")
    power_draw_idle_watts: int = Field(..., description="Idle power consumption in watts (baseline)")
    power_draw_max_watts: int = Field(..., description="Maximum power consumption in watts (full load)")
    boot_time_seconds: int = Field(default=30, description="Expected boot time in seconds")

    # Deprecated: kept for backward compatibility with old registrations
    power_draw_watts: Optional[int] = Field(None, description="[DEPRECATED] Use power_draw_idle_watts and power_draw_max_watts")


class NodeMetadata(BaseModel):
    """Static metadata for a node."""

    node_id: str = Field(..., description="Unique node identifier")
    multipass_vm_name: str = Field(..., description="Multipass VM name")
    ipmi_address: Optional[str] = Field(None, description="IPMI/BMC address (optional)")
    zone: str = Field(..., description="Datacenter zone/location")
    location: str = Field(..., description="Country code for carbon intensity (e.g., 'US', 'GB', 'SG')")
    hvac_zone: str = Field(..., description="HVAC zone identifier (e.g., 'zone-1', 'datacenter-A-row-3')")
    hardware: HardwareSpecs


class NodeState(BaseModel):
    """Dynamic state for a node."""

    power_state: str = Field(..., description="Current power state: running or stopped")
    last_state_change: str = Field(..., description="ISO timestamp of last state change")
    boot_count: int = Field(default=0, description="Number of times node has been booted")


class NodeRegistration(BaseModel):
    """Request model for registering a new node."""

    node_id: str
    multipass_vm_name: str
    ipmi_address: Optional[str] = None
    zone: str
    location: str
    hvac_zone: str
    hardware: HardwareSpecs


class NodeInfo(BaseModel):
    """Complete node information including metadata and state."""

    node_id: str
    metadata: NodeMetadata
    state: NodeState


class PowerActionResponse(BaseModel):
    """Response model for power on/off actions."""

    node_id: str
    action: str
    status: str
    message: str
    simulated_delay_seconds: int
    new_state: str


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    etcd: str
    error: Optional[str] = None

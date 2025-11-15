"""Pydantic models for Workload Simulator API."""
from typing import Optional, Literal
from pydantic import BaseModel, Field


class StressRequest(BaseModel):
    """Request model for starting a stress test."""

    intensity: Literal["light", "medium", "heavy"] = Field(
        ...,
        description="Stress intensity level (light/medium/heavy)",
    )
    duration_seconds: int = Field(
        300,
        description="Duration of stress test in seconds",
        ge=1,
        le=3600,
    )
    target_node: str = Field(
        ...,
        description="Target k8s node name (e.g., k3s-client-1)",
    )


class StressResponse(BaseModel):
    """Response model for stress test operations."""

    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Job status (running/stopped/completed/failed)")
    message: str = Field("", description="Human-readable message")
    intensity: Optional[str] = Field(None, description="Stress intensity")
    target_node: Optional[str] = Field(None, description="Target node")
    duration_seconds: Optional[int] = Field(None, description="Test duration")


class JobStatusResponse(BaseModel):
    """Response model for job status queries."""

    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Job status")
    intensity: Optional[str] = Field(None, description="Stress intensity")
    target_node: Optional[str] = Field(None, description="Target node")
    duration_seconds: Optional[int] = Field(None, description="Test duration")
    start_time: Optional[str] = Field(None, description="Job start timestamp (ISO format)")
    completion_time: Optional[str] = Field(None, description="Job completion timestamp")
    elapsed_seconds: Optional[int] = Field(None, description="Elapsed time since start")


class HealthResponse(BaseModel):
    """Response model for health check."""

    status: str = Field(..., description="Service health status")
    kubernetes: str = Field(..., description="Kubernetes connectivity status")
    error: Optional[str] = Field(None, description="Error message if unhealthy")

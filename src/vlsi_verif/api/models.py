"""Request / Response Pydantic models for the FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class VerifyRequest(BaseModel):
    """Request body for POST /api/verify."""

    rtl_paths: list[str] = Field(..., description="Paths to RTL files or directories")
    spec_path: str = Field(default="", description="Path to spec PDF (auto-discovers if empty)")
    protocol: str = Field(default="AXI4", description="Target protocol")
    module_description: str = Field(default="", description="Free-text module description")
    auto_approve: bool = Field(default=True, description="Auto-approve HITL gate")


class VerifyResponse(BaseModel):
    """Response for POST /api/verify."""

    job_id: str
    status: str = "queued"  # queued | running | completed | failed
    message: str = ""


class JobStatus(BaseModel):
    """Response for GET /api/jobs/{job_id}."""

    job_id: str
    status: str  # queued | running | completed | failed
    current_node: str = ""
    completed_nodes: list[str] = Field(default_factory=list)
    progress_pct: float = 0.0
    error: str = ""
    result: dict[str, Any] | None = None


class IngestRequest(BaseModel):
    """Request body for POST /api/ingest."""

    spec_path: str = Field(..., description="Path to spec PDF")
    protocol: str = Field(default="AXI4", description="Protocol name")


class IngestResponse(BaseModel):
    """Response for POST /api/ingest."""

    chunks_ingested: int
    spec_path: str
    protocol: str


class ReportSummary(BaseModel):
    """Minimal report listing entry."""

    filename: str
    dut_name: str = ""
    protocol: str = ""
    overall_status: str = ""
    timestamp: str = ""
    path: str = ""

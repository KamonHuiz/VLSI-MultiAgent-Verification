"""Pydantic v2 schemas for structured verification reports.

The ``VerificationReport`` is the top-level model produced by the
Report Generator Agent (Node 14). It captures the full pipeline outcome
in a machine-readable JSON format that can also be rendered to Markdown.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DUTSummary(BaseModel):
    """Summary of the Device Under Test."""

    module_name: str = ""
    pin_count: int = 0
    parameters: dict[str, str] = Field(default_factory=dict)
    submodules: list[str] = Field(default_factory=list)


class SpecCompliance(BaseModel):
    """Spec compliance scoring."""

    signals_matched: int = 0
    signals_total: int = 0
    rules_addressed: int = 0
    rules_total: int = 0
    score: float = 0.0  # 0.0–1.0


class DiagnosticSummary(BaseModel):
    """Summary of diagnostic findings."""

    status: str = "N/A"
    issue_count: int = 0
    issues: list[dict[str, Any]] = Field(default_factory=list)
    topology_summary: str = ""


class PlanSummary(BaseModel):
    """Summary of the verification plan."""

    dut_name: str = ""
    protocol: str = ""
    testcase_count: int = 0
    sva_assertion_count: int = 0
    coverage_goal_count: int = 0
    risk_count: int = 0


class SimulationSummary(BaseModel):
    """Summary of simulation execution."""

    tests_generated: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    total_duration_seconds: float = 0.0
    self_correction_retries: int = 0
    error_types: list[str] = Field(default_factory=list)


class GoldenSummary(BaseModel):
    """Summary of a promoted golden testcase."""

    test_name: str = ""
    tier: str = "silver"  # "gold" or "silver"
    protocol: str = ""
    dut_name: str = ""


class VerificationReport(BaseModel):
    """Top-level structured verification report.

    Produced by the Report Generator Agent after the pipeline completes.
    Serializable to JSON and renderable to Markdown.
    """

    version: str = "1.2.0"
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
    dut: DUTSummary = Field(default_factory=DUTSummary)
    protocol: str = ""
    spec_compliance: SpecCompliance = Field(default_factory=SpecCompliance)
    diagnostic: DiagnosticSummary = Field(default_factory=DiagnosticSummary)
    plan: PlanSummary = Field(default_factory=PlanSummary)
    simulation: SimulationSummary = Field(default_factory=SimulationSummary)
    golden_testcases: list[GoldenSummary] = Field(default_factory=list)
    requirement_checklist: list[str] = Field(default_factory=list)
    simulation_error_log: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    pipeline_duration_seconds: float = 0.0
    overall_status: str = "UNKNOWN"  # PASS, FAIL, ERROR

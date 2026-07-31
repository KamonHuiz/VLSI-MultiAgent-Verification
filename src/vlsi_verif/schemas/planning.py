"""Verification planning data contracts.

Used by the Planning Layer (Node 6) and Plan Packager (Node 7) to produce
the structured ``VerificationPlanModel`` that is presented to the engineer
at the HITL gate and later handed off to the Execution Agent.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class VerificationPlanModel(BaseModel):
    """The packaged verification plan — core deliverable of the planning layer.

    Reviewed by the engineer at the HITL checkpoint (Node 8).  If approved,
    handed to the Execution Agent (Node 9) to generate cocotb tests.
    """

    dut_name: str = Field(description="Design-under-test module name")
    protocol: str | None = Field(
        default=None, description="Target protocol, e.g. 'AXI4'"
    )
    checklist: list[str] = Field(
        default_factory=list,
        description="Requirement checklist items derived from spec",
    )
    test_cases_planned: list[str] = Field(
        default_factory=list,
        description="Descriptions of planned testcases with intent",
    )
    sva_assertions: list[str] = Field(
        default_factory=list,
        description="SystemVerilog Assertion targets (intent, not code)",
    )
    coverage_goals: list[str] = Field(
        default_factory=list,
        description="Functional/code coverage targets",
    )
    risks: list[str] = Field(
        default_factory=list,
        description="Identified risks and priorities",
    )
    handoff_notes: str = Field(
        default="",
        description="Structured notes for the Execution Agent / Claude Code",
    )

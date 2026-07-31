"""Diagnostic data contracts.

Used by the Cross-Reference Agent (Node 5) to report gaps between the RTL
``CircuitTopologyModel`` and the protocol spec rules stored in PostgreSQL /
ChromaDB.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class IssueModel(BaseModel):
    """A single compliance gap or violation found during cross-reference."""

    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] = Field(
        description="Impact level of the issue"
    )
    rule_id: str = Field(
        description="Violated spec rule ID, e.g. 'A3.2.1' or 'AXI4-HANDSHAKE-01'"
    )
    description: str = Field(
        description="Detailed explanation of the gap or violation"
    )
    missing_signal: str | None = Field(
        default=None,
        description="Signal name if the issue is a missing required pin",
    )
    spec_reference: str = Field(
        default="",
        description="Spec section reference from RAG (e.g. 'Section 4.2 Burst length')",
    )
    spec_evidence: str = Field(
        default="",
        description="Verbatim spec text retrieved via RAG that supports this issue",
    )


class DiagnosticReport(BaseModel):
    """Result of the Cross-Reference Agent's Smart Diff analysis.

    Compares the RTL topology against protocol spec rules to detect signal
    mismatches, missing pins, or handshake rule violations.
    """

    status: Literal["PASS", "FAIL"] = Field(
        description="PASS if no CRITICAL/HIGH issues found, FAIL otherwise"
    )
    issues: list[IssueModel] = Field(
        default_factory=list,
        description="All detected issues, sorted by severity",
    )
    topology_summary: str = Field(
        default="",
        description="Human-readable summary of the RTL structure analyzed",
    )

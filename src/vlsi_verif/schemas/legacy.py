"""Legacy planning-era data models (pre-v1.2).

Kept for backward compatibility — existing code that imports
``Priority``, ``Testcase``, ``VerificationPlan``, etc. from
``vlsi_verif.schemas`` continues to work.

.. deprecated:: 1.2.0
    New code should use the domain-specific models in ``vlsi_verif.schemas.planning``,
    ``vlsi_verif.schemas.rtl``, etc.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Priority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Testcase(BaseModel):
    """A single verification scenario to cover."""

    __test__ = False  # don't let pytest collect this as a test class

    id: str = Field(description="Stable identifier, e.g. TC_AXI_WRITE_BURST_01")
    title: str
    intent: str = Field(description="What behaviour/corner this exercises and why")
    priority: Priority = Priority.MEDIUM
    related_signals: list[str] = Field(default_factory=list)


class AssertionTarget(BaseModel):
    """A protocol/timing rule that should be captured as an SVA assertion.

    NOTE: this describes *intent* only — the planning layer never emits SVA
    code. Claude Code turns these targets into concrete assertions.
    """

    id: str
    description: str
    rule: str = Field(description="The protocol/timing rule in plain language")
    priority: Priority = Priority.MEDIUM


class CoverageGoal(BaseModel):
    name: str
    kind: str = Field(description="functional | code | toggle | fsm | ...")
    target: str = Field(description="What must be covered / the closure criterion")


class VerificationPlan(BaseModel):
    """The packaged output handed to the engineer and to Claude Code."""

    dut_name: str
    protocol: str | None = None
    scope: str = Field(description="What is (and isn't) in scope, with assumptions")
    testcases: list[Testcase] = Field(default_factory=list)
    assertion_targets: list[AssertionTarget] = Field(default_factory=list)
    coverage_goals: list[CoverageGoal] = Field(default_factory=list)
    debug_hints: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    handoff_notes: str = Field(
        default="",
        description="Format/notes explicit enough for Claude Code to implement",
    )

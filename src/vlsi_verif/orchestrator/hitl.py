"""Node 8 — Human-in-the-Loop (HITL) Approval Gate.

Pauses the LangGraph state machine execution and presents the
``VerificationPlan`` + ``RequirementChecklist`` to the engineer for review.

Outcomes:
    - **Approved** → proceed to Execution (Node 9)
    - **Rejected** → route back to Planning (Node 6) with engineer feedback

Uses LangGraph's built-in interrupt mechanism to pause and resume the graph.
"""

from __future__ import annotations

from typing import Any


def hitl_gate_node(state: dict[str, Any]) -> dict[str, Any]:
    """HITL checkpoint: present plan for engineer review.

    In production, this node triggers a LangGraph ``interrupt()`` that pauses
    execution until the engineer submits their decision via the external API.

    For Phase 1, this is a stub that auto-approves to enable end-to-end testing.

    State read:
        - verification_plan
        - requirement_checklist

    State update:
        - approved: bool
        - engineer_feedback: str (empty if approved)
        - revision_count: int (incremented on each rejection)
    """
    # Phase 1 stub: auto-approve
    revision_count = state.get("revision_count", 0)
    return {
        "approved": True,
        "engineer_feedback": "",
        "revision_count": revision_count,
    }


def route_approval(state: dict[str, Any]) -> str:
    """Conditional edge: route based on HITL approval decision.

    Returns:
        'approved'  → proceed to execution (Node 9)
        'rejected'  → route back to planning (Node 6) with feedback
    """
    if state.get("approved", False):
        return "approved"
    return "rejected"

"""Build the LangGraph state graph for the planning pipeline.

State flows:
    spec in -> (new? full ingest : diff vs baseline) -> testcase proposer ->
    coverage analyst -> assertion planner -> debug advisor ->
    plan packager -> human checkpoint -> hand-off to Claude Code

Stub. Implementation lands on ``features/agents``.
"""

from __future__ import annotations

from typing import Any, TypedDict


class PlanningState(TypedDict, total=False):
    """Shared state threaded through the graph nodes."""

    spec_path: str
    protocol: str
    retrieved_context: list[str]
    testcases: list[dict[str, Any]]
    coverage_goals: list[dict[str, Any]]
    assertion_targets: list[dict[str, Any]]
    debug_hints: list[str]
    plan: dict[str, Any]
    approved: bool


def build_graph():
    """Assemble and compile the LangGraph ``StateGraph``."""
    raise NotImplementedError("Implemented on the features/agents branch")

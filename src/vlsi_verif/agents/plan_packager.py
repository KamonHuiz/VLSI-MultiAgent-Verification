"""Node 7 — Plan Packager Agent.

Assembles planning outputs into a formatted, human-readable verification plan
and requirement checklist. This is the last agent before the HITL gate.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAgent


class PlanPackagerAgent(BaseAgent):
    """Package planning outputs into a formatted Verification Plan + Checklist."""

    name = "plan_packager_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Compile verification plan and requirement checklist."""
        plan = state.get("verification_plan", {})
        diag = state.get("diagnostic_report", {})
        topo = state.get("circuit_topology", {})

        dut = plan.get("dut_name", "N/A")
        protocol = plan.get("protocol", "N/A")
        tests = plan.get("test_cases_planned", [])
        svas = plan.get("sva_assertions", [])
        coverage = plan.get("coverage_goals", [])
        risks = plan.get("risks", [])
        checklist_items = plan.get("checklist", [])

        # Build formatted requirement checklist
        formatted: list[str] = []
        formatted.append(f"{'=' * 60}")
        formatted.append(f"  Verification Plan: {dut} ({protocol})")
        formatted.append(f"{'=' * 60}")
        formatted.append("")

        # Topology overview
        formatted.append("  [Module Topology]")
        formatted.append(f"    Module:     {topo.get('module_name', 'N/A')}")
        formatted.append(f"    Pins:       {len(topo.get('pins', []))}")
        formatted.append(f"    Parameters: {topo.get('parameters', {})}")
        formatted.append(f"    Submodules: {topo.get('submodules', [])}")
        formatted.append("")

        # Diagnostic status
        formatted.append(f"  [Diagnostic Status: {diag.get('status', 'N/A')}]")
        n_issues = len(diag.get("issues", []))
        formatted.append(f"    {n_issues} issue(s) found")
        formatted.append(f"    {diag.get('topology_summary', '')}")
        formatted.append("")

        # Testcases
        formatted.append(f"  [Testcases: {len(tests)}]")
        for i, tc in enumerate(tests, 1):
            formatted.append(f"    {i:2d}. {tc}")
        formatted.append("")

        # SVA assertions
        if svas:
            formatted.append(f"  [SVA Assertions: {len(svas)}]")
            for sva in svas:
                formatted.append(f"    • {sva}")
            formatted.append("")

        # Coverage goals
        if coverage:
            formatted.append(f"  [Coverage Goals: {len(coverage)}]")
            for cov in coverage:
                formatted.append(f"    • {cov}")
            formatted.append("")

        # Risks
        if risks:
            formatted.append("  [Risks]")
            for risk in risks:
                formatted.append(f"    ⚠ {risk}")
            formatted.append("")

        # Compliance checklist
        if checklist_items:
            formatted.append("  [Compliance Checklist]")
            for item in checklist_items:
                formatted.append(f"    ☐ {item}")
            formatted.append("")

        formatted.append(f"{'=' * 60}")

        return {
            "requirement_checklist": formatted,
        }

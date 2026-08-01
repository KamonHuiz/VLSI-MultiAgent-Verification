"""Node 14 — Report Generator Agent.

Builds a structured ``VerificationReport`` from the final pipeline state
and renders it to both JSON and Markdown. Replaces the inline report
logic that previously lived in ``knowledge_commit_node``.

Output files are saved to ``reports/<dut>_<timestamp>.{json,md}``.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .base import BaseAgent
from vlsi_verif.schemas.report import (
    VerificationReport,
    DUTSummary,
    SpecCompliance,
    DiagnosticSummary,
    PlanSummary,
    SimulationSummary,
    GoldenSummary,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Compliance scoring
# ---------------------------------------------------------------------------

def compute_compliance(
    topology: dict[str, Any],
    merged_rules: dict[str, Any],
    diagnostic: dict[str, Any],
    plan: dict[str, Any],
    sim_results: list[dict[str, Any]],
) -> SpecCompliance:
    """Compute a 0.0–1.0 spec compliance score.

    Components:
        - Signal coverage: RTL pins matched to spec signals (40%)
        - Rule coverage: spec rules addressed by test cases (30%)
        - Test pass rate (30%)
    """
    # Signal coverage
    rtl_pins = set(p.get("name", "").lower() for p in topology.get("pins", []))
    spec_sigs = set(
        s.get("name", "").lower()
        for s in merged_rules.get("signal_definitions", [])
    )
    if spec_sigs:
        matched = len(rtl_pins & spec_sigs)
        sig_score = matched / len(spec_sigs)
    else:
        matched = len(rtl_pins)
        sig_score = 1.0 if rtl_pins else 0.0

    # Rule coverage
    rules = merged_rules.get("protocol_rules", [])
    testcases = plan.get("test_cases_planned", [])
    rules_total = len(rules)
    # Heuristic: each testcase addresses ~2 rules on average
    rules_addressed = min(len(testcases) * 2, rules_total) if rules_total else 0
    rule_score = (rules_addressed / rules_total) if rules_total else 1.0

    # Test pass rate
    n_pass = sum(1 for r in sim_results if r.get("status") == "PASS")
    n_total = len(sim_results) or 1
    test_score = n_pass / n_total

    # Weighted composite
    overall = sig_score * 0.4 + rule_score * 0.3 + test_score * 0.3

    return SpecCompliance(
        signals_matched=matched,
        signals_total=len(spec_sigs) or len(rtl_pins),
        rules_addressed=rules_addressed,
        rules_total=rules_total,
        score=round(overall, 3),
    )


# ---------------------------------------------------------------------------
# Markdown renderer
# ---------------------------------------------------------------------------

def render_markdown(report: VerificationReport) -> str:
    """Render a VerificationReport to a human-readable Markdown string."""
    lines: list[str] = []

    # Header
    lines.append(f"# Verification Report: {report.dut.module_name}")
    lines.append("")
    lines.append(f"**Generated**: {report.timestamp}  ")
    lines.append(f"**NanoChip Version**: {report.version}  ")
    lines.append(f"**Pipeline Duration**: {report.pipeline_duration_seconds:.2f}s  ")
    lines.append(f"**Overall Status**: {'✅ PASS' if report.overall_status == 'PASS' else '❌ ' + report.overall_status}")
    lines.append("")

    # Executive Summary
    lines.append("## Executive Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| DUT Module | `{report.dut.module_name}` |")
    lines.append(f"| Protocol | {report.protocol} |")
    lines.append(f"| Pin Count | {report.dut.pin_count} |")
    lines.append(f"| Compliance Score | **{report.spec_compliance.score:.1%}** |")
    lines.append(f"| Tests Generated | {report.simulation.tests_generated} |")
    lines.append(f"| Tests Passed | {report.simulation.tests_passed} |")
    lines.append(f"| Tests Failed | {report.simulation.tests_failed} |")
    lines.append(f"| Golden Testcases | {len(report.golden_testcases)} |")
    lines.append(f"| Self-Correction Retries | {report.simulation.self_correction_retries} |")
    lines.append("")

    # Spec Compliance
    lines.append("## Spec Compliance")
    lines.append("")
    lines.append(f"- Signals matched: {report.spec_compliance.signals_matched}/{report.spec_compliance.signals_total}")
    lines.append(f"- Rules addressed: {report.spec_compliance.rules_addressed}/{report.spec_compliance.rules_total}")
    lines.append(f"- Overall score: **{report.spec_compliance.score:.1%}**")
    lines.append("")

    # Diagnostic
    if report.diagnostic.issues:
        lines.append("## Diagnostic Issues")
        lines.append("")
        lines.append("| Severity | Description |")
        lines.append("|---|---|")
        for issue in report.diagnostic.issues:
            sev = issue.get("severity", "?")
            desc = issue.get("description", "")
            lines.append(f"| {sev} | {desc} |")
        lines.append("")

    # Plan Summary
    lines.append("## Verification Plan")
    lines.append("")
    lines.append(f"- Test cases planned: {report.plan.testcase_count}")
    lines.append(f"- SVA assertions: {report.plan.sva_assertion_count}")
    lines.append(f"- Coverage goals: {report.plan.coverage_goal_count}")
    lines.append(f"- Identified risks: {report.plan.risk_count}")
    lines.append("")

    # Simulation Results
    lines.append("## Simulation Results")
    lines.append("")
    lines.append(f"- Total tests generated: {report.simulation.tests_generated}")
    lines.append(f"- Passed: {report.simulation.tests_passed}")
    lines.append(f"- Failed: {report.simulation.tests_failed}")
    lines.append(f"- Duration: {report.simulation.total_duration_seconds:.2f}s")
    if report.simulation.error_types:
        lines.append(f"- Error types encountered: {', '.join(report.simulation.error_types)}")
    lines.append("")

    # Simulation Error Log — dump actual stderr for failed tests
    if hasattr(report, 'simulation_error_log') and report.simulation_error_log:
        lines.append("## Simulation Error Log")
        lines.append("")
        for entry in report.simulation_error_log:
            error_type = entry.get("error_type", "unknown")
            snippet = entry.get("stderr_snippet", "")
            test_name = entry.get("test_name", "")
            lines.append(f"### {error_type.upper()}" + (f" — {test_name}" if test_name else ""))
            lines.append("")
            if error_type == "interface_mismatch":
                missing = entry.get("missing_pin", "")
                lines.append(f"**Root Cause**: Test tried to access pin `{missing}` which does NOT exist on the DUT.")
                lines.append("**Action**: Retry aborted — hardware topology mismatch cannot be fixed by code changes.")
                lines.append("")
            if snippet:
                lines.append("```")
                lines.append(snippet[:500])
                lines.append("```")
                lines.append("")

    # Protocol Warnings
    if hasattr(report, 'warnings') and report.warnings:
        lines.append("## ⚠️ Warnings")
        lines.append("")
        for w in report.warnings:
            lines.append(f"- {w}")
        lines.append("")

    # Golden Testcases
    if report.golden_testcases:
        lines.append("## Golden Testcases")
        lines.append("")
        lines.append("| Test Name | Tier | Protocol |")
        lines.append("|---|---|---|")
        for g in report.golden_testcases:
            tier_icon = "🥇" if g.tier == "gold" else "🥈"
            lines.append(f"| {g.test_name} | {tier_icon} {g.tier} | {g.protocol} |")
        lines.append("")

    # Requirement Checklist
    if report.requirement_checklist:
        lines.append("## Requirement Checklist")
        lines.append("")
        for item in report.requirement_checklist:
            lines.append(f"- {item}")
        lines.append("")

    # Footer
    lines.append("---")
    lines.append(f"*Report generated by NanoChip v{report.version}*")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Report saving
# ---------------------------------------------------------------------------

def save_report(
    report: VerificationReport,
    reports_dir: Path,
) -> tuple[Path, Path]:
    """Save report as JSON and Markdown files.

    Returns:
        (json_path, md_path) tuple.
    """
    reports_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dut = report.dut.module_name or "unknown"
    base = f"{dut}_{ts}"

    json_path = reports_dir / f"{base}.json"
    md_path = reports_dir / f"{base}.md"

    # JSON
    json_path.write_text(
        json.dumps(report.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Markdown
    md_path.write_text(render_markdown(report), encoding="utf-8")

    logger.info("Report saved: %s, %s", json_path.name, md_path.name)
    return json_path, md_path


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class ReportGeneratorAgent(BaseAgent):
    """Generate structured verification report from pipeline state.

    Replaces the inline report logic in knowledge_commit_node.
    Produces JSON + Markdown outputs and saves to reports/ directory.
    """

    name = "report_generator_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Build structured report from final pipeline state."""
        topology = state.get("circuit_topology", {})
        plan = state.get("verification_plan", {})
        diagnostic = state.get("diagnostic_report", {})
        merged_rules = state.get("merged_rules", {})
        sim_results = state.get("simulation_results", [])
        exec_tests = state.get("executable_tests", [])
        golden = state.get("golden_testcases", [])
        checklist = state.get("requirement_checklist", [])
        retries = state.get("self_correction_count", 0)
        start_time = state.get("pipeline_start_time", 0.0)

        # Compute pipeline duration
        duration = time.monotonic() - start_time if start_time else 0.0

        # Compute compliance
        compliance = compute_compliance(
            topology, merged_rules, diagnostic, plan, sim_results,
        )

        # Determine overall status
        n_pass = sum(1 for r in sim_results if r.get("status") == "PASS")
        n_total = len(sim_results)
        if n_total == 0:
            overall = "ERROR"
        elif n_pass == n_total:
            overall = "PASS"
        else:
            overall = "FAIL"

        # Collect error types
        error_types = list(set(
            r.get("error_type", "")
            for r in sim_results
            if r.get("error_type")
        ))

        # Build simulation error log for verbose reporting
        sim_error_log: list[dict[str, Any]] = []
        for r in sim_results:
            if r.get("status") != "PASS" and r.get("console_output"):
                console = r.get("console_output", "")
                error_type = r.get("error_type", "unknown")

                # Extract missing pin name for interface_mismatch
                missing_pin = ""
                if error_type == "interface_mismatch":
                    import re
                    match = re.search(
                        r"AttributeError.*no attribute ['\"]?(\w+)['\"]?",
                        console, re.IGNORECASE,
                    )
                    if match:
                        missing_pin = match.group(1)

                # Extract stderr snippet (last 500 chars of error output)
                stderr_lines = [
                    line for line in console.split("\n")
                    if any(kw in line.lower() for kw in (
                        "error", "traceback", "assert", "fail", "attribute",
                    ))
                ][:10]

                sim_error_log.append({
                    "test_name": r.get("test_name", ""),
                    "error_type": error_type,
                    "missing_pin": missing_pin,
                    "stderr_snippet": "\n".join(stderr_lines),
                })

        # Collect warnings from planning agent
        plan_warnings = plan.get("warnings", [])

        # Total simulation duration
        sim_duration = sum(
            r.get("duration_seconds", 0.0) for r in sim_results
        )

        # Build golden summaries
        golden_summaries = []
        for g in golden:
            name = g.get("test_name", "")
            tier = "gold" if "gold_" in name else "silver"
            golden_summaries.append(GoldenSummary(
                test_name=name,
                tier=tier,
                protocol=g.get("protocol", plan.get("protocol", "")),
                dut_name=g.get("dut_name", topology.get("module_name", "")),
            ))

        report = VerificationReport(
            dut=DUTSummary(
                module_name=topology.get("module_name", ""),
                pin_count=len(topology.get("pins", [])),
                parameters=topology.get("parameters", {}),
                submodules=topology.get("submodules", []),
            ),
            protocol=plan.get("protocol", state.get("protocol_target", "")),
            spec_compliance=compliance,
            diagnostic=DiagnosticSummary(
                status=diagnostic.get("status", "N/A"),
                issue_count=len(diagnostic.get("issues", [])),
                issues=diagnostic.get("issues", []),
                topology_summary=diagnostic.get("topology_summary", ""),
            ),
            plan=PlanSummary(
                dut_name=plan.get("dut_name", ""),
                protocol=plan.get("protocol", ""),
                testcase_count=len(plan.get("test_cases_planned", [])),
                sva_assertion_count=len(plan.get("sva_assertions", [])),
                coverage_goal_count=len(plan.get("coverage_goals", [])),
                risk_count=len(plan.get("risks", [])),
            ),
            simulation=SimulationSummary(
                tests_generated=len(exec_tests),
                tests_passed=n_pass,
                tests_failed=n_total - n_pass,
                total_duration_seconds=round(sim_duration, 3),
                self_correction_retries=retries,
                error_types=error_types,
            ),
            golden_testcases=golden_summaries,
            requirement_checklist=checklist,
            simulation_error_log=sim_error_log,
            warnings=plan_warnings,
            pipeline_duration_seconds=round(duration, 3),
            overall_status=overall,
        )

        # Save to reports/
        from vlsi_verif.config import PROJECT_ROOT
        reports_dir = PROJECT_ROOT / "reports"
        json_path, md_path = save_report(report, reports_dir)

        # Also render the text report for backward compatibility
        final_report = render_markdown(report)

        return {
            "structured_report": report.model_dump(),
            "report_path": str(md_path),
            "final_report": final_report,
            "pipeline_duration_seconds": round(duration, 3),
        }

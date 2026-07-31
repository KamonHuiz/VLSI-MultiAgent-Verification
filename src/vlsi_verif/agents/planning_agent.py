"""Node 6 — Planning Agent.

Generates verification plan with testcases, coverage goals, and SVA targets.

Two modes:
    - **Gemini mode**: LLM-powered intelligent planning from topology + diagnostics
    - **Rule-based mode** (fallback): AXI4 standard testcases + issue-driven tests
"""

from __future__ import annotations

import json
import logging
from typing import Any

from .base import BaseAgent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Standard AXI4 test plans (used as base or fallback)
# ---------------------------------------------------------------------------

_AXI4_STANDARD_TESTS = [
    "TC_BASIC_WRITE: Single-beat write with OKAY response",
    "TC_BASIC_READ: Single-beat read with OKAY response",
    "TC_BURST_INCR: INCR burst write/read at lengths 1,4,8,16",
    "TC_BURST_WRAP: WRAP burst at 2/4/8/16 beat boundaries",
    "TC_BURST_FIXED: FIXED burst (constant address) write/read",
    "TC_NARROW_XFER: Narrow transfer with SIZE < bus width",
    "TC_WSTRB_PARTIAL: Partial write with various WSTRB patterns",
    "TC_BACKPRESSURE: Stall READY channels for 1-10 cycles",
    "TC_ID_REFLECT: Verify BID==AWID and RID==ARID",
    "TC_ERROR_RESP: SLVERR on out-of-range address",
    "TC_DATA_INTEGRITY: Write-then-read data match across address range",
    "TC_CONCURRENT_RW: Simultaneous read and write transactions",
]

_AXI4_SVA_ASSERTIONS = [
    "SVA_VALID_STABLE: xVALID must remain asserted until xREADY handshake",
    "SVA_WLAST_ALIGN: WLAST must assert on final beat matching AWLEN",
    "SVA_RLAST_ALIGN: RLAST must assert on final read beat",
    "SVA_RESP_AFTER_LAST: BVALID must not assert before last W beat",
    "SVA_NO_DEADLOCK: No channel stuck for >1000 cycles without handshake",
]

_AXI4_COVERAGE_GOALS = [
    "All 3 burst types (INCR, WRAP, FIXED) exercised",
    "All AW/W/B/AR/R handshake paths covered",
    "WSTRB byte-enable combinations (0x1,0x3,0x7,0xF for 32-bit)",
    "Error response paths (SLVERR for out-of-range)",
    "Back-to-back transactions without idle cycles",
    "Reset during active transaction",
]


def plan_rule_based(topology: dict, diagnostic: dict, protocol: str) -> dict:
    """Generate plan from rules + diagnostic issues (no LLM)."""
    issues = diagnostic.get("issues", [])
    module_name = topology.get("module_name", "unknown")

    test_cases = []
    checklist = []
    sva_assertions = list(_AXI4_SVA_ASSERTIONS) if "AXI" in protocol else []
    coverage_goals = list(_AXI4_COVERAGE_GOALS) if "AXI" in protocol else []

    # Add issue-driven tests
    for issue in issues:
        desc = issue.get("description", "")
        rule_id = issue.get("rule_id", "RULE")
        severity = issue.get("severity", "MEDIUM")
        if severity in ("CRITICAL", "HIGH"):
            test_cases.append(f"TC_{rule_id}: Verify {desc}")
            checklist.append(f"[{severity}] {desc}")
            if "handshake" in desc.lower():
                sva_assertions.append(f"SVA_{rule_id}: Assert {desc}")

    # Add standard tests
    if "AXI" in protocol:
        test_cases.extend(_AXI4_STANDARD_TESTS)

    return {
        "dut_name": module_name,
        "protocol": protocol,
        "checklist": checklist,
        "test_cases_planned": test_cases,
        "sva_assertions": sva_assertions,
        "coverage_goals": coverage_goals,
        "risks": [
            f"Issues: {len(issues)} ({sum(1 for i in issues if i.get('severity') == 'CRITICAL')} critical)"
        ] if issues else [],
        "handoff_notes": f"Auto-generated plan for {module_name} ({protocol}).",
    }


def plan_with_gemini(topology: dict, diagnostic: dict, protocol: str) -> dict:
    """Generate intelligent plan using Gemini."""
    try:
        from vlsi_verif.agents.base import gemini_direct
        client, model_name = gemini_direct()
    except Exception:
        return plan_rule_based(topology, diagnostic, protocol)

    module_name = topology.get("module_name", "unknown")
    pins_summary = json.dumps(topology.get("pins", [])[:30], indent=2)
    issues_summary = json.dumps(diagnostic.get("issues", [])[:10], indent=2)
    params = topology.get("parameters", {})

    prompt = f"""You are an expert hardware verification planner. Generate a verification plan.

## Design
- Module: {module_name}
- Protocol: {protocol}
- Parameters: {json.dumps(params)}
- Pins (summary): {pins_summary}

## Diagnostic Issues Found
{issues_summary}

## Task
Generate a JSON object with these keys:
- "test_cases_planned": array of strings, each "TC_ID: Description"
- "sva_assertions": array of strings, each "SVA_ID: Description"
- "coverage_goals": array of strings
- "checklist": array of compliance items
- "risks": array of risk descriptions

Focus on:
1. Protocol compliance (handshake, timing, ordering)
2. Corner cases (boundary addresses, max burst, narrow transfers)
3. Error paths (out-of-range, protocol violations)
4. Data integrity (write-read-back verification)

Return ONLY valid JSON.
"""

    try:
        response = client.models.generate_content(model=model_name, contents=prompt)
        text = response.text.strip()
        if text.startswith("```json"):
            text = text[7:].strip()
        if text.startswith("```"):
            text = text[3:].strip()
        if text.endswith("```"):
            text = text[:-3].strip()

        data = json.loads(text)
        data["dut_name"] = module_name
        data["protocol"] = protocol
        data.setdefault("handoff_notes", f"Gemini-generated plan for {module_name}")
        return data
    except Exception as e:
        logger.warning("Gemini planning failed, using rule-based: %s", e)
        return plan_rule_based(topology, diagnostic, protocol)


class PlanningAgent(BaseAgent):
    """Generate testcases, coverage goals, and SVA assertion targets."""

    name = "planning_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        topology = state.get("circuit_topology", {})
        diagnostic = state.get("diagnostic_report", {})
        protocol = state.get("protocol_target", "")

        from vlsi_verif.config import get_settings
        settings = get_settings()

        if settings.gemini_api_key:
            plan = plan_with_gemini(topology, diagnostic, protocol)
        else:
            plan = plan_rule_based(topology, diagnostic, protocol)

        return {"verification_plan": plan}

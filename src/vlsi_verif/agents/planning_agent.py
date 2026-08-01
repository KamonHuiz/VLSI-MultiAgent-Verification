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


def _detect_available_channels(pins: list[dict]) -> dict[str, bool]:
    """Detect which AXI4 channels exist in the RTL topology.

    Returns dict like: {"AW": True, "W": True, "B": True, "AR": False, "R": False}
    """
    pin_names = {p.get("name", "").lower() for p in pins}

    channels = {}
    for ch, prefix in [("AW", "aw"), ("W", "w"), ("B", "b"), ("AR", "ar"), ("R", "r")]:
        # Check for common AXI prefixes
        has_channel = any(
            name.startswith(f"{prefix}")
            or name.startswith(f"s_axi_{prefix}")
            or name.startswith(f"m_axi_{prefix}")
            for name in pin_names
        )
        channels[ch] = has_channel

    return channels


def _compute_pin_compliance(pins: list[dict], protocol: str) -> float:
    """Quick compliance score: how many expected AXI4 pins are present."""
    if "AXI" not in protocol.upper():
        return 1.0

    # Minimal expected AXI4 signals per channel
    expected = {
        "awaddr", "awvalid", "awready",
        "wdata", "wvalid", "wready",
        "bresp", "bvalid", "bready",
        "araddr", "arvalid", "arready",
        "rdata", "rvalid", "rready", "rresp",
    }
    pin_names = {p.get("name", "").lower() for p in pins}
    # Also check with s_axi_ prefix
    matched = sum(
        1 for sig in expected
        if sig in pin_names or f"s_axi_{sig}" in pin_names
    )
    return matched / len(expected) if expected else 0.0


def plan_rule_based(topology: dict, diagnostic: dict, protocol: str) -> dict:
    """Generate plan from rules + diagnostic issues (no LLM).

    **Smart Scoping**: Only generates tests for pins that ACTUALLY exist
    in the RTL topology. Drops tests for missing channels and auto-downgrades
    protocol when compliance is too low.
    """
    issues = diagnostic.get("issues", [])
    module_name = topology.get("module_name", "unknown")
    pins = topology.get("pins", [])

    test_cases = []
    checklist = []
    warnings = []

    # ----- Smart Scoping: detect actual hardware capabilities -----
    channels = _detect_available_channels(pins)
    compliance = _compute_pin_compliance(pins, protocol)

    # Auto-downgrade if compliance < 40%
    effective_protocol = protocol
    if "AXI" in protocol.upper() and compliance < 0.40:
        effective_protocol = "GENERIC_HANDSHAKE"
        warnings.append(
            f"⚠️ Protocol Downgrade: RTL only matches {compliance:.0%} of "
            f"{protocol} spec signals. Testing limited to basic handshake "
            f"verification. Module appears to be a sub-component, not a "
            f"full {protocol} interface."
        )

    # ----- Generate tests based on effective protocol -----
    sva_assertions = []
    coverage_goals = []

    if "AXI" in effective_protocol.upper():
        # Only add tests for channels that exist
        if channels.get("AW") and channels.get("W") and channels.get("B"):
            test_cases.append("TC_BASIC_WRITE: Single-beat write with OKAY response")
            sva_assertions.append("SVA_VALID_STABLE: xVALID must remain asserted until xREADY handshake")
            coverage_goals.append("All AW/W/B handshake paths covered")

        if channels.get("AR") and channels.get("R"):
            test_cases.append("TC_BASIC_READ: Single-beat read with OKAY response")
            coverage_goals.append("All AR/R handshake paths covered")

        # Burst tests only if AWLEN exists
        pin_names = {p.get("name", "").lower() for p in pins}
        has_awlen = "awlen" in pin_names or "s_axi_awlen" in pin_names
        if has_awlen:
            test_cases.extend([
                "TC_BURST_INCR: INCR burst write/read at lengths 1,4,8,16",
                "TC_BURST_WRAP: WRAP burst at 2/4/8/16 beat boundaries",
                "TC_BURST_FIXED: FIXED burst (constant address) write/read",
            ])
            sva_assertions.append("SVA_WLAST_ALIGN: WLAST must assert on final beat matching AWLEN")
            coverage_goals.append("All 3 burst types (INCR, WRAP, FIXED) exercised")

        # Narrow transfer only if AWSIZE exists
        has_awsize = "awsize" in pin_names or "s_axi_awsize" in pin_names
        if has_awsize:
            test_cases.append("TC_NARROW_XFER: Narrow transfer with SIZE < bus width")

        # WSTRB tests only if WSTRB exists
        has_wstrb = "wstrb" in pin_names or "s_axi_wstrb" in pin_names
        if has_wstrb:
            test_cases.append("TC_WSTRB_PARTIAL: Partial write with various WSTRB patterns")
            coverage_goals.append("WSTRB byte-enable combinations (0x1,0x3,0x7,0xF for 32-bit)")

        # Backpressure tests if any valid/ready pair exists
        has_handshake = any(
            "valid" in name or "ready" in name for name in pin_names
        )
        if has_handshake:
            test_cases.append("TC_BACKPRESSURE: Stall READY channels for 1-10 cycles")
            sva_assertions.append("SVA_NO_DEADLOCK: No channel stuck for >1000 cycles without handshake")

        # ID tests only if ID signals exist
        has_id = any("id" in name for name in pin_names)
        if has_id:
            test_cases.append("TC_ID_REFLECT: Verify BID==AWID and RID==ARID")

        # Data integrity requires both write and read
        if channels.get("AW") and channels.get("W") and channels.get("AR") and channels.get("R"):
            test_cases.extend([
                "TC_DATA_INTEGRITY: Write-then-read data match across address range",
                "TC_CONCURRENT_RW: Simultaneous read and write transactions",
            ])
            coverage_goals.append("Back-to-back transactions without idle cycles")

    elif effective_protocol == "GENERIC_HANDSHAKE":
        # Minimal handshake-only tests for sub-modules
        pin_names_lower = {p.get("name", "").lower() for p in pins}

        has_valid = any("valid" in n for n in pin_names_lower)
        has_ready = any("ready" in n for n in pin_names_lower)
        has_data = any("data" in n for n in pin_names_lower)

        if has_valid and has_ready:
            test_cases.append("TC_HANDSHAKE: Verify valid/ready handshake protocol")
            sva_assertions.append("SVA_VALID_STABLE: Valid must hold until ready handshake")

        if has_data:
            test_cases.append("TC_DATA_PASSTHROUGH: Verify data passes through correctly")

        test_cases.append("TC_RESET: Verify clean reset behavior")
        coverage_goals.append("Reset and idle state transitions covered")

    # ----- Add issue-driven tests -----
    for issue in issues:
        desc = issue.get("description", "")
        rule_id = issue.get("rule_id", "RULE")
        severity = issue.get("severity", "MEDIUM")
        if severity in ("CRITICAL", "HIGH"):
            test_cases.append(f"TC_{rule_id}: Verify {desc}")
            checklist.append(f"[{severity}] {desc}")
            if "handshake" in desc.lower():
                sva_assertions.append(f"SVA_{rule_id}: Assert {desc}")

    return {
        "dut_name": module_name,
        "protocol": effective_protocol,
        "checklist": checklist,
        "test_cases_planned": test_cases,
        "sva_assertions": sva_assertions,
        "coverage_goals": coverage_goals,
        "warnings": warnings,
        "pin_compliance": round(compliance, 3),
        "available_channels": channels,
        "risks": [
            f"Issues: {len(issues)} ({sum(1 for i in issues if i.get('severity') == 'CRITICAL')} critical)"
        ] if issues else [],
        "handoff_notes": (
            f"Auto-generated plan for {module_name} ({effective_protocol})."
            + (f" [Downgraded from {protocol}]" if effective_protocol != protocol else "")
        ),
    }


def plan_with_gemini(topology: dict, diagnostic: dict, protocol: str) -> dict:
    """Generate intelligent plan using Gemini.

    Includes smart scoping: passes channel availability and compliance
    to the LLM so it only generates feasible tests.
    """
    try:
        from vlsi_verif.agents.base import gemini_direct
        client, model_name = gemini_direct()
    except Exception:
        return plan_rule_based(topology, diagnostic, protocol)

    module_name = topology.get("module_name", "unknown")
    pins = topology.get("pins", [])
    pins_summary = json.dumps(pins[:30], indent=2)
    issues_summary = json.dumps(diagnostic.get("issues", [])[:10], indent=2)
    params = topology.get("parameters", {})

    # Smart Scoping: detect capabilities
    channels = _detect_available_channels(pins)
    compliance = _compute_pin_compliance(pins, protocol)

    channel_info = "\n".join(
        f"  - {ch}: {'PRESENT' if avail else 'MISSING'}"
        for ch, avail in channels.items()
    )

    # Auto-downgrade warning
    downgrade_warning = ""
    if "AXI" in protocol.upper() and compliance < 0.40:
        downgrade_warning = f"""
## ⚠️ CRITICAL: Low Protocol Compliance ({compliance:.0%})
This module only has {len(pins)} pins and matches < 40% of {protocol} spec.
It appears to be a sub-component (skid buffer, FIFO, etc.), NOT a full {protocol} interface.
GENERATE ONLY basic handshake tests. Do NOT generate burst, ID, or error response tests.
"""

    prompt = f"""You are an expert hardware verification planner. Generate a verification plan.

## Design
- Module: {module_name}
- Protocol: {protocol}
- Parameters: {json.dumps(params)}
- Pin count: {len(pins)}
- Pin compliance with {protocol}: {compliance:.0%}

## Available AXI4 Channels
{channel_info}

## Pins (summary)
{pins_summary}

## Diagnostic Issues Found
{issues_summary}

{downgrade_warning}

## CRITICAL RULES
1. ONLY generate test cases for signals/channels that ACTUALLY EXIST in the pin list above.
2. If a channel is marked MISSING, do NOT create any test cases for it.
3. If pin compliance is < 40%, limit to basic handshake/data-path tests only.
4. Each test must only reference signal names from the pin list.

## Task
Generate a JSON object with these keys:
- "test_cases_planned": array of strings, each "TC_ID: Description"
- "sva_assertions": array of strings, each "SVA_ID: Description"
- "coverage_goals": array of strings
- "checklist": array of compliance items
- "risks": array of risk descriptions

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
        data["pin_compliance"] = round(compliance, 3)
        data["available_channels"] = channels
        data.setdefault("warnings", [])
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

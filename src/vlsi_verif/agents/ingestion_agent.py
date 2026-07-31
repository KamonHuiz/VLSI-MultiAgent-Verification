"""Node 1 — Ingestion & Orchestrator Agent.

Receives three input types from the user:
    1. Verilog/SystemVerilog RTL files (.v / .sv)
    2. Module description text
    3. Protocol spec PDF (e.g. ARM AMBA AXI4)

Classifies the hardware protocol, validates that all required inputs are
present, and routes execution to the appropriate downstream workflow.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .base import BaseAgent


# Protocol detection heuristics based on signal naming patterns
_PROTOCOL_PATTERNS: dict[str, list[str]] = {
    "AXI4": [
        r"axi", r"awvalid", r"awready", r"wvalid", r"wready",
        r"arvalid", r"arready", r"rvalid", r"rready",
        r"awaddr", r"araddr", r"awlen", r"arlen",
        r"awburst", r"arburst", r"bvalid", r"bready",
    ],
    "AXI4-Lite": [
        r"axi.*lite", r"awvalid", r"awready", r"wvalid",
        # AXI4-Lite has no AxLEN or AxBURST
    ],
    "AHB": [
        r"ahb", r"haddr", r"htrans", r"hwrite", r"hsize",
        r"hburst", r"hready", r"hresp", r"hrdata", r"hwdata",
    ],
    "APB": [
        r"apb", r"psel", r"penable", r"pwrite", r"paddr",
        r"pwdata", r"prdata", r"pready",
    ],
    "Wishbone": [
        r"wb_", r"cyc", r"stb", r"ack", r"we_",
    ],
}


def detect_protocol(
    rtl_sources: list[str],
    module_description: str = "",
    user_hint: str = "",
) -> str:
    """Detect the hardware protocol from RTL content and/or user hints.

    Priority: user_hint > module_description > RTL signal scanning.

    Returns the protocol name or "UNKNOWN".
    """
    # If user explicitly specified a protocol, use it
    if user_hint:
        return user_hint.upper().strip()

    # Combine all text to search
    combined = "\n".join(rtl_sources).lower() + "\n" + module_description.lower()

    # Score each protocol by pattern matches
    scores: dict[str, int] = {}
    for proto, patterns in _PROTOCOL_PATTERNS.items():
        score = sum(1 for p in patterns if re.search(p, combined, re.IGNORECASE))
        scores[proto] = score

    if not scores:
        return "UNKNOWN"

    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 3 else "UNKNOWN"


def validate_inputs(state: dict[str, Any]) -> list[str]:
    """Validate that required inputs are present. Returns list of warnings."""
    warnings: list[str] = []

    rtl_paths = state.get("rtl_paths", [])
    if not rtl_paths:
        warnings.append("No RTL files provided — pipeline cannot proceed")
    else:
        for rp in rtl_paths:
            p = Path(rp)
            if not p.exists():
                warnings.append(f"RTL file not found: {rp}")
            elif p.suffix not in (".v", ".sv"):
                warnings.append(f"Unexpected file extension (expected .v/.sv): {rp}")

    spec_path = state.get("spec_path", "")
    if spec_path:
        p = Path(spec_path)
        if not p.exists():
            warnings.append(f"Spec PDF not found: {spec_path}")
    else:
        warnings.append("No spec PDF provided — will skip spec analysis phases")

    return warnings


class IngestionAgent(BaseAgent):
    """Classify inputs, detect protocol target, and route the pipeline."""

    name = "ingestion_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Identify input types, protocol targets, and route execution."""
        warnings = validate_inputs(state)

        # Read RTL sources for protocol detection
        rtl_sources: list[str] = []
        for rp in state.get("rtl_paths", []):
            p = Path(rp)
            if p.exists():
                try:
                    rtl_sources.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass

        # Detect protocol
        protocol = detect_protocol(
            rtl_sources=rtl_sources,
            module_description=state.get("module_description", ""),
            user_hint=state.get("protocol_target", ""),
        )

        return {
            "protocol_target": protocol,
        }

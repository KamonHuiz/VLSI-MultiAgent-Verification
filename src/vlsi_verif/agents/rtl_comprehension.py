"""Node 2 — RTL Comprehension Agent.

Uses the regex-based SystemVerilog parser to extract a deterministic
``CircuitTopologyModel`` from RTL files.

**Critical design rule**: Raw RTL code is NEVER passed to the LLM.
Only the structured JSON topology model is shared with downstream agents.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAgent
from vlsi_verif.utils.rtl_parser import parse_rtl


class RTLComprehensionAgent(BaseAgent):
    """Parse RTL via regex SV parser → CircuitTopologyModel (no LLM)."""

    name = "rtl_comprehension_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Parse RTL files and produce a CircuitTopologyModel."""
        rtl_paths = state.get("rtl_paths", [])
        if not rtl_paths:
            return {
                "circuit_topology": {
                    "module_name": "unknown",
                    "pins": [],
                    "parameters": {},
                    "submodules": [],
                },
            }

        topology = parse_rtl(rtl_paths)
        return {
            "circuit_topology": topology.model_dump(),
        }

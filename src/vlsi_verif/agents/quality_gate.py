"""Node 12 — Quality Gate Agent (Sprint 4: Relaxed Criteria).

Evaluates simulation results to determine if they qualify as "Golden Testcases".

Golden Testcase criteria (Sprint 4, relaxed from Sprint 3):
    Tier 1 (Gold):   PASS + detects HW bug
    Tier 2 (Silver): PASS only (proves test code runs correctly)

Both tiers are stored in ChromaGoldenStore for few-shot learning.
Tier 1 golden tests are explicitly marked for higher reuse priority.
"""

from __future__ import annotations

import logging
from typing import Any

from .base import BaseAgent
from vlsi_verif.schemas.knowledge import GoldenTestcase

logger = logging.getLogger(__name__)


class QualityGateAgent(BaseAgent):
    """Filter passed tests: promote qualifying ones to Golden Testcase.

    Sprint 4 relaxation: tests that PASS are promoted even without
    ``detects_hw_bug``, because:
        1. A working cocotb test is valuable for few-shot learning
        2. Bug detection is only proven during adversarial testing
        3. First-run tests rarely trigger bug detection patterns
    """

    name = "quality_gate_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Evaluate test quality and label golden testcases."""
        sim_results = state.get("simulation_results", [])
        exec_tests = state.get("executable_tests", [])
        topology = state.get("circuit_topology", {})
        protocol = state.get("protocol_target", "")

        golden: list[dict[str, Any]] = []
        total_pass = 0
        total_fail = 0

        for i, result in enumerate(sim_results):
            status = result.get("status", "ERROR")
            if status == "PASS":
                total_pass += 1
            else:
                total_fail += 1

            # Golden criteria: must PASS
            if status != "PASS":
                continue

            detects_bug = result.get("detects_hw_bug", False)

            # Find matching test code
            test_code = ""
            test_name = f"golden_{i}"
            if i < len(exec_tests):
                test_code = exec_tests[i].get("python_code", "")
                test_name = exec_tests[i].get("test_name", test_name)

            # Build topology summary for embedding search
            module_name = topology.get("module_name", "")
            n_pins = len(topology.get("pins", []))
            topology_summary = (
                f"Module {module_name}, {n_pins} pins, "
                f"{protocol}, {result.get('test_count', 0)} tests"
            )

            # Determine tier
            tier = "gold" if detects_bug else "silver"

            golden_tc = GoldenTestcase(
                test_name=f"golden_{tier}_{test_name}",
                topology_vector=[],
                cocotb_code=test_code,
                dut_name=module_name,
                protocol=protocol,
                pass_rate=1.0,
                detects_hw_bug=detects_bug,
            )
            golden.append(golden_tc.model_dump())
            logger.info(
                "Golden testcase promoted [%s]: %s (%d tests, %.1fs)",
                tier.upper(), test_name,
                result.get("test_count", 0),
                result.get("duration_seconds", 0),
            )

        # Build quality summary
        total = total_pass + total_fail
        quality_summary = (
            f"Quality Gate: {total_pass}/{total} passed, "
            f"{len(golden)} promoted to golden "
            f"({sum(1 for g in golden if 'gold_' in g.get('test_name', ''))} gold, "
            f"{sum(1 for g in golden if 'silver_' in g.get('test_name', ''))} silver)"
        )
        logger.info(quality_summary)

        return {
            "golden_testcases": golden,
        }

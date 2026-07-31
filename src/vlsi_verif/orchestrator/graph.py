"""Build the LangGraph state graph for the NanoChip v1.2 pipeline.

14-node state machine with 3 conditional branches.
Sprint 5: Added Report Generator node + pipeline timing.
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from .state import NanoChipState
from .hitl import hitl_gate_node, route_approval

# Real agent implementations
from vlsi_verif.agents.ingestion_agent import IngestionAgent
from vlsi_verif.agents.rtl_comprehension import RTLComprehensionAgent
from vlsi_verif.agents.spec_analyzer_full import SpecAnalyzerFull
from vlsi_verif.agents.spec_analyzer_delta import SpecAnalyzerDelta
from vlsi_verif.agents.cross_reference import CrossReferenceAgent
from vlsi_verif.agents.planning_agent import PlanningAgent
from vlsi_verif.agents.plan_packager import PlanPackagerAgent
from vlsi_verif.agents.execution_agent import ExecutionAgent
from vlsi_verif.agents.evaluation_agent import EvaluationAgent
from vlsi_verif.agents.quality_gate import QualityGateAgent
from vlsi_verif.agents.report_generator import ReportGeneratorAgent

logger = logging.getLogger(__name__)

# Instantiate agents
_ingestion = IngestionAgent()
_rtl_comprehension = RTLComprehensionAgent()
_spec_full = SpecAnalyzerFull()
_spec_delta = SpecAnalyzerDelta()
_cross_reference = CrossReferenceAgent()
_planning = PlanningAgent()
_plan_packager = PlanPackagerAgent()
_execution = ExecutionAgent()
_evaluation = EvaluationAgent()
_quality_gate = QualityGateAgent()
_report_generator = ReportGeneratorAgent()


# ---------------------------------------------------------------------------
# Node functions — all using real implementations
# ---------------------------------------------------------------------------

def ingestion_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 1: Classify inputs, detect protocol, route workflow."""
    result = _ingestion.run(state)
    # Capture pipeline start time for duration tracking
    result["pipeline_start_time"] = time.monotonic()
    # Generate job_id if not already set
    if not state.get("job_id"):
        result["job_id"] = str(uuid.uuid4())[:8]
    return result


def rtl_comprehension_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 2: Parse RTL via regex SV parser → CircuitTopologyModel."""
    return _rtl_comprehension.run(state)


def check_baseline_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 3: Check if protocol baseline exists in Knowledge Base."""
    protocol = state.get("protocol_target", "")
    try:
        from vlsi_verif.knowledge_base.postgres import PostgresSignalStore
        store = PostgresSignalStore()
        exists = store.protocol_exists(protocol)
        if exists:
            from vlsi_verif.knowledge_base import load_baseline
            baseline = load_baseline(protocol)
            return {"baseline_exists": True, "baseline_spec": baseline}
    except (NotImplementedError, Exception) as e:
        logger.debug("KB check skipped (not configured): %s", e)

    return {"baseline_exists": False, "baseline_spec": None}


def route_baseline(state: dict[str, Any]) -> str:
    """Conditional edge: route to Full or Delta spec path."""
    if state.get("baseline_exists", False):
        return "spec_delta"
    return "spec_full"


def spec_full_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 3A: Full spec ingest → extract signals + rules."""
    return _spec_full.run(state)


def spec_delta_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 3B: Delta spec extraction + merge over baseline."""
    return _spec_delta.run(state)


def merge_specs_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 4: Merge baseline + delta rules (delta wins on conflict)."""
    # The merge is already handled by spec_full or spec_delta
    return {}


def cross_reference_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 5: Smart Diff — RTL topology vs spec rules."""
    return _cross_reference.run(state)


def planning_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 6: Generate testcases, coverage goals, SVA targets."""
    return _planning.run(state)


def package_plan_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 7: Format plan + requirement checklist."""
    return _plan_packager.run(state)


# hitl_gate_node imported from .hitl


def execution_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 9: Generate cocotb Python tests + Makefile."""
    return _execution.run(state)


def simulation_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 10: Run simulation in iverilog sandbox.

    Creates an isolated work directory per job to prevent file collisions
    when running multiple verification jobs concurrently.
    """
    from vlsi_verif.simulation.sandbox import run_simulation
    from vlsi_verif.config import PROJECT_ROOT

    tests = state.get("executable_tests", [])
    rtl_paths = state.get("rtl_paths", [])
    topology = state.get("circuit_topology", {})
    toplevel = topology.get("module_name", "dut")
    job_id = state.get("job_id", str(uuid.uuid4())[:8])

    # Isolated work directory per job run
    sim_dir = PROJECT_ROOT / "reports" / "sim_builds" / job_id
    sim_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for i, test in enumerate(tests):
        test_dir = sim_dir / f"test_{i}"
        test_dir.mkdir(parents=True, exist_ok=True)

        result = run_simulation(
            rtl_paths=rtl_paths,
            test_code=test.get("python_code", ""),
            makefile_code=test.get("makefile_code", ""),
            toplevel=toplevel,
            work_dir=test_dir,
        )
        results.append(result.model_dump())

    return {"simulation_results": results}


def evaluation_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 11: Evaluate pass/fail, manage self-correction loop."""
    return _evaluation.run(state)


def route_evaluation(state: dict[str, Any]) -> str:
    """Conditional edge: route based on simulation evaluation.

    Skip retry when:
        - All tests passed
        - All failures are ``rtl_compile`` (unfixable from test code)
        - Max retries reached
    """
    from vlsi_verif.config import get_settings
    from vlsi_verif.agents.evaluation_agent import is_retryable

    results = state.get("simulation_results", [])
    retries = state.get("self_correction_count", 0)
    max_retries = get_settings().max_self_correction_retries

    if not results:
        return "pass"

    failures = [r for r in results if r.get("status") in ("FAIL", "ERROR")]
    if not failures:
        return "pass"

    # Check if any failure is retryable (not rtl_compile)
    has_retryable = any(is_retryable(f.get("error_type")) for f in failures)
    if not has_retryable:
        logger.info("All failures are non-retryable (rtl_compile), skipping retry")
        return "max_retries"

    if retries < max_retries:
        return "retry"
    return "max_retries"


def quality_gate_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 12: Filter golden testcases."""
    return _quality_gate.run(state)


def knowledge_commit_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 13: Store golden testcases to ChromaDB."""
    golden = state.get("golden_testcases", [])

    for gtc in golden:
        try:
            from vlsi_verif.knowledge_base import commit_golden
            commit_golden(
                topology_vector=gtc.get("topology_vector", []),
                golden_testcase=gtc,
            )
        except (NotImplementedError, Exception) as e:
            logger.debug("ChromaDB commit skipped: %s", e)

    return {}


def report_node(state: dict[str, Any]) -> dict[str, Any]:
    """Node 14: Generate structured report (JSON + Markdown)."""
    return _report_generator.run(state)


# ---------------------------------------------------------------------------
# Graph Builder
# ---------------------------------------------------------------------------

def build_graph() -> Any:
    """Assemble and compile the 14-node LangGraph ``StateGraph``."""
    graph = StateGraph(NanoChipState)

    # ── Register all nodes ─────────────────────────────────────────────────
    graph.add_node("ingest", ingestion_node)                   # Node 1
    graph.add_node("rtl_comprehend", rtl_comprehension_node)   # Node 2
    graph.add_node("check_baseline", check_baseline_node)      # Node 3
    graph.add_node("spec_full", spec_full_node)                # Node 3A
    graph.add_node("spec_delta", spec_delta_node)              # Node 3B
    graph.add_node("merge_specs", merge_specs_node)            # Node 4
    graph.add_node("cross_reference", cross_reference_node)    # Node 5
    graph.add_node("planning", planning_node)                  # Node 6
    graph.add_node("package_plan", package_plan_node)          # Node 7
    graph.add_node("hitl_gate", hitl_gate_node)                # Node 8
    graph.add_node("execute", execution_node)                  # Node 9
    graph.add_node("simulate", simulation_node)                # Node 10
    graph.add_node("evaluate", evaluation_node)                # Node 11
    graph.add_node("quality_gate", quality_gate_node)          # Node 12
    graph.add_node("knowledge_commit", knowledge_commit_node)  # Node 13
    graph.add_node("report", report_node)                      # Node 14

    # ── Phase 1: Ingestion & RTL ───────────────────────────────────────────
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "rtl_comprehend")
    graph.add_edge("rtl_comprehend", "check_baseline")

    # ── Phase 2: Spec Knowledge Engine (conditional: Full vs Delta) ────────
    graph.add_conditional_edges(
        "check_baseline",
        route_baseline,
        {"spec_full": "spec_full", "spec_delta": "spec_delta"},
    )
    graph.add_edge("spec_full", "merge_specs")
    graph.add_edge("spec_delta", "merge_specs")

    # ── Phase 3: Diagnosis & Planning ──────────────────────────────────────
    graph.add_edge("merge_specs", "cross_reference")
    graph.add_edge("cross_reference", "planning")
    graph.add_edge("planning", "package_plan")
    graph.add_edge("package_plan", "hitl_gate")

    # ── Phase 4: HITL Approval ─────────────────────────────────────────────
    graph.add_conditional_edges(
        "hitl_gate",
        route_approval,
        {"approved": "execute", "rejected": "planning"},
    )

    # ── Phase 5: Execution & Simulation ────────────────────────────────────
    graph.add_edge("execute", "simulate")
    graph.add_edge("simulate", "evaluate")

    # ── Phase 6: Evaluation ────────────────────────────────────────────────
    graph.add_conditional_edges(
        "evaluate",
        route_evaluation,
        {"pass": "quality_gate", "retry": "execute", "max_retries": "quality_gate"},
    )
    graph.add_edge("quality_gate", "knowledge_commit")

    # ── Phase 7: Reporting ─────────────────────────────────────────────────
    graph.add_edge("knowledge_commit", "report")
    graph.add_edge("report", END)

    return graph.compile()

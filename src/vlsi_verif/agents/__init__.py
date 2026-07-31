"""Domain agents for the NanoChip v1.2 pipeline.

Each agent owns one node in the 13-node state machine:

    Phase 1 — Ingestion & RTL Analysis:
        - IngestionAgent         (Node 1)  classify inputs, route workflow
        - RTLComprehensionAgent  (Node 2)  pyverilog AST → CircuitTopologyModel

    Phase 2 — Spec Knowledge Engine:
        - SpecAnalyzerFull       (Node 3A) full PDF ingest → PostgreSQL + ChromaDB
        - SpecAnalyzerDelta      (Node 3B) delta extraction + merge

    Phase 3 — Diagnosis & Planning:
        - CrossReferenceAgent    (Node 5)  smart diff → DiagnosticReport
        - PlanningAgent          (Node 6)  testcases + coverage + SVA targets
        - PlanPackagerAgent      (Node 7)  format plan + checklist

    Phase 5 — Execution:
        - ExecutionAgent         (Node 9)  generate cocotb + Makefile

    Phase 6 — Evaluation & Quality:
        - EvaluationAgent        (Node 11) pass/fail + self-correction
        - QualityGateAgent       (Node 12) golden testcase filtering
"""

from .base import BaseAgent, llm, gemini_llm, gemini_direct
from .ingestion_agent import IngestionAgent
from .rtl_comprehension import RTLComprehensionAgent
from .spec_analyzer_full import SpecAnalyzerFull
from .spec_analyzer_delta import SpecAnalyzerDelta
from .cross_reference import CrossReferenceAgent
from .planning_agent import PlanningAgent
from .plan_packager import PlanPackagerAgent
from .execution_agent import ExecutionAgent
from .evaluation_agent import EvaluationAgent
from .quality_gate import QualityGateAgent

__all__ = [
    # base
    "BaseAgent",
    "llm",
    "gemini_llm",
    "gemini_direct",
    # Phase 1
    "IngestionAgent",
    "RTLComprehensionAgent",
    # Phase 2
    "SpecAnalyzerFull",
    "SpecAnalyzerDelta",
    # Phase 3
    "CrossReferenceAgent",
    "PlanningAgent",
    "PlanPackagerAgent",
    # Phase 5
    "ExecutionAgent",
    # Phase 6
    "EvaluationAgent",
    "QualityGateAgent",
]

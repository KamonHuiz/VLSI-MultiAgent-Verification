"""Pydantic v2 data contracts for the NanoChip v1.2 pipeline.

Each sub-module owns one domain's schemas:

    - rtl          CircuitTopologyModel, PinModel
    - diagnostics  DiagnosticReport, IssueModel
    - planning     VerificationPlanModel (expanded)
    - execution    ExecutableTestModel, SimulationResult
    - knowledge    BaselineSpec, DeltaSpec, GoldenTestcase
    - legacy       Priority, Testcase, VerificationPlan (pre-v1.2 compat)
"""

# NanoChip v1.2 schemas
from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel
from vlsi_verif.schemas.diagnostics import DiagnosticReport, IssueModel
from vlsi_verif.schemas.planning import VerificationPlanModel
from vlsi_verif.schemas.execution import ExecutableTestModel, SimulationResult
from vlsi_verif.schemas.knowledge import BaselineSpec, DeltaSpec, GoldenTestcase

# Legacy schemas (backward compat — pre-v1.2)
from vlsi_verif.schemas.legacy import (
    Priority,
    Testcase,
    AssertionTarget,
    CoverageGoal,
    VerificationPlan,
)

__all__ = [
    # rtl
    "PinModel",
    "CircuitTopologyModel",
    # diagnostics
    "IssueModel",
    "DiagnosticReport",
    # planning
    "VerificationPlanModel",
    # execution
    "ExecutableTestModel",
    "SimulationResult",
    # knowledge
    "BaselineSpec",
    "DeltaSpec",
    "GoldenTestcase",
    # legacy
    "Priority",
    "Testcase",
    "AssertionTarget",
    "CoverageGoal",
    "VerificationPlan",
]

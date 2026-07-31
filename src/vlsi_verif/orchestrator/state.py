"""NanoChip v1.2 pipeline state definition.

``NanoChipState`` is the typed dictionary threaded through every node of the
LangGraph state machine.  Each agent receives the full state and returns a
partial update that LangGraph merges back.

Organised by the 6 pipeline phases described in the architecture spec.
"""

from __future__ import annotations

from typing import Any, TypedDict


class NanoChipState(TypedDict, total=False):
    """Shared state for the 13-node NanoChip v1.2 verification pipeline.

    ``total=False`` means every field is optional — nodes only set the fields
    they own and LangGraph handles the merge.
    """

    # ── Phase 1: Ingestion & RTL Analysis ──────────────────────────────────
    rtl_paths: list[str]
    """Paths to input Verilog/SystemVerilog files."""

    spec_path: str
    """Path to the protocol specification PDF."""

    module_description: str
    """Free-text module description provided by the user."""

    protocol_target: str
    """Detected or user-specified protocol (e.g. 'AXI4', 'AHB')."""

    circuit_topology: dict[str, Any]
    """CircuitTopologyModel.model_dump() — deterministic AST output."""

    # ── Phase 2: Spec Knowledge Engine ─────────────────────────────────────
    baseline_exists: bool
    """Branch condition: True → Delta path, False → Full path."""

    baseline_spec: dict[str, Any] | None
    """Loaded baseline from Knowledge Base (None if first time)."""

    delta_spec: dict[str, Any] | None
    """Parsed delta modifications (None if Full path)."""

    merged_rules: dict[str, Any]
    """Final merged spec rules (baseline + delta, delta wins on conflict)."""

    # ── Phase 3: Diagnosis & Planning ──────────────────────────────────────
    diagnostic_report: dict[str, Any]
    """DiagnosticReport.model_dump() — gaps/violations from Smart Diff."""

    verification_plan: dict[str, Any]
    """VerificationPlanModel.model_dump() — the core deliverable."""

    requirement_checklist: list[str]
    """Formatted requirement checklist items."""

    # ── Phase 4: Human-in-the-Loop ─────────────────────────────────────────
    approved: bool
    """True if engineer approved the plan, False if rejected."""

    engineer_feedback: str
    """Engineer's comments when rejecting the plan."""

    revision_count: int
    """Number of plan revision cycles (rejected → revised)."""

    # ── Phase 5: Execution & Simulation ────────────────────────────────────
    executable_tests: list[dict[str, Any]]
    """List[ExecutableTestModel.model_dump()] — generated cocotb tests."""

    simulation_results: list[dict[str, Any]]
    """List[SimulationResult.model_dump()] — sandbox simulation outcomes."""

    # ── Phase 6: Quality Gate & Memory ─────────────────────────────────────
    self_correction_count: int
    """Number of self-correction retries attempted (max 3)."""

    golden_testcases: list[dict[str, Any]]
    """List[GoldenTestcase.model_dump()] — tests promoted by Quality Gate."""

    final_report: str
    """Formatted engineer verification report (Markdown)."""

    # ── Phase 7: Reporting & Presentation (Sprint 5) ───────────────────────
    pipeline_start_time: float
    """``time.monotonic()`` captured at ingestion — for duration tracking."""

    pipeline_duration_seconds: float
    """Total pipeline wall-clock time in seconds."""

    structured_report: dict[str, Any]
    """VerificationReport.model_dump() — machine-readable JSON report."""

    report_path: str
    """Path to the saved Markdown report file."""

    job_id: str
    """Unique job identifier for API tracking."""


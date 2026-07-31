"""Smoke tests — package imports, schemas, config, and graph compile.

No network/LLM/DB calls. Validates that the NanoChip v1.2 foundation
imports cleanly and all data contracts behave correctly.
"""

from __future__ import annotations

from vlsi_verif import __version__
from vlsi_verif.config import get_settings


# ---------------------------------------------------------------------------
# Core imports & version
# ---------------------------------------------------------------------------

def test_version() -> None:
    assert isinstance(__version__, str) and __version__
    assert __version__ == "1.2.0"


def test_settings_load_with_defaults() -> None:
    settings = get_settings()
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.gemini_pro_model == "gemini-2.5-pro"
    assert settings.planner_model  # legacy default still exists
    assert settings.specs_dir.name == "specs"
    assert settings.postgres_dsn.startswith("postgresql://")
    assert settings.iverilog_bin == "iverilog"
    assert settings.max_self_correction_retries == 3


# ---------------------------------------------------------------------------
# Legacy schemas (backward compatibility)
# ---------------------------------------------------------------------------

def test_legacy_verification_plan_roundtrips() -> None:
    """Existing VerificationPlan from schemas.py still works."""
    from vlsi_verif.schemas import Priority, Testcase, VerificationPlan

    plan = VerificationPlan(
        dut_name="johnson_counter",
        scope="Verify the 4-bit twisted-ring sequence and reset.",
        testcases=[
            Testcase(
                id="TC_JOHNSON_SEQ_01",
                title="Full period sequence",
                intent="Counter cycles through 2*WIDTH valid states.",
                priority=Priority.HIGH,
            )
        ],
    )
    dumped = plan.model_dump()
    assert dumped["dut_name"] == "johnson_counter"
    assert VerificationPlan(**dumped).testcases[0].priority is Priority.HIGH


# ---------------------------------------------------------------------------
# NanoChip v1.2 schemas
# ---------------------------------------------------------------------------

def test_pin_model() -> None:
    from vlsi_verif.schemas.rtl import PinModel
    pin = PinModel(name="AWVALID", direction="input", width="1")
    assert pin.name == "AWVALID"
    assert pin.direction == "input"


def test_circuit_topology_model() -> None:
    from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel
    topo = CircuitTopologyModel(
        module_name="axi4_slave_top",
        pins=[
            PinModel(name="ACLK", direction="input", width="1"),
            PinModel(name="AWADDR", direction="input", width="31:0"),
        ],
        parameters={"ADDR_WIDTH": "32", "DATA_WIDTH": "32"},
        submodules=["axi4_slave_write", "axi4_slave_read"],
    )
    dumped = topo.model_dump()
    assert dumped["module_name"] == "axi4_slave_top"
    assert len(dumped["pins"]) == 2
    assert dumped["parameters"]["ADDR_WIDTH"] == "32"
    rebuilt = CircuitTopologyModel(**dumped)
    assert rebuilt.submodules == ["axi4_slave_write", "axi4_slave_read"]


def test_diagnostic_report() -> None:
    from vlsi_verif.schemas.diagnostics import DiagnosticReport, IssueModel
    report = DiagnosticReport(
        status="FAIL",
        issues=[
            IssueModel(
                severity="CRITICAL",
                rule_id="AXI4-HANDSHAKE-01",
                description="AWVALID missing on slave interface",
                missing_signal="AWVALID",
            )
        ],
    )
    assert report.status == "FAIL"
    assert report.issues[0].severity == "CRITICAL"
    assert report.issues[0].missing_signal == "AWVALID"


def test_verification_plan_model() -> None:
    from vlsi_verif.schemas.planning import VerificationPlanModel
    plan = VerificationPlanModel(
        dut_name="axi4_slave_top",
        protocol="AXI4",
        checklist=["Verify AWVALID/AWREADY handshake"],
        test_cases_planned=["TC_BURST_INCR_01: 4-beat INCR burst write"],
        sva_assertions=["AWVALID must not depend on AWREADY"],
        coverage_goals=["All burst types exercised"],
    )
    dumped = plan.model_dump()
    assert dumped["protocol"] == "AXI4"
    assert len(dumped["checklist"]) == 1


def test_executable_test_model() -> None:
    from vlsi_verif.schemas.execution import ExecutableTestModel
    test = ExecutableTestModel(
        test_name="test_axi4_burst_write",
        target_simulator="icarus",
        python_code="import cocotb\n@cocotb.test()\nasync def test(dut): pass",
        makefile_code="SIM = icarus\nTOPLEVEL = axi4_slave_top",
    )
    assert test.target_simulator == "icarus"
    assert "cocotb" in test.python_code


def test_simulation_result() -> None:
    from vlsi_verif.schemas.execution import SimulationResult
    result = SimulationResult(
        status="FAIL",
        console_output="Error: syntax error at line 42",
        error_type="python_syntax",
        retry_count=1,
        detects_hw_bug=False,
    )
    assert result.status == "FAIL"
    assert result.error_type == "python_syntax"


def test_golden_testcase() -> None:
    from vlsi_verif.schemas.knowledge import GoldenTestcase
    golden = GoldenTestcase(
        test_name="golden_axi4_burst_01",
        topology_vector=[0.1, 0.2, 0.3],
        cocotb_code="# golden test code",
        dut_name="axi4_slave_top",
        protocol="AXI4",
        pass_rate=1.0,
        detects_hw_bug=True,
    )
    assert golden.pass_rate == 1.0
    assert golden.detects_hw_bug is True


def test_baseline_and_delta_spec() -> None:
    from vlsi_verif.schemas.knowledge import BaselineSpec, DeltaSpec
    baseline = BaselineSpec(
        protocol="AXI4",
        version="IHI0022C",
        signal_definitions=[{"name": "AWVALID", "direction": "input"}],
        protocol_rules=["VALID must not wait for READY"],
    )
    delta = DeltaSpec(
        base_protocol="AXI4",
        base_version="IHI0022C",
        modifications=[{"name": "CUSTOM_SIG", "direction": "output"}],
        overrides=["Custom handshake rule overrides base"],
    )
    assert baseline.protocol == delta.base_protocol
    assert len(delta.overrides) == 1


# ---------------------------------------------------------------------------
# Schema re-exports (backward compat + new schemas from same import)
# ---------------------------------------------------------------------------

def test_schemas_reexport() -> None:
    """All v1.2 schemas accessible from the schemas package."""
    from vlsi_verif.schemas import (
        PinModel,
        CircuitTopologyModel,
        IssueModel,
        DiagnosticReport,
        VerificationPlanModel,
        ExecutableTestModel,
        SimulationResult,
        BaselineSpec,
        DeltaSpec,
        GoldenTestcase,
    )
    # Just verify they're importable and are the right types
    assert PinModel.__name__ == "PinModel"
    assert CircuitTopologyModel.__name__ == "CircuitTopologyModel"
    assert GoldenTestcase.__name__ == "GoldenTestcase"


# ---------------------------------------------------------------------------
# Orchestrator — graph compiles
# ---------------------------------------------------------------------------

def test_graph_compiles() -> None:
    """The 13-node LangGraph state machine compiles without error."""
    from vlsi_verif.orchestrator.graph import build_graph
    graph = build_graph()
    assert graph is not None


def test_graph_stub_execution() -> None:
    """Run the graph end-to-end with stub nodes — no LLM/DB calls."""
    from vlsi_verif.orchestrator.graph import build_graph
    graph = build_graph()
    result = graph.invoke({
        "rtl_paths": ["hw/rtl/axi4_slave/axi4_slave_top.sv"],
        "spec_path": "data/specs/axi4_spec.pdf",
        "protocol_target": "AXI4",
        "module_description": "AXI4 memory-mapped slave",
        "self_correction_count": 0,
        "revision_count": 0,
    })
    assert "final_report" in result
    assert result["protocol_target"] == "AXI4"


# ---------------------------------------------------------------------------
# Pipeline state
# ---------------------------------------------------------------------------

def test_nanochip_state_typing() -> None:
    """NanoChipState TypedDict accepts all expected fields."""
    from vlsi_verif.orchestrator.state import NanoChipState
    state: NanoChipState = {
        "rtl_paths": ["test.sv"],
        "spec_path": "spec.pdf",
        "protocol_target": "AXI4",
        "approved": True,
        "self_correction_count": 0,
        "golden_testcases": [],
    }
    assert state["protocol_target"] == "AXI4"

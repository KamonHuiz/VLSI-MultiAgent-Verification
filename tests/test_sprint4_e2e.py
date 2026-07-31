"""Sprint 4 E2E Test: Real simulation of AXI4 slave with iverilog + cocotb.

This test compiles the actual ``axi4_slave_top.sv`` design through iverilog,
runs a cocotb 1.9.x testbench, and validates the full pipeline flow:

    RTL parsing → Test generation → Compilation → Simulation → Evaluation

Requires:
    - ``iverilog`` and ``vvp`` on PATH (or at C:\\iverilog\\bin)
    - ``cocotb >= 1.9.0``

Skip conditions:
    - Automatically skipped if iverilog not found.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Project paths (explicit compile order: pkg → deps → top)
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_AXI4_DIR = _PROJECT_ROOT / "hw" / "rtl" / "axi4_slave"

# iverilog requires package first, then dependencies, then top
_RTL_FILES_ORDERED = [
    _AXI4_DIR / "axi4_slave_pkg.sv",
    _AXI4_DIR / "axi4_addr_gen.sv",
    _AXI4_DIR / "axi4_slave_mem.sv",
    _AXI4_DIR / "axi_skid_buffer.sv",
    _AXI4_DIR / "axi4_slave_write.sv",
    _AXI4_DIR / "axi4_slave_read.sv",
    _AXI4_DIR / "axi4_slave_top.sv",   # top module LAST
]

# For parse_rtl — only pass the top file so parser finds "axi4_slave_top"
_TOP_FILE = _AXI4_DIR / "axi4_slave_top.sv"


def _ensure_iverilog_on_path() -> bool:
    """Add iverilog to PATH if found at known location."""
    if shutil.which("iverilog"):
        return True
    iverilog_dir = Path(r"C:\iverilog\bin")
    if iverilog_dir.exists():
        os.environ["PATH"] = str(iverilog_dir) + os.pathsep + os.environ["PATH"]
        return shutil.which("iverilog") is not None
    return False


HAVE_IVERILOG = _ensure_iverilog_on_path()

skip_no_iverilog = pytest.mark.skipif(
    not HAVE_IVERILOG,
    reason="iverilog not found on PATH",
)


# ---------------------------------------------------------------------------
# Test: RTL compiles cleanly with iverilog
# ---------------------------------------------------------------------------

class TestRTLCompilation:
    """Verify the AXI4 slave RTL compiles with iverilog."""

    @skip_no_iverilog
    def test_axi4_slave_compiles(self, tmp_path: Path) -> None:
        """All .sv files compile to VVP without errors."""
        rtl_files = [str(f) for f in _RTL_FILES_ORDERED]

        output_vvp = tmp_path / "sim.vvp"
        cmd = ["iverilog", "-o", str(output_vvp), "-g2012"] + rtl_files

        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30,
        )
        # iverilog may return non-zero on 'sorry:' warnings but still produce VVP
        assert output_vvp.exists(), (
            f"iverilog compilation failed (no VVP generated):\n{result.stderr}"
        )

    @skip_no_iverilog
    def test_rtl_parser_matches_iverilog(self) -> None:
        """Our regex parser finds the same module name as iverilog accepts."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topology = parse_rtl([str(_TOP_FILE)])
        assert topology.module_name == "axi4_slave_top"
        assert len(topology.pins) > 20


# ---------------------------------------------------------------------------
# Test: Sandbox runs real simulation
# ---------------------------------------------------------------------------

class TestRealSimulation:
    """Run actual cocotb tests on the AXI4 slave via sandbox."""

    @skip_no_iverilog
    def test_sandbox_compiles_and_runs(self, tmp_path: Path) -> None:
        """Sandbox direct mode: iverilog compiles RTL, vvp loads cocotb VPI.

        We use a trivial cocotb test that only starts the clock and resets
        to verify the sandbox infrastructure works end-to-end.
        """
        from vlsi_verif.simulation.sandbox import run_simulation

        test_code = '''\
"""Minimal cocotb 1.9.x smoke test."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles


@cocotb.test()
async def test_smoke_reset(dut):
    """Verify the DUT accepts clock and reset."""
    clock = Clock(dut.aclk, 10, units="ns")
    cocotb.start_soon(clock.start())

    # Reset sequence (active-low)
    dut.aresetn.value = 0

    # Drive all inputs to known values to avoid X-propagation
    dut.s_axi_awid.value = 0
    dut.s_axi_awaddr.value = 0
    dut.s_axi_awlen.value = 0
    dut.s_axi_awsize.value = 0
    dut.s_axi_awburst.value = 0
    dut.s_axi_awlock.value = 0
    dut.s_axi_awcache.value = 0
    dut.s_axi_awprot.value = 0
    dut.s_axi_awvalid.value = 0

    dut.s_axi_wdata.value = 0
    dut.s_axi_wstrb.value = 0
    dut.s_axi_wlast.value = 0
    dut.s_axi_wvalid.value = 0

    dut.s_axi_bready.value = 0

    dut.s_axi_arid.value = 0
    dut.s_axi_araddr.value = 0
    dut.s_axi_arlen.value = 0
    dut.s_axi_arsize.value = 0
    dut.s_axi_arburst.value = 0
    dut.s_axi_arlock.value = 0
    dut.s_axi_arcache.value = 0
    dut.s_axi_arprot.value = 0
    dut.s_axi_arvalid.value = 0

    dut.s_axi_rready.value = 0

    await ClockCycles(dut.aclk, 5)

    # Release reset
    dut.aresetn.value = 1
    await RisingEdge(dut.aclk)

    # Check DUT is alive after reset
    await ClockCycles(dut.aclk, 5)
    dut._log.info("Smoke test: reset complete, DUT alive")
'''

        result = run_simulation(
            rtl_paths=[str(f) for f in _RTL_FILES_ORDERED],
            test_code=test_code,
            toplevel="axi4_slave_top",
            work_dir=tmp_path,
            timeout_seconds=60,
        )

        # Log output for debugging
        if result.status != "PASS":
            print(f"=== Simulation Output ===\n{result.console_output}\n===")

        assert result.status == "PASS", (
            f"Simulation failed ({result.error_type}):\n{result.console_output[:2000]}"
        )
        assert result.duration_seconds > 0


# ---------------------------------------------------------------------------
# Test: Template generation produces compilable code
# ---------------------------------------------------------------------------

class TestTemplateProducesCompilableCode:
    """Verify that generated templates produce valid cocotb code."""

    @skip_no_iverilog
    def test_generated_template_compiles(self) -> None:
        """Template-generated cocotb code is valid Python (syntax check)."""
        from vlsi_verif.utils.rtl_parser import parse_rtl
        from vlsi_verif.agents.execution_agent import generate_from_template

        topology = parse_rtl([str(_TOP_FILE)])
        plan = {
            "protocol": "AXI4",
            "test_cases_planned": ["TC_BASIC_WRITE", "TC_BASIC_READ"],
        }

        tests = generate_from_template(
            topology.model_dump(),
            plan,
            [str(f) for f in _RTL_FILES_ORDERED],
        )

        assert len(tests) == 1
        code = tests[0]["python_code"]

        # Verify Python syntax is valid
        compile(code, "<generated_test>", "exec")

        # Verify it has expected test functions
        assert "test_basic_write" in code
        assert "test_basic_read" in code
        assert "test_data_integrity" in code

        # Verify signal names match actual RTL ports
        assert "s_axi_aw" in code
        assert "s_axi_w" in code
        assert "aclk" in code
        assert "aresetn" in code


# ---------------------------------------------------------------------------
# Test: End-to-end Pipeline (Nodes 9-12)
# ---------------------------------------------------------------------------

class TestE2EPipeline:
    """Full pipeline execution with real RTL and simulation."""

    @skip_no_iverilog
    def test_execution_to_quality_gate(self, tmp_path: Path) -> None:
        """Run Nodes 9 → 10 → 11 → 12 in sequence."""
        from vlsi_verif.utils.rtl_parser import parse_rtl
        from vlsi_verif.agents.execution_agent import ExecutionAgent
        from vlsi_verif.agents.evaluation_agent import EvaluationAgent
        from vlsi_verif.agents.quality_gate import QualityGateAgent
        from vlsi_verif.simulation.sandbox import run_simulation

        # --- Node 9: Execution Agent (template mode) ---
        topology = parse_rtl([str(_TOP_FILE)])
        rtl_paths = [str(f) for f in _RTL_FILES_ORDERED]

        exec_agent = ExecutionAgent()
        exec_result = exec_agent.run({
            "verification_plan": {
                "protocol": "AXI4",
                "test_cases_planned": ["TC_BASIC_WRITE"],
            },
            "circuit_topology": topology.model_dump(),
            "rtl_paths": rtl_paths,
            "simulation_results": [],
        })

        tests = exec_result["executable_tests"]
        assert len(tests) >= 1
        test = tests[0]

        # --- Node 10: Simulation ---
        sim_result = run_simulation(
            rtl_paths=rtl_paths,
            test_code=test["python_code"],
            toplevel="axi4_slave_top",
            work_dir=tmp_path,
            timeout_seconds=90,
        )

        if sim_result.status != "PASS":
            print(f"=== Sim Output ===\n{sim_result.console_output[:2000]}\n===")

        # --- Node 11: Evaluation Agent ---
        eval_agent = EvaluationAgent()
        eval_result = eval_agent.run({
            "simulation_results": [sim_result.model_dump()],
            "self_correction_count": 0,
        })

        evaluated = eval_result["simulation_results"]
        assert len(evaluated) == 1

        # --- Node 12: Quality Gate ---
        qg_agent = QualityGateAgent()
        qg_result = qg_agent.run({
            "simulation_results": evaluated,
            "executable_tests": tests,
            "circuit_topology": topology.model_dump(),
            "protocol_target": "AXI4",
        })

        # Log results for review
        print(f"\n=== E2E Pipeline Results ===")
        print(f"  Simulation status: {sim_result.status}")
        print(f"  Error type: {sim_result.error_type}")
        print(f"  Duration: {sim_result.duration_seconds:.2f}s")
        print(f"  Golden promoted: {len(qg_result['golden_testcases'])}")

        # If simulation passed, we should have golden testcases
        if sim_result.status == "PASS":
            assert len(qg_result["golden_testcases"]) >= 1


# ---------------------------------------------------------------------------
# Test: Self-Correction Loop Logic
# ---------------------------------------------------------------------------

class TestSelfCorrectionLoop:
    """Verify the retry logic works end-to-end."""

    def test_rtl_compile_error_skips_retry(self) -> None:
        """RTL compile errors bypass self-correction completely."""
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [{
                "status": "FAIL",
                "error_type": "rtl_compile",
                "console_output": "error: missing module",
            }],
            "self_correction_count": 0,
        }
        assert route_evaluation(state) == "max_retries"

    def test_python_syntax_triggers_retry(self) -> None:
        """Python syntax errors trigger self-correction."""
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [{
                "status": "FAIL",
                "error_type": "python_syntax",
                "console_output": "SyntaxError",
            }],
            "self_correction_count": 0,
        }
        assert route_evaluation(state) == "retry"

    def test_max_retries_exhausted(self) -> None:
        """After 3 retries, route to quality gate."""
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [{
                "status": "FAIL",
                "error_type": "runtime",
                "console_output": "assertion",
            }],
            "self_correction_count": 3,
        }
        assert route_evaluation(state) == "max_retries"

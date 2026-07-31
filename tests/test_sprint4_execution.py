"""Sprint 4 Tests: Cocotb Testbench Generator & Simulation Loop.

Tests for:
    - RAG-aware test generation (adaptive templates, signal detection)
    - Result parser (JUnit XML, console output)
    - Self-correction hints (error type → correction prompt)
    - Quality Gate (relaxed golden criteria)
    - Sandbox (simulation environment check)
    - E2E pipeline flow
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel
from vlsi_verif.schemas.execution import SimulationResult, ExecutableTestModel


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_axi4_topology() -> CircuitTopologyModel:
    """Create a realistic AXI4 slave topology."""
    pins = [
        PinModel(name="aclk", direction="input", width="1"),
        PinModel(name="aresetn", direction="input", width="1"),
        # AW channel
        PinModel(name="s_axi_awaddr", direction="input", width="31:0"),
        PinModel(name="s_axi_awlen", direction="input", width="7:0"),
        PinModel(name="s_axi_awsize", direction="input", width="2:0"),
        PinModel(name="s_axi_awburst", direction="input", width="1:0"),
        PinModel(name="s_axi_awvalid", direction="input", width="1"),
        PinModel(name="s_axi_awready", direction="output", width="1"),
        # W channel
        PinModel(name="s_axi_wdata", direction="input", width="31:0"),
        PinModel(name="s_axi_wstrb", direction="input", width="3:0"),
        PinModel(name="s_axi_wlast", direction="input", width="1"),
        PinModel(name="s_axi_wvalid", direction="input", width="1"),
        PinModel(name="s_axi_wready", direction="output", width="1"),
        # B channel
        PinModel(name="s_axi_bresp", direction="output", width="1:0"),
        PinModel(name="s_axi_bvalid", direction="output", width="1"),
        PinModel(name="s_axi_bready", direction="input", width="1"),
        # AR channel
        PinModel(name="s_axi_araddr", direction="input", width="31:0"),
        PinModel(name="s_axi_arlen", direction="input", width="7:0"),
        PinModel(name="s_axi_arsize", direction="input", width="2:0"),
        PinModel(name="s_axi_arburst", direction="input", width="1:0"),
        PinModel(name="s_axi_arvalid", direction="input", width="1"),
        PinModel(name="s_axi_arready", direction="output", width="1"),
        # R channel
        PinModel(name="s_axi_rdata", direction="output", width="31:0"),
        PinModel(name="s_axi_rresp", direction="output", width="1:0"),
        PinModel(name="s_axi_rlast", direction="output", width="1"),
        PinModel(name="s_axi_rvalid", direction="output", width="1"),
        PinModel(name="s_axi_rready", direction="input", width="1"),
    ]
    return CircuitTopologyModel(
        module_name="axi4_slave_top",
        pins=pins,
        parameters={"ADDR_WIDTH": "32", "DATA_WIDTH": "32"},
        submodules=["axi4_slave_write", "axi4_slave_read"],
    )


def _make_minimal_topology() -> CircuitTopologyModel:
    """Minimal topology without optional AXI signals (no awid, awlock, etc)."""
    pins = [
        PinModel(name="clk", direction="input", width="1"),
        PinModel(name="rst_n", direction="input", width="1"),
        PinModel(name="s_axi_awaddr", direction="input", width="15:0"),
        PinModel(name="s_axi_awvalid", direction="input", width="1"),
        PinModel(name="s_axi_awready", direction="output", width="1"),
        PinModel(name="s_axi_wdata", direction="input", width="31:0"),
        PinModel(name="s_axi_wvalid", direction="input", width="1"),
        PinModel(name="s_axi_wready", direction="output", width="1"),
        PinModel(name="s_axi_bresp", direction="output", width="1:0"),
        PinModel(name="s_axi_bvalid", direction="output", width="1"),
        PinModel(name="s_axi_bready", direction="input", width="1"),
    ]
    return CircuitTopologyModel(
        module_name="simple_slave",
        pins=pins,
        parameters={},
        submodules=[],
    )


# ---------------------------------------------------------------------------
# Test: Signal Detection
# ---------------------------------------------------------------------------

class TestSignalDetection:
    """Verify adaptive signal detection for templates."""

    def test_detect_clock_reset_standard(self) -> None:
        from vlsi_verif.agents.execution_agent import _detect_clock_reset

        topo = _make_axi4_topology()
        clock, reset = _detect_clock_reset([p.model_dump() for p in topo.pins])
        assert clock == "aclk"
        assert reset == "aresetn"

    def test_detect_clock_reset_nonstandard(self) -> None:
        from vlsi_verif.agents.execution_agent import _detect_clock_reset

        topo = _make_minimal_topology()
        clock, reset = _detect_clock_reset([p.model_dump() for p in topo.pins])
        assert clock == "clk"
        assert reset == "rst_n"

    def test_detect_axi_prefix(self) -> None:
        from vlsi_verif.agents.execution_agent import _detect_axi_prefix

        topo = _make_axi4_topology()
        prefixes = _detect_axi_prefix([p.model_dump() for p in topo.pins])
        assert prefixes["aw"] == "s_axi_aw"
        assert prefixes["w"] == "s_axi_w"
        assert prefixes["b"] == "s_axi_b"

    def test_optional_line_present(self) -> None:
        from vlsi_verif.agents.execution_agent import _optional_line

        topo = _make_axi4_topology()
        pins = [p.model_dump() for p in topo.pins]
        line = _optional_line(pins, "len", "s_axi_aw", "0")
        assert "s_axi_awlen" in line
        assert "not present" not in line

    def test_optional_line_missing(self) -> None:
        from vlsi_verif.agents.execution_agent import _optional_line

        topo = _make_minimal_topology()
        pins = [p.model_dump() for p in topo.pins]
        line = _optional_line(pins, "len", "s_axi_aw", "0")
        assert "not present" in line


# ---------------------------------------------------------------------------
# Test: Template Generation (Adaptive)
# ---------------------------------------------------------------------------

class TestTemplateGeneration:
    """Verify adaptive template generates valid cocotb code."""

    def test_full_topology_generates_3_tests(self) -> None:
        from vlsi_verif.agents.execution_agent import generate_from_template

        topo = _make_axi4_topology()
        plan = {"protocol": "AXI4", "test_cases_planned": []}
        tests = generate_from_template(
            topo.model_dump(), plan, ["fake.sv"],
        )
        assert len(tests) == 1
        code = tests[0]["python_code"]

        # Should have all 3 test functions
        assert "test_basic_write" in code
        assert "test_basic_read" in code
        assert "test_data_integrity" in code
        assert "reset_dut" in code

    def test_minimal_topology_skips_optional_signals(self) -> None:
        from vlsi_verif.agents.execution_agent import generate_from_template

        topo = _make_minimal_topology()
        plan = {"protocol": "AXI4", "test_cases_planned": []}
        tests = generate_from_template(
            topo.model_dump(), plan, ["fake.sv"],
        )
        code = tests[0]["python_code"]

        # Should NOT reference awid, awlock, awcache
        assert "awid" not in code.lower()
        assert "awlock" not in code.lower()
        assert "awcache" not in code.lower()

        # Should comment out missing optional signals
        assert "not present" in code

    def test_non_axi_generates_generic_test(self) -> None:
        from vlsi_verif.agents.execution_agent import generate_from_template

        topo = _make_minimal_topology()
        plan = {"protocol": "I2C", "test_cases_planned": []}
        tests = generate_from_template(
            topo.model_dump(), plan, ["fake.sv"],
        )
        code = tests[0]["python_code"]
        assert "test_clock_toggle" in code

    def test_makefile_generated(self) -> None:
        from vlsi_verif.agents.execution_agent import generate_from_template

        topo = _make_axi4_topology()
        plan = {"protocol": "AXI4"}
        tests = generate_from_template(
            topo.model_dump(), plan, ["path/to/design.sv"],
        )
        makefile = tests[0]["makefile_code"]
        assert "cocotb-config" in makefile
        assert "SIM ?= icarus" in makefile
        assert "axi4_slave_top" in makefile


# ---------------------------------------------------------------------------
# Test: Result Parser
# ---------------------------------------------------------------------------

class TestResultParser:
    """Verify JUnit XML and console output parsing."""

    def test_parse_junit_xml(self, tmp_path: Path) -> None:
        from vlsi_verif.simulation.result_parser import parse_junit_xml

        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <testsuites>
              <testsuite name="all" tests="3" failures="1" errors="0" time="2.5">
                <testcase name="test_basic_write" time="1.0"/>
                <testcase name="test_basic_read" time="0.5"/>
                <testcase name="test_data_integrity" time="1.0">
                  <failure message="Data mismatch">Expected 0xCAFEBABE</failure>
                </testcase>
              </testsuite>
            </testsuites>
        """)
        xml_path = tmp_path / "results.xml"
        xml_path.write_text(xml_content)

        result = parse_junit_xml(xml_path)
        assert result["test_count"] == 3
        assert result["pass_count"] == 2
        assert result["fail_count"] == 1
        assert result["duration_seconds"] == pytest.approx(2.5)
        assert len(result["failures"]) == 1
        assert "Data mismatch" in result["failures"][0]["message"]

    def test_parse_missing_xml(self, tmp_path: Path) -> None:
        from vlsi_verif.simulation.result_parser import parse_junit_xml

        result = parse_junit_xml(tmp_path / "nonexistent.xml")
        assert result["test_count"] == 0

    def test_parse_console_output_pass(self) -> None:
        from vlsi_verif.simulation.result_parser import parse_console_output

        console = "test_basic_write passed\ntest_basic_read passed\n"
        result = parse_console_output(console)
        assert result["pass_count"] == 2
        assert result["fail_count"] == 0
        assert result["error_type"] is None

    def test_parse_console_output_python_error(self) -> None:
        from vlsi_verif.simulation.result_parser import parse_console_output

        console = "SyntaxError: unexpected indent\n  File test_cocotb.py line 42"
        result = parse_console_output(console)
        assert result["error_type"] == "python_syntax"

    def test_build_simulation_result_pass(self, tmp_path: Path) -> None:
        from vlsi_verif.simulation.result_parser import build_simulation_result

        result = build_simulation_result(
            console_output="test_write passed\ntest_read passed",
            exit_code=0,
            duration_seconds=1.5,
        )
        assert result.status == "PASS"
        assert result.pass_count == 2
        assert result.duration_seconds == 1.5

    def test_build_simulation_result_with_junit(self, tmp_path: Path) -> None:
        from vlsi_verif.simulation.result_parser import build_simulation_result

        xml_content = '<testsuites><testsuite tests="2" failures="0" time="3.0"></testsuite></testsuites>'
        (tmp_path / "results.xml").write_text(xml_content)

        result = build_simulation_result(
            console_output="test passed\ntest passed",
            exit_code=0,
            work_dir=tmp_path,
        )
        assert result.test_count == 2
        assert result.duration_seconds == 3.0


# ---------------------------------------------------------------------------
# Test: Self-Correction
# ---------------------------------------------------------------------------

class TestSelfCorrection:
    """Verify error classification and correction hint generation."""

    def test_classify_python_syntax(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("SyntaxError: unexpected indent") == "python_syntax"
        assert classify_error("IndentationError: expected indent") == "python_syntax"

    def test_classify_cocotb_error(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("AttributeError: signal 'awid' not found on DUT") == "cocotb_error"

    def test_classify_rtl_compile(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("error: axi4_slave.sv:42: syntax error") == "rtl_compile"

    def test_classify_runtime(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("Traceback: AssertionError: expected OKAY") == "runtime"

    def test_rtl_compile_not_retryable(self) -> None:
        from vlsi_verif.agents.evaluation_agent import is_retryable

        assert is_retryable("python_syntax") is True
        assert is_retryable("cocotb_error") is True
        assert is_retryable("runtime") is True
        assert is_retryable("rtl_compile") is False

    def test_correction_hint_contains_guidance(self) -> None:
        from vlsi_verif.agents.evaluation_agent import build_correction_hint

        hint = build_correction_hint("python_syntax", "SyntaxError: line 10")
        assert "SYNTAX ERROR" in hint
        assert "indentation" in hint.lower()

        hint = build_correction_hint("cocotb_error", "AttributeError")
        assert "COCOTB" in hint

    def test_correction_hint_extracts_error_lines(self) -> None:
        from vlsi_verif.agents.evaluation_agent import build_correction_hint

        console = "OK\nOK\nTraceback: something\nAssertionError: bad\nOK"
        hint = build_correction_hint("runtime", console)
        assert "Traceback" in hint
        assert "AssertionError" in hint

    def test_evaluation_agent_generates_hints(self) -> None:
        from vlsi_verif.agents.evaluation_agent import EvaluationAgent

        agent = EvaluationAgent()
        result = agent.run({
            "simulation_results": [{
                "status": "FAIL",
                "console_output": "SyntaxError: invalid syntax",
                "error_type": None,
            }],
            "self_correction_count": 0,
        })

        evaluated = result["simulation_results"]
        assert len(evaluated) == 1
        assert evaluated[0]["error_type"] == "python_syntax"
        assert evaluated[0]["correction_hint"] != ""
        assert result["self_correction_count"] == 1

    def test_evaluation_no_retry_increment_on_rtl_compile(self) -> None:
        from vlsi_verif.agents.evaluation_agent import EvaluationAgent

        agent = EvaluationAgent()
        result = agent.run({
            "simulation_results": [{
                "status": "FAIL",
                "console_output": "error: design.sv:10: syntax error",
                "error_type": "rtl_compile",
            }],
            "self_correction_count": 0,
        })
        # Should NOT increment retry count for non-retryable errors
        assert result["self_correction_count"] == 0


# ---------------------------------------------------------------------------
# Test: Quality Gate (Relaxed)
# ---------------------------------------------------------------------------

class TestQualityGate:
    """Verify relaxed golden testcase promotion."""

    def test_pass_without_bug_detection_is_silver(self) -> None:
        from vlsi_verif.agents.quality_gate import QualityGateAgent

        agent = QualityGateAgent()
        result = agent.run({
            "simulation_results": [
                {"status": "PASS", "detects_hw_bug": False, "test_count": 3},
            ],
            "executable_tests": [
                {"test_name": "test_basic", "python_code": "# code"},
            ],
            "circuit_topology": {"module_name": "dut", "pins": []},
            "protocol_target": "AXI4",
        })

        golden = result["golden_testcases"]
        assert len(golden) == 1
        assert "silver" in golden[0]["test_name"]

    def test_pass_with_bug_detection_is_gold(self) -> None:
        from vlsi_verif.agents.quality_gate import QualityGateAgent

        agent = QualityGateAgent()
        result = agent.run({
            "simulation_results": [
                {"status": "PASS", "detects_hw_bug": True, "test_count": 3},
            ],
            "executable_tests": [
                {"test_name": "test_assertion", "python_code": "# code"},
            ],
            "circuit_topology": {"module_name": "dut", "pins": []},
            "protocol_target": "AXI4",
        })

        golden = result["golden_testcases"]
        assert len(golden) == 1
        assert "gold" in golden[0]["test_name"]

    def test_fail_not_promoted(self) -> None:
        from vlsi_verif.agents.quality_gate import QualityGateAgent

        agent = QualityGateAgent()
        result = agent.run({
            "simulation_results": [
                {"status": "FAIL", "detects_hw_bug": False},
            ],
            "executable_tests": [
                {"test_name": "test_fail", "python_code": "# code"},
            ],
            "circuit_topology": {"module_name": "dut", "pins": []},
            "protocol_target": "AXI4",
        })

        assert len(result["golden_testcases"]) == 0


# ---------------------------------------------------------------------------
# Test: Sandbox Environment
# ---------------------------------------------------------------------------

class TestSandbox:
    """Test sandbox simulation environment checks."""

    def test_check_simulation_environment(self) -> None:
        from vlsi_verif.simulation.sandbox import check_simulation_environment

        env = check_simulation_environment()
        assert "iverilog" in env
        assert "vvp" in env
        assert "make" in env
        assert "ready" in env

    def test_run_simulation_no_iverilog(self) -> None:
        """If iverilog not on PATH, should return ERROR with instructions."""
        import shutil
        from vlsi_verif.simulation.sandbox import run_simulation

        if shutil.which("iverilog"):
            pytest.skip("iverilog is available, cannot test missing scenario")

        result = run_simulation(
            rtl_paths=["fake.sv"],
            test_code="# test",
        )
        assert result.status == "ERROR"
        assert "iverilog" in result.console_output.lower()

    def test_makefile_generation(self) -> None:
        from vlsi_verif.simulation.sandbox import generate_makefile

        makefile = generate_makefile(
            rtl_paths=["design.sv", "pkg.sv"],
            toplevel="axi4_slave_top",
        )
        assert "SIM ?= icarus" in makefile
        assert "axi4_slave_top" in makefile
        assert "cocotb-config" in makefile
        assert "design.sv" in makefile


# ---------------------------------------------------------------------------
# Test: Execution Agent Integration
# ---------------------------------------------------------------------------

class TestExecutionAgent:
    """Test the full Execution Agent flow."""

    def test_agent_template_mode(self) -> None:
        """Agent generates tests via template when no API key."""
        from vlsi_verif.agents.execution_agent import ExecutionAgent

        agent = ExecutionAgent()
        topo = _make_axi4_topology()
        result = agent.run({
            "verification_plan": {
                "protocol": "AXI4",
                "test_cases_planned": ["TC_BASIC_WRITE"],
            },
            "circuit_topology": topo.model_dump(),
            "rtl_paths": ["fake.sv"],
            "simulation_results": [],
        })

        tests = result["executable_tests"]
        assert len(tests) >= 1
        assert "python_code" in tests[0]
        assert "makefile_code" in tests[0]

    def test_correction_prompt_builder(self) -> None:
        from vlsi_verif.agents.execution_agent import _build_correction_prompt

        failures = [{
            "error_type": "python_syntax",
            "console_output": "SyntaxError: invalid syntax at line 42",
        }]
        prompt = _build_correction_prompt(failures)
        assert "SELF-CORRECTION" in prompt
        assert "SYNTAX ERROR" in prompt
        assert "line 42" in prompt


# ---------------------------------------------------------------------------
# Test: SimulationResult Schema
# ---------------------------------------------------------------------------

class TestSimulationResultSchema:
    """Verify enhanced SimulationResult fields."""

    def test_new_fields_exist(self) -> None:
        result = SimulationResult(
            status="PASS",
            test_count=3,
            pass_count=3,
            fail_count=0,
            duration_seconds=2.5,
            correction_hint="",
        )
        assert result.test_count == 3
        assert result.pass_count == 3
        assert result.duration_seconds == 2.5

    def test_new_fields_default(self) -> None:
        result = SimulationResult(status="PASS")
        assert result.test_count == 0
        assert result.pass_count == 0
        assert result.fail_count == 0
        assert result.duration_seconds == 0.0
        assert result.correction_hint == ""


# ---------------------------------------------------------------------------
# Test: Route Evaluation (Graph)
# ---------------------------------------------------------------------------

class TestRouteEvaluation:
    """Verify graph routing logic."""

    def test_all_pass_routes_to_pass(self) -> None:
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [
                {"status": "PASS"},
            ],
            "self_correction_count": 0,
        }
        assert route_evaluation(state) == "pass"

    def test_retryable_failure_routes_to_retry(self) -> None:
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [
                {"status": "FAIL", "error_type": "python_syntax"},
            ],
            "self_correction_count": 0,
        }
        assert route_evaluation(state) == "retry"

    def test_rtl_compile_skips_retry(self) -> None:
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [
                {"status": "FAIL", "error_type": "rtl_compile"},
            ],
            "self_correction_count": 0,
        }
        assert route_evaluation(state) == "max_retries"

    def test_max_retries_routes_to_quality_gate(self) -> None:
        from vlsi_verif.orchestrator.graph import route_evaluation

        state = {
            "simulation_results": [
                {"status": "FAIL", "error_type": "runtime"},
            ],
            "self_correction_count": 3,
        }
        assert route_evaluation(state) == "max_retries"

"""Phase 2B tests — Gemini-powered agents (template fallback mode) + full pipeline.

Tests execution agent (cocotb generation), spec analyzers, quality gate,
plan packager formatting, and delta merge logic.
All tests run WITHOUT Gemini API key (template/regex fallback mode).
"""

from __future__ import annotations

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_AXI4_DIR = _PROJECT_ROOT / "hw" / "rtl" / "axi4_slave"
_TOP_FILE = _AXI4_DIR / "axi4_slave_top.sv"


# ---------------------------------------------------------------------------
# Execution Agent — cocotb generation (template mode)
# ---------------------------------------------------------------------------

class TestExecutionAgent:

    def test_template_generation_axi4(self) -> None:
        """Generate cocotb tests from templates for AXI4."""
        from vlsi_verif.agents.execution_agent import generate_from_template

        topology = {
            "module_name": "axi4_slave_top",
            "pins": [
                {"name": "aclk", "direction": "input", "width": "1"},
                {"name": "aresetn", "direction": "input", "width": "1"},
            ],
        }
        plan = {"protocol": "AXI4", "test_cases_planned": ["TC_BASIC_WRITE"]}

        tests = generate_from_template(topology, plan, ["hw/rtl/top.sv"])
        assert len(tests) == 1
        assert "cocotb" in tests[0]["python_code"]
        assert "test_basic_write" in tests[0]["python_code"]
        assert "test_basic_read" in tests[0]["python_code"]
        assert "test_data_integrity" in tests[0]["python_code"]
        assert "reset_dut" in tests[0]["python_code"]

    def test_template_makefile(self) -> None:
        """Makefile targets correct toplevel and includes cocotb."""
        from vlsi_verif.agents.execution_agent import generate_from_template

        tests = generate_from_template(
            {"module_name": "my_dut", "pins": []},
            {"protocol": ""},
            ["hw/my_dut.v"],
        )
        mk = tests[0]["makefile_code"]
        assert "TOPLEVEL = my_dut" in mk
        assert "SIM ?= icarus" in mk
        assert "cocotb-config" in mk

    def test_detect_clock_reset(self) -> None:
        """Clock/reset signal detection."""
        from vlsi_verif.agents.execution_agent import _detect_clock_reset

        pins = [
            {"name": "aclk", "direction": "input"},
            {"name": "aresetn", "direction": "input"},
        ]
        clock, reset = _detect_clock_reset(pins)
        assert clock == "aclk"
        assert reset == "aresetn"

    def test_execution_agent_run(self) -> None:
        """Full execution agent run (template mode, no Gemini key)."""
        from vlsi_verif.agents.execution_agent import ExecutionAgent

        agent = ExecutionAgent()
        result = agent.run({
            "verification_plan": {"protocol": "AXI4", "test_cases_planned": []},
            "circuit_topology": {
                "module_name": "test_dut",
                "pins": [{"name": "aclk", "direction": "input", "width": "1"}],
            },
            "rtl_paths": ["hw/rtl/test.sv"],
            "simulation_results": [],
        })
        assert "executable_tests" in result
        assert len(result["executable_tests"]) > 0


# ---------------------------------------------------------------------------
# Spec Analyzer — PDF extraction and regex parsing
# ---------------------------------------------------------------------------

class TestSpecAnalyzer:

    def test_extract_signals_regex(self) -> None:
        """Extract signal definitions from spec-like text."""
        from vlsi_verif.agents.spec_analyzer_full import extract_signals_regex

        text = """
        AWVALID Input 1 bit Write address valid
        AWREADY Output 1 bit Write address ready
        WDATA Input 32 bits Write data bus
        """
        signals = extract_signals_regex(text)
        names = {s["name"] for s in signals}
        assert "AWVALID" in names
        assert "AWREADY" in names
        assert "WDATA" in names

    def test_extract_rules_regex(self) -> None:
        """Extract protocol rules from spec-like text."""
        from vlsi_verif.agents.spec_analyzer_full import extract_rules_regex

        text = """
        The master must not wait for ARREADY before asserting ARVALID.
        The slave shall assert RVALID only after receiving a valid read address.
        Data should be stable when VALID is asserted.
        """
        rules = extract_rules_regex(text)
        assert len(rules) >= 2
        assert any("must" in r.lower() for r in rules)

    def test_spec_full_no_pdf(self) -> None:
        """Gracefully handle missing spec PDF."""
        from vlsi_verif.agents.spec_analyzer_full import SpecAnalyzerFull

        agent = SpecAnalyzerFull()
        result = agent.run({
            "spec_path": "",
            "protocol_target": "AXI4",
        })
        assert result["baseline_spec"]["protocol"] == "AXI4"
        assert "merged_rules" in result


# ---------------------------------------------------------------------------
# Spec Analyzer Delta — merge logic
# ---------------------------------------------------------------------------

class TestSpecDelta:

    def test_merge_specs_delta_wins(self) -> None:
        """Delta overrides baseline on signal name conflict."""
        from vlsi_verif.agents.spec_analyzer_delta import merge_specs

        baseline_sigs = [{"name": "AWVALID", "direction": "input", "width": "1"}]
        delta_sigs = [{"name": "AWVALID", "direction": "output", "width": "2"}]  # Override

        merged_sigs, _ = merge_specs(baseline_sigs, [], delta_sigs, [])
        awvalid = next(s for s in merged_sigs if s["name"] == "AWVALID")
        # Delta should win
        assert awvalid["direction"] == "output"
        assert awvalid["width"] == "2"

    def test_merge_rules_delta_first(self) -> None:
        """Delta rules take precedence over baseline."""
        from vlsi_verif.agents.spec_analyzer_delta import merge_specs

        _, merged_rules = merge_specs(
            [], ["Baseline rule about handshake timing."],
            [], ["Delta rule overriding handshake timing."],
        )
        assert len(merged_rules) == 2
        # Delta rule should be first
        assert "Delta" in merged_rules[0]

    def test_delta_agent_no_pdf(self) -> None:
        """Delta agent returns baseline as-is when no PDF."""
        from vlsi_verif.agents.spec_analyzer_delta import SpecAnalyzerDelta

        agent = SpecAnalyzerDelta()
        result = agent.run({
            "spec_path": "",
            "protocol_target": "AXI4",
            "baseline_spec": {
                "protocol": "AXI4",
                "version": "IHI0022C",
                "signal_definitions": [{"name": "TEST"}],
                "protocol_rules": ["Rule 1"],
            },
        })
        assert result["merged_rules"]["signal_definitions"] == [{"name": "TEST"}]


# ---------------------------------------------------------------------------
# Quality Gate
# ---------------------------------------------------------------------------

class TestQualityGate:

    def test_golden_promotion(self) -> None:
        """Promote tests that pass (Sprint 4: gold + silver tiers)."""
        from vlsi_verif.agents.quality_gate import QualityGateAgent

        agent = QualityGateAgent()
        result = agent.run({
            "simulation_results": [
                {"status": "PASS", "detects_hw_bug": True, "console_output": ""},
                {"status": "PASS", "detects_hw_bug": False, "console_output": ""},
                {"status": "FAIL", "detects_hw_bug": True, "console_output": ""},
            ],
            "executable_tests": [
                {"test_name": "test_a", "python_code": "code_a"},
                {"test_name": "test_b", "python_code": "code_b"},
                {"test_name": "test_c", "python_code": "code_c"},
            ],
            "circuit_topology": {"module_name": "dut", "pins": []},
            "protocol_target": "AXI4",
        })
        golden = result["golden_testcases"]
        # Sprint 4: PASS tests promoted (gold if detects_hw_bug, silver otherwise)
        assert len(golden) == 2  # test_a (gold) + test_b (silver), NOT test_c (FAIL)
        assert "test_a" in golden[0]["test_name"]
        assert "gold" in golden[0]["test_name"]
        assert "test_b" in golden[1]["test_name"]
        assert "silver" in golden[1]["test_name"]

    def test_no_golden_when_all_fail(self) -> None:
        """No golden testcases when all tests fail."""
        from vlsi_verif.agents.quality_gate import QualityGateAgent

        agent = QualityGateAgent()
        result = agent.run({
            "simulation_results": [{"status": "FAIL", "detects_hw_bug": False, "console_output": ""}],
            "executable_tests": [],
            "circuit_topology": {"module_name": "dut"},
            "protocol_target": "AXI4",
        })
        assert result["golden_testcases"] == []


# ---------------------------------------------------------------------------
# Plan Packager — formatting
# ---------------------------------------------------------------------------

class TestPlanPackager:

    def test_formatted_output(self) -> None:
        """Plan packager produces formatted checklist."""
        from vlsi_verif.agents.plan_packager import PlanPackagerAgent

        agent = PlanPackagerAgent()
        result = agent.run({
            "verification_plan": {
                "dut_name": "my_dut",
                "protocol": "AXI4",
                "test_cases_planned": ["TC_1: Test one", "TC_2: Test two"],
                "sva_assertions": ["SVA_1: Assert something"],
                "coverage_goals": ["Cover all burst types"],
                "risks": ["Low coverage risk"],
                "checklist": ["Check handshake"],
            },
            "diagnostic_report": {
                "status": "PASS",
                "issues": [],
                "topology_summary": "2 pins",
            },
            "circuit_topology": {
                "module_name": "my_dut",
                "pins": [{"name": "a"}, {"name": "b"}],
                "parameters": {},
                "submodules": [],
            },
        })
        checklist = result["requirement_checklist"]
        text = "\n".join(checklist)
        assert "my_dut" in text
        assert "AXI4" in text
        assert "TC_1" in text
        assert "SVA_1" in text


# ---------------------------------------------------------------------------
# End-to-end pipeline — full execution with cocotb generation
# ---------------------------------------------------------------------------

class TestFullPipeline:

    def test_pipeline_generates_tests(self) -> None:
        """Pipeline generates cocotb tests for AXI4 slave."""
        from vlsi_verif.orchestrator.graph import build_graph

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_TOP_FILE)],
            "spec_path": "",
            "protocol_target": "AXI4",
            "module_description": "AXI4 memory-mapped slave",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        # Verify cocotb tests were generated
        exec_tests = result["executable_tests"]
        assert len(exec_tests) > 0

        # Check the generated code quality
        code = exec_tests[0]["python_code"]
        assert "cocotb" in code
        assert "async" in code

        # Verify engineer report includes test info (Sprint 5: Markdown format)
        report = result["final_report"]
        assert "Tests Generated" in report
        assert "axi4_slave_top" in report


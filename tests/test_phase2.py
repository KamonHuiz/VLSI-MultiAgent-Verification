"""Phase 2 tests — real agent implementations against the AXI4 slave RTL.

Tests the complete pipeline with the actual AXI4 slave SystemVerilog files
in hw/rtl/axi4_slave/. No network/LLM/DB calls.
"""

from __future__ import annotations

from pathlib import Path

# Resolve project root (tests/ is one level down from repo root)
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_AXI4_DIR = _PROJECT_ROOT / "hw" / "rtl" / "axi4_slave"
_TOP_FILE = _AXI4_DIR / "axi4_slave_top.sv"


# ---------------------------------------------------------------------------
# RTL Parser — real SystemVerilog parsing
# ---------------------------------------------------------------------------

class TestRTLParser:
    """Test the regex-based SystemVerilog parser against real AXI4 RTL."""

    def test_parse_axi4_top(self) -> None:
        """Parse axi4_slave_top.sv and verify extracted topology."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_TOP_FILE)])

        assert topo.module_name == "axi4_slave_top"
        assert len(topo.pins) > 0, "Should extract at least some pins"

        # Verify key AXI4 signals are found
        pin_names = {p.name for p in topo.pins}
        for expected in ["aclk", "aresetn", "s_axi_awvalid", "s_axi_awready",
                         "s_axi_wdata", "s_axi_rdata", "s_axi_bvalid"]:
            assert expected in pin_names, f"Missing expected pin: {expected}"

    def test_parse_axi4_top_directions(self) -> None:
        """Verify signal directions are correctly extracted."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_TOP_FILE)])
        pin_map = {p.name: p for p in topo.pins}

        # Input signals
        for name in ["aclk", "aresetn", "s_axi_awvalid", "s_axi_wdata",
                      "s_axi_arvalid", "s_axi_bready", "s_axi_rready"]:
            if name in pin_map:
                assert pin_map[name].direction == "input", f"{name} should be input"

        # Output signals
        for name in ["s_axi_awready", "s_axi_wready", "s_axi_bvalid",
                      "s_axi_arready", "s_axi_rvalid", "s_axi_rdata"]:
            if name in pin_map:
                assert pin_map[name].direction == "output", f"{name} should be output"

    def test_parse_axi4_top_widths(self) -> None:
        """Verify bit widths are correctly extracted."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_TOP_FILE)])
        pin_map = {p.name: p for p in topo.pins}

        # Single-bit signals
        if "aclk" in pin_map:
            assert pin_map["aclk"].width == "1"
        if "s_axi_awvalid" in pin_map:
            assert pin_map["s_axi_awvalid"].width == "1"

    def test_parse_axi4_top_parameters(self) -> None:
        """Verify parameters are extracted."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_TOP_FILE)])

        assert "ADDR_WIDTH" in topo.parameters
        assert "DATA_WIDTH" in topo.parameters
        assert "ID_WIDTH" in topo.parameters
        assert "MEM_DEPTH" in topo.parameters

    def test_parse_axi4_top_submodules(self) -> None:
        """Verify submodule instantiations are detected."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_TOP_FILE)])

        sub_names = set(topo.submodules)
        assert "axi_skid_buffer" in sub_names, "Should detect axi_skid_buffer"
        assert "axi4_slave_mem" in sub_names, "Should detect axi4_slave_mem"
        assert "axi4_slave_write" in sub_names, "Should detect axi4_slave_write"
        assert "axi4_slave_read" in sub_names, "Should detect axi4_slave_read"

    def test_parse_all_modules(self) -> None:
        """Parse all .sv files in the AXI4 directory."""
        from vlsi_verif.utils.rtl_parser import parse_all_modules

        sv_files = sorted(_AXI4_DIR.glob("*.sv"))
        assert len(sv_files) >= 6, f"Expected ≥6 SV files, found {len(sv_files)}"

        modules = parse_all_modules([str(f) for f in sv_files])
        mod_names = {m.module_name for m in modules}

        # Should find all key modules (package doesn't have a module declaration)
        for expected in ["axi4_slave_top", "axi4_slave_write", "axi4_slave_read",
                         "axi4_slave_mem", "axi4_addr_gen", "axi_skid_buffer"]:
            assert expected in mod_names, f"Missing module: {expected}"

    def test_parse_nonexistent_file(self) -> None:
        """Raise FileNotFoundError for missing files."""
        import pytest
        from vlsi_verif.utils.rtl_parser import parse_rtl

        with pytest.raises(FileNotFoundError):
            parse_rtl(["nonexistent_file.sv"])

    def test_parse_empty_list(self) -> None:
        """Raise ValueError for empty file list."""
        import pytest
        from vlsi_verif.utils.rtl_parser import parse_rtl

        with pytest.raises(ValueError):
            parse_rtl([])


# ---------------------------------------------------------------------------
# Ingestion Agent — protocol detection
# ---------------------------------------------------------------------------

class TestIngestionAgent:

    def test_detect_axi4_from_rtl(self) -> None:
        """Detect AXI4 protocol from RTL signal patterns."""
        from vlsi_verif.agents.ingestion_agent import detect_protocol

        source = _TOP_FILE.read_text(encoding="utf-8")
        proto = detect_protocol(rtl_sources=[source])
        assert proto == "AXI4"

    def test_user_hint_overrides(self) -> None:
        """User-specified protocol takes priority."""
        from vlsi_verif.agents.ingestion_agent import detect_protocol

        proto = detect_protocol(rtl_sources=[], user_hint="AHB")
        assert proto == "AHB"

    def test_validate_inputs_missing_rtl(self) -> None:
        """Warning when no RTL files provided."""
        from vlsi_verif.agents.ingestion_agent import validate_inputs

        warnings = validate_inputs({"rtl_paths": []})
        assert any("no rtl" in w.lower() for w in warnings)

    def test_ingestion_agent_run(self) -> None:
        """Full ingestion agent run with AXI4 RTL."""
        from vlsi_verif.agents.ingestion_agent import IngestionAgent

        agent = IngestionAgent()
        result = agent.run({
            "rtl_paths": [str(_TOP_FILE)],
            "protocol_target": "AXI4",
        })
        assert result["protocol_target"] == "AXI4"


# ---------------------------------------------------------------------------
# Cross-Reference Agent — AXI4 compliance checking
# ---------------------------------------------------------------------------

class TestCrossReference:

    def test_axi4_compliance_pass(self) -> None:
        """AXI4 slave top should pass compliance (all required signals present)."""
        from vlsi_verif.utils.rtl_parser import parse_rtl
        from vlsi_verif.agents.cross_reference import check_axi4_compliance

        topo = parse_rtl([str(_TOP_FILE)])
        report = check_axi4_compliance(topo)

        # The AXI4 slave top has all required signals — should PASS
        assert report.status == "PASS", (
            f"Expected PASS but got FAIL with issues: "
            f"{[i.description for i in report.issues]}"
        )

    def test_axi4_compliance_missing_signal(self) -> None:
        """Detect missing required signal."""
        from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel
        from vlsi_verif.agents.cross_reference import check_axi4_compliance

        # Minimal topology — missing many required signals
        topo = CircuitTopologyModel(
            module_name="test_module",
            pins=[
                PinModel(name="aclk", direction="input", width="1"),
                PinModel(name="aresetn", direction="input", width="1"),
                PinModel(name="s_axi_awvalid", direction="input", width="1"),
                # Missing s_axi_awready → should trigger HANDSHAKE issue
            ],
        )
        report = check_axi4_compliance(topo)
        assert report.status == "FAIL"
        assert len(report.issues) > 0

    def test_cross_reference_agent_run(self) -> None:
        """Full cross-reference agent run."""
        from vlsi_verif.utils.rtl_parser import parse_rtl
        from vlsi_verif.agents.cross_reference import CrossReferenceAgent

        topo = parse_rtl([str(_TOP_FILE)])
        agent = CrossReferenceAgent()
        result = agent.run({
            "circuit_topology": topo.model_dump(),
            "protocol_target": "AXI4",
        })
        assert "diagnostic_report" in result
        assert result["diagnostic_report"]["status"] in ("PASS", "FAIL")


# ---------------------------------------------------------------------------
# Evaluation Agent — error classification
# ---------------------------------------------------------------------------

class TestEvaluationAgent:

    def test_classify_python_syntax_error(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("SyntaxError: invalid syntax at line 42") == "python_syntax"

    def test_classify_rtl_compile_error(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("error: axi4_slave_top.sv:18: syntax error") == "rtl_compile"

    def test_classify_cocotb_error(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("cocotb.result.TestFailure: assertion failed") == "cocotb_error"

    def test_classify_no_error(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error

        assert classify_error("All tests passed successfully") is None

    def test_hw_bug_detection(self) -> None:
        from vlsi_verif.agents.evaluation_agent import check_hw_bug_detection

        assert check_hw_bug_detection("Assertion failure detected on AWVALID")
        assert not check_hw_bug_detection("All tests passed, no issues found")


# ---------------------------------------------------------------------------
# Coverage Parser
# ---------------------------------------------------------------------------

class TestCoverageParser:

    def test_parse_passing_output(self) -> None:
        from vlsi_verif.simulation.coverage import parse_simulation_output

        result = parse_simulation_output("test_basic PASSED\ntest_burst PASSED", 0)
        assert result["status"] == "PASS"
        assert result["pass_count"] == 2

    def test_parse_failing_output(self) -> None:
        from vlsi_verif.simulation.coverage import parse_simulation_output

        result = parse_simulation_output("test_basic PASSED\ntest_burst FAILED", 1)
        assert result["status"] == "FAIL"
        assert result["fail_count"] == 1


# ---------------------------------------------------------------------------
# End-to-end pipeline with real AXI4 RTL
# ---------------------------------------------------------------------------

class TestEndToEnd:

    def test_full_pipeline_axi4(self) -> None:
        """Run the complete pipeline with real AXI4 RTL files."""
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

        # Verify key results
        assert result["protocol_target"] == "AXI4"

        # RTL was parsed
        topo = result["circuit_topology"]
        assert topo["module_name"] == "axi4_slave_top"
        assert len(topo["pins"]) > 20  # AXI4 has many signals

        # Cross-reference ran
        diag = result["diagnostic_report"]
        assert diag["status"] in ("PASS", "FAIL")
        assert diag["topology_summary"] != ""

        # Plan was generated
        plan = result["verification_plan"]
        assert plan["dut_name"] == "axi4_slave_top"
        assert plan["protocol"] == "AXI4"
        assert len(plan["test_cases_planned"]) > 0
        assert len(plan["sva_assertions"]) > 0

        # Report was generated (Sprint 5: now Markdown format)
        assert "Verification Report" in result["final_report"]
        assert "axi4_slave_top" in result["final_report"]


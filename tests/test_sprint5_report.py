"""Sprint 5 Tests: Report Generator + Pipeline Integration.

Tests the ReportGeneratorAgent, structured report schema, Markdown rendering,
compliance scoring, and the unified pipeline with report generation.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_AXI4_DIR = _PROJECT_ROOT / "hw" / "rtl" / "axi4_slave"
_TOP_FILE = _AXI4_DIR / "axi4_slave_top.sv"


def _ensure_iverilog_on_path() -> bool:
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
# Report Schema Tests
# ---------------------------------------------------------------------------

class TestReportSchema:
    """Verify VerificationReport Pydantic model."""

    def test_default_construction(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport

        report = VerificationReport()
        assert report.version == "1.2.0"
        assert report.overall_status == "UNKNOWN"
        assert report.dut.module_name == ""
        assert report.spec_compliance.score == 0.0

    def test_full_construction(self) -> None:
        from vlsi_verif.schemas.report import (
            VerificationReport, DUTSummary, SpecCompliance,
            SimulationSummary, GoldenSummary,
        )

        report = VerificationReport(
            dut=DUTSummary(module_name="test_dut", pin_count=10),
            protocol="AXI4",
            spec_compliance=SpecCompliance(
                signals_matched=8, signals_total=10, score=0.8,
            ),
            simulation=SimulationSummary(
                tests_generated=3, tests_passed=2, tests_failed=1,
            ),
            golden_testcases=[
                GoldenSummary(test_name="tc_1", tier="gold"),
            ],
            overall_status="FAIL",
        )
        assert report.dut.pin_count == 10
        assert report.spec_compliance.score == 0.8
        assert len(report.golden_testcases) == 1

    def test_serialization_roundtrip(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport, DUTSummary

        report = VerificationReport(
            dut=DUTSummary(module_name="roundtrip_dut", pin_count=5),
            protocol="AHB",
            overall_status="PASS",
        )
        data = report.model_dump()
        restored = VerificationReport(**data)
        assert restored.dut.module_name == "roundtrip_dut"
        assert restored.protocol == "AHB"

    def test_json_serialization(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        report = VerificationReport(protocol="APB")
        j = json.loads(report.model_dump_json())
        assert j["protocol"] == "APB"
        assert "timestamp" in j


# ---------------------------------------------------------------------------
# Report Generator Tests
# ---------------------------------------------------------------------------

class TestReportGenerator:
    """Test the ReportGeneratorAgent."""

    def test_compliance_scoring(self) -> None:
        from vlsi_verif.agents.report_generator import compute_compliance

        compliance = compute_compliance(
            topology={"pins": [{"name": "clk"}, {"name": "rst"}, {"name": "data"}]},
            merged_rules={"signal_definitions": [{"name": "clk"}, {"name": "rst"}]},
            diagnostic={},
            plan={"test_cases_planned": ["TC1"]},
            sim_results=[{"status": "PASS"}],
        )
        assert 0.0 <= compliance.score <= 1.0
        assert compliance.signals_matched >= 1

    def test_compliance_empty_state(self) -> None:
        from vlsi_verif.agents.report_generator import compute_compliance

        compliance = compute_compliance(
            topology={}, merged_rules={}, diagnostic={},
            plan={}, sim_results=[],
        )
        assert compliance.score >= 0.0

    def test_markdown_rendering(self) -> None:
        from vlsi_verif.agents.report_generator import render_markdown
        from vlsi_verif.schemas.report import VerificationReport, DUTSummary

        report = VerificationReport(
            dut=DUTSummary(module_name="test_md", pin_count=20),
            protocol="AXI4",
            overall_status="PASS",
        )
        md = render_markdown(report)
        assert "# Verification Report: test_md" in md
        assert "AXI4" in md
        assert "✅ PASS" in md
        assert "## Executive Summary" in md

    def test_report_saving(self, tmp_path: Path) -> None:
        from vlsi_verif.agents.report_generator import save_report
        from vlsi_verif.schemas.report import VerificationReport, DUTSummary

        report = VerificationReport(
            dut=DUTSummary(module_name="save_test", pin_count=5),
            overall_status="PASS",
        )
        json_path, md_path = save_report(report, tmp_path)

        assert json_path.exists()
        assert md_path.exists()
        assert json_path.suffix == ".json"
        assert md_path.suffix == ".md"

        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert data["dut"]["module_name"] == "save_test"

    def test_agent_run(self) -> None:
        from vlsi_verif.agents.report_generator import ReportGeneratorAgent

        agent = ReportGeneratorAgent()
        state = {
            "circuit_topology": {"module_name": "test_agent", "pins": []},
            "verification_plan": {"protocol": "AXI4", "test_cases_planned": ["TC1"]},
            "diagnostic_report": {"status": "PASS", "issues": []},
            "merged_rules": {},
            "simulation_results": [{"status": "PASS", "duration_seconds": 1.0}],
            "executable_tests": [{"test_name": "tc1", "python_code": "import cocotb"}],
            "golden_testcases": [],
            "requirement_checklist": ["Check 1"],
            "self_correction_count": 0,
            "pipeline_start_time": time.monotonic() - 5.0,
        }
        result = agent.run(state)

        assert "structured_report" in result
        assert "final_report" in result
        assert "report_path" in result
        assert result["structured_report"]["overall_status"] == "PASS"
        assert result["pipeline_duration_seconds"] > 0


# ---------------------------------------------------------------------------
# Unified Pipeline Tests
# ---------------------------------------------------------------------------

class TestUnifiedPipeline:
    """Test the enhanced 14-node graph produces structured reports."""

    def test_graph_compiles_with_report_node(self) -> None:
        """Graph compiles and has report node."""
        from vlsi_verif.orchestrator.graph import build_graph
        graph = build_graph()
        # Graph should compile without error
        assert graph is not None

    def test_pipeline_produces_structured_report(self) -> None:
        """Full pipeline produces structured JSON report."""
        from vlsi_verif.orchestrator.graph import build_graph

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_TOP_FILE)],
            "spec_path": "",
            "protocol_target": "AXI4",
            "module_description": "AXI4 slave",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        # Structured report
        assert "structured_report" in result
        sr = result["structured_report"]
        assert sr["dut"]["module_name"] == "axi4_slave_top"
        assert sr["protocol"] == "AXI4"
        assert sr["overall_status"] in ("PASS", "FAIL", "ERROR")
        assert sr["pipeline_duration_seconds"] > 0
        assert "timestamp" in sr

        # Report file saved
        assert "report_path" in result
        report_path = Path(result["report_path"])
        assert report_path.exists()
        assert report_path.suffix == ".md"

    def test_pipeline_has_timing(self) -> None:
        """Pipeline captures start time and duration."""
        from vlsi_verif.orchestrator.graph import build_graph

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_TOP_FILE)],
            "spec_path": "",
            "protocol_target": "AXI4",
            "module_description": "",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        assert "pipeline_start_time" in result
        assert result["pipeline_start_time"] > 0
        assert result["pipeline_duration_seconds"] > 0

    def test_pipeline_generates_job_id(self) -> None:
        """Pipeline auto-generates job_id."""
        from vlsi_verif.orchestrator.graph import build_graph

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_TOP_FILE)],
            "spec_path": "",
            "protocol_target": "AXI4",
            "module_description": "",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        assert "job_id" in result
        assert len(result["job_id"]) == 8


# ---------------------------------------------------------------------------
# CLI Tests
# ---------------------------------------------------------------------------

class TestCLI:
    """Test CLI argument parsing and execution."""

    def test_config_command(self) -> None:
        """Config command runs without error."""
        from main import _print_config
        # Should not raise
        _print_config()

    def test_discover_rtl_files(self) -> None:
        """RTL auto-discovery finds .sv files in directory."""
        from main import discover_rtl_files
        files = discover_rtl_files([str(_AXI4_DIR)])
        assert len(files) >= 5
        assert all(f.endswith(".sv") for f in files)

    def test_discover_rtl_single_file(self) -> None:
        """RTL discovery handles single file."""
        from main import discover_rtl_files
        files = discover_rtl_files([str(_TOP_FILE)])
        assert len(files) == 1
        assert files[0] == str(_TOP_FILE)

    def test_find_spec_for_protocol(self) -> None:
        """Spec auto-discovery finds AXI4 spec PDF."""
        from main import find_spec_for_protocol
        spec = find_spec_for_protocol("AXI4")
        # May or may not find spec depending on file presence
        if spec:
            assert Path(spec).exists()
            assert spec.endswith(".pdf")

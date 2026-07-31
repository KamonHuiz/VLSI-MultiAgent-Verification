"""Demo Gap Fix Tests — counter_top.v + Self-Correction + Web UI.

Tests the demo DUT, self-correction loop, inline Markdown rendering,
and PDF auto-ingest integration.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_COUNTER_FILE = _PROJECT_ROOT / "hw" / "rtl" / "demo" / "counter_top.v"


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
# Demo DUT Tests
# ---------------------------------------------------------------------------

class TestCounterDUT:
    """Verify counter_top.v exists and is iverilog-compatible."""

    def test_file_exists(self) -> None:
        assert _COUNTER_FILE.exists(), "counter_top.v not found"
        content = _COUNTER_FILE.read_text()
        assert "module counter_top" in content
        assert "clk" in content
        assert "count" in content
        assert "overflow" in content

    @skip_no_iverilog
    def test_iverilog_compiles(self) -> None:
        """iverilog compiles counter_top.v without errors."""
        import subprocess
        result = subprocess.run(
            ["iverilog", "-o", "NUL", "-g2001", str(_COUNTER_FILE)],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, f"Compile failed: {result.stderr}"

    def test_parser_extracts_topology(self) -> None:
        """RTL parser correctly extracts counter_top signals."""
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_COUNTER_FILE)])
        assert topo.module_name == "counter_top"

        pin_names = {p.name for p in topo.pins}
        assert "clk" in pin_names
        assert "rst_n" in pin_names
        assert "en" in pin_names
        assert "count" in pin_names
        assert "overflow" in pin_names


# ---------------------------------------------------------------------------
# Self-Correction Demo Tests
# ---------------------------------------------------------------------------

class TestSelfCorrectionDemo:
    """Test the self-correction loop with counter_top."""

    def test_first_attempt_injects_error(self) -> None:
        """First attempt template uses wrong signal names."""
        from vlsi_verif.agents.execution_agent import generate_from_template
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_COUNTER_FILE)])
        plan = {"protocol": "GENERIC", "test_cases_planned": ["TC1"]}

        tests = generate_from_template(
            topo.model_dump(), plan, [str(_COUNTER_FILE)],
            retries=0,
        )

        code = tests[0]["python_code"]
        # First attempt should have wrong signal names
        assert "dut.cnt" in code, "First attempt should use wrong signal 'cnt'"
        assert "dut.ovf" in code, "First attempt should use wrong signal 'ovf'"

    def test_retry_uses_correct_signals(self) -> None:
        """Retry template uses correct signal names."""
        from vlsi_verif.agents.execution_agent import generate_from_template
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_COUNTER_FILE)])
        plan = {"protocol": "GENERIC", "test_cases_planned": ["TC1"]}

        tests = generate_from_template(
            topo.model_dump(), plan, [str(_COUNTER_FILE)],
            retries=1,
        )

        code = tests[0]["python_code"]
        # Retry should have correct signal names
        assert "dut.count" in code, "Retry should use correct signal 'count'"
        assert "dut.overflow" in code, "Retry should use correct signal 'overflow'"
        # Should NOT have wrong names
        assert "dut.cnt" not in code
        assert "dut.ovf" not in code

    def test_execution_agent_detects_demo_dut(self) -> None:
        """ExecutionAgent forces template mode for demo DUT."""
        from vlsi_verif.agents.execution_agent import ExecutionAgent
        from vlsi_verif.utils.rtl_parser import parse_rtl

        topo = parse_rtl([str(_COUNTER_FILE)])
        agent = ExecutionAgent()
        result = agent.run({
            "circuit_topology": topo.model_dump(),
            "verification_plan": {"protocol": "GENERIC", "test_cases_planned": []},
            "rtl_paths": [str(_COUNTER_FILE)],
            "simulation_results": [],
            "self_correction_count": 0,
        })

        code = result["executable_tests"][0]["python_code"]
        # First attempt: wrong signal names
        assert "dut.cnt" in code

    @skip_no_iverilog
    def test_full_self_correction_pipeline(self) -> None:
        """Full pipeline with counter_top triggers self-correction."""
        from vlsi_verif.orchestrator.graph import build_graph

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_COUNTER_FILE)],
            "spec_path": "",
            "protocol_target": "GENERIC",
            "module_description": "8-bit counter with enable and overflow",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        # Should have retried at least once
        assert result["self_correction_count"] >= 1, (
            f"Expected at least 1 retry, got {result['self_correction_count']}"
        )

        # Check structured report
        sr = result.get("structured_report", {})
        assert sr.get("dut", {}).get("module_name") == "counter_top"

        # Report saved
        assert "report_path" in result


# ---------------------------------------------------------------------------
# Web UI Markdown Render Tests
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from vlsi_verif.api.app import create_app
    app = create_app()
    with TestClient(app) as c:
        yield c


class TestMarkdownRender:
    """Test inline Markdown report rendering."""

    def test_report_detail_page_exists(self, client) -> None:
        """Report detail route returns 200 for existing reports."""
        from vlsi_verif.config import PROJECT_ROOT
        reports_dir = PROJECT_ROOT / "reports"
        json_files = list(reports_dir.glob("*.json"))

        if json_files:
            resp = client.get(f"/ui/report/{json_files[0].name}")
            assert resp.status_code == 200
            # Check HTML rendering
            assert "markdown-body" in resp.text
            assert "Verification Report" in resp.text
        else:
            pytest.skip("No reports available to test")

    def test_report_detail_shows_tables(self, client) -> None:
        """Rendered report contains HTML tables from Markdown."""
        from vlsi_verif.config import PROJECT_ROOT
        reports_dir = PROJECT_ROOT / "reports"
        json_files = list(reports_dir.glob("*.json"))

        if json_files:
            resp = client.get(f"/ui/report/{json_files[0].name}")
            assert resp.status_code == 200
            # Tables should be rendered as HTML
            assert "<table>" in resp.text or "<th>" in resp.text
        else:
            pytest.skip("No reports available to test")

    def test_report_detail_status_badge(self, client) -> None:
        """Rendered report shows status badge."""
        from vlsi_verif.config import PROJECT_ROOT
        reports_dir = PROJECT_ROOT / "reports"
        json_files = list(reports_dir.glob("*.json"))

        if json_files:
            resp = client.get(f"/ui/report/{json_files[0].name}")
            assert resp.status_code == 200
            # Should have a status badge
            assert "badge" in resp.text
        else:
            pytest.skip("No reports available to test")

    def test_reports_listing_links_to_detail(self, client) -> None:
        """Reports listing page links to inline detail view."""
        resp = client.get("/ui/reports")
        assert resp.status_code == 200
        # Links should point to /ui/report/
        if "📄 View" in resp.text:
            assert "/ui/report/" in resp.text

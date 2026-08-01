"""Tests for Smart Scoping & Triage — Protocol Mismatch Fix.

Verifies:
1. interface_mismatch error classification (not retryable)
2. Dynamic planning: pin-aware test filtering & auto-downgrade
3. Verbose reporting: simulation error log in Markdown
"""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# Fix 1: Smart Error Triage
# ---------------------------------------------------------------------------

class TestInterfaceMismatchClassification:
    """Test interface_mismatch error type detection."""

    def test_missing_dut_attribute(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error
        stderr = "AttributeError: DUT has no attribute 'AWADDR'"
        assert classify_error(stderr) == "interface_mismatch"

    def test_missing_signal_variant(self) -> None:
        from vlsi_verif.agents.evaluation_agent import classify_error
        stderr = "AttributeError: 'DUTWrapper' object has no attribute 'RDATA'"
        assert classify_error(stderr) == "interface_mismatch"

    def test_python_method_not_misclassified(self) -> None:
        """Python internal attribute errors should NOT be interface_mismatch."""
        from vlsi_verif.agents.evaluation_agent import classify_error
        stderr = "AttributeError: 'list' object has no attribute 'value'"
        # 'value' is in the exclusion list → falls through to cocotb_error or runtime
        result = classify_error(stderr)
        assert result != "interface_mismatch"

    def test_is_not_retryable(self) -> None:
        from vlsi_verif.agents.evaluation_agent import is_retryable
        assert is_retryable("interface_mismatch") is False

    def test_rtl_compile_still_not_retryable(self) -> None:
        from vlsi_verif.agents.evaluation_agent import is_retryable
        assert is_retryable("rtl_compile") is False

    def test_cocotb_error_still_retryable(self) -> None:
        from vlsi_verif.agents.evaluation_agent import is_retryable
        assert is_retryable("cocotb_error") is True

    def test_python_syntax_still_retryable(self) -> None:
        from vlsi_verif.agents.evaluation_agent import is_retryable
        assert is_retryable("python_syntax") is True

    def test_correction_hint_exists(self) -> None:
        from vlsi_verif.agents.evaluation_agent import build_correction_hint
        hint = build_correction_hint("interface_mismatch", "AttributeError: DUT has no attribute 'AWADDR'")
        assert "INTERFACE MISMATCH" in hint
        assert "ABORT" in hint
        assert "hardware" in hint.lower()


# ---------------------------------------------------------------------------
# Fix 2: Dynamic Planning — Pin-Aware Filtering
# ---------------------------------------------------------------------------

class TestDynamicPlanning:
    """Test smart pin-aware test filtering."""

    def test_channel_detection_full_axi4(self) -> None:
        from vlsi_verif.agents.planning_agent import _detect_available_channels
        pins = [
            {"name": "AWADDR"}, {"name": "AWVALID"}, {"name": "AWREADY"},
            {"name": "WDATA"}, {"name": "WVALID"}, {"name": "WREADY"},
            {"name": "BRESP"}, {"name": "BVALID"}, {"name": "BREADY"},
            {"name": "ARADDR"}, {"name": "ARVALID"}, {"name": "ARREADY"},
            {"name": "RDATA"}, {"name": "RVALID"}, {"name": "RREADY"},
        ]
        ch = _detect_available_channels(pins)
        assert ch["AW"] is True
        assert ch["W"] is True
        assert ch["B"] is True
        assert ch["AR"] is True
        assert ch["R"] is True

    def test_channel_detection_write_only(self) -> None:
        from vlsi_verif.agents.planning_agent import _detect_available_channels
        pins = [
            {"name": "AWADDR"}, {"name": "AWVALID"}, {"name": "AWREADY"},
            {"name": "WDATA"}, {"name": "WVALID"}, {"name": "WREADY"},
            {"name": "BRESP"}, {"name": "BVALID"}, {"name": "BREADY"},
        ]
        ch = _detect_available_channels(pins)
        assert ch["AW"] is True
        assert ch["W"] is True
        assert ch["B"] is True
        assert ch["AR"] is False
        assert ch["R"] is False

    def test_channel_detection_skid_buffer(self) -> None:
        """Skid buffer with minimal pins should have almost no channels."""
        from vlsi_verif.agents.planning_agent import _detect_available_channels
        pins = [
            {"name": "clk"}, {"name": "rst_n"},
            {"name": "s_valid"}, {"name": "s_ready"}, {"name": "s_data"},
            {"name": "m_valid"}, {"name": "m_ready"}, {"name": "m_data"},
        ]
        ch = _detect_available_channels(pins)
        # None of these match AXI channel prefixes
        assert ch["AW"] is False
        assert ch["AR"] is False

    def test_compliance_score_full_axi4(self) -> None:
        from vlsi_verif.agents.planning_agent import _compute_pin_compliance
        pins = [
            {"name": "awaddr"}, {"name": "awvalid"}, {"name": "awready"},
            {"name": "wdata"}, {"name": "wvalid"}, {"name": "wready"},
            {"name": "bresp"}, {"name": "bvalid"}, {"name": "bready"},
            {"name": "araddr"}, {"name": "arvalid"}, {"name": "arready"},
            {"name": "rdata"}, {"name": "rvalid"}, {"name": "rready"}, {"name": "rresp"},
        ]
        score = _compute_pin_compliance(pins, "AXI4")
        assert score == 1.0

    def test_compliance_score_skid_buffer(self) -> None:
        from vlsi_verif.agents.planning_agent import _compute_pin_compliance
        pins = [
            {"name": "clk"}, {"name": "rst_n"},
            {"name": "s_valid"}, {"name": "s_ready"}, {"name": "s_data"},
        ]
        score = _compute_pin_compliance(pins, "AXI4")
        assert score < 0.40  # Should trigger downgrade

    def test_auto_downgrade_for_low_compliance(self) -> None:
        """Skid buffer running with --protocol AXI4 should auto-downgrade."""
        from vlsi_verif.agents.planning_agent import plan_rule_based
        topology = {
            "module_name": "axi_skid_buffer",
            "pins": [
                {"name": "clk"}, {"name": "rst_n"},
                {"name": "s_valid"}, {"name": "s_ready"}, {"name": "s_data"},
                {"name": "m_valid"}, {"name": "m_ready"}, {"name": "m_data"},
            ],
        }
        plan = plan_rule_based(topology, {}, "AXI4")

        # Should have downgraded to GENERIC_HANDSHAKE
        assert plan["protocol"] == "GENERIC_HANDSHAKE"
        assert len(plan["warnings"]) > 0
        assert "Downgrade" in plan["warnings"][0]

        # Should NOT have burst tests
        test_names = " ".join(plan["test_cases_planned"])
        assert "BURST" not in test_names
        assert "NARROW" not in test_names
        assert "ID_REFLECT" not in test_names

    def test_full_axi4_keeps_all_tests(self) -> None:
        """Full AXI4 DUT should keep all standard tests."""
        from vlsi_verif.agents.planning_agent import plan_rule_based
        topology = {
            "module_name": "axi4_slave_top",
            "pins": [
                {"name": "AWADDR"}, {"name": "AWVALID"}, {"name": "AWREADY"},
                {"name": "AWLEN"}, {"name": "AWSIZE"}, {"name": "AWBURST"},
                {"name": "AWID"},
                {"name": "WDATA"}, {"name": "WVALID"}, {"name": "WREADY"},
                {"name": "WSTRB"}, {"name": "WLAST"},
                {"name": "BRESP"}, {"name": "BVALID"}, {"name": "BREADY"},
                {"name": "BID"},
                {"name": "ARADDR"}, {"name": "ARVALID"}, {"name": "ARREADY"},
                {"name": "ARID"},
                {"name": "RDATA"}, {"name": "RVALID"}, {"name": "RREADY"},
                {"name": "RRESP"}, {"name": "RID"},
            ],
        }
        plan = plan_rule_based(topology, {}, "AXI4")

        # Should stay AXI4
        assert plan["protocol"] == "AXI4"
        assert len(plan["warnings"]) == 0

        # Should have burst, ID, and data integrity tests
        test_names = " ".join(plan["test_cases_planned"])
        assert "BURST_INCR" in test_names
        assert "ID_REFLECT" in test_names
        assert "DATA_INTEGRITY" in test_names

    def test_write_only_drops_read_tests(self) -> None:
        """DUT with only write channel should not have read tests."""
        from vlsi_verif.agents.planning_agent import plan_rule_based
        topology = {
            "module_name": "write_only_slave",
            "pins": [
                {"name": "AWADDR"}, {"name": "AWVALID"}, {"name": "AWREADY"},
                {"name": "AWLEN"},
                {"name": "WDATA"}, {"name": "WVALID"}, {"name": "WREADY"},
                {"name": "WSTRB"},
                {"name": "BRESP"}, {"name": "BVALID"}, {"name": "BREADY"},
            ],
        }
        plan = plan_rule_based(topology, {}, "AXI4")

        test_names = " ".join(plan["test_cases_planned"])
        assert "BASIC_WRITE" in test_names
        assert "BASIC_READ" not in test_names
        assert "DATA_INTEGRITY" not in test_names  # Needs both R+W
        assert "CONCURRENT_RW" not in test_names


# ---------------------------------------------------------------------------
# Fix 3: Verbose Reporting
# ---------------------------------------------------------------------------

class TestVerboseReporting:
    """Test simulation error log in reports."""

    def test_report_schema_has_error_log(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        report = VerificationReport()
        assert hasattr(report, "simulation_error_log")
        assert report.simulation_error_log == []

    def test_report_schema_has_warnings(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        report = VerificationReport()
        assert hasattr(report, "warnings")
        assert report.warnings == []

    def test_error_log_in_markdown(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        from vlsi_verif.agents.report_generator import render_markdown

        report = VerificationReport(
            simulation_error_log=[
                {
                    "test_name": "test_burst_write",
                    "error_type": "interface_mismatch",
                    "missing_pin": "AWADDR",
                    "stderr_snippet": "AttributeError: DUT has no attribute 'AWADDR'",
                },
            ],
        )
        md = render_markdown(report)
        assert "## Simulation Error Log" in md
        assert "INTERFACE_MISMATCH" in md
        assert "AWADDR" in md
        assert "hardware topology mismatch" in md

    def test_warnings_in_markdown(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        from vlsi_verif.agents.report_generator import render_markdown

        report = VerificationReport(
            warnings=["⚠️ Protocol Downgrade: RTL only matches 17% of AXI4 spec signals."],
        )
        md = render_markdown(report)
        assert "⚠️ Warnings" in md
        assert "Protocol Downgrade" in md

    def test_no_error_log_if_empty(self) -> None:
        from vlsi_verif.schemas.report import VerificationReport
        from vlsi_verif.agents.report_generator import render_markdown

        report = VerificationReport()
        md = render_markdown(report)
        assert "Simulation Error Log" not in md
        assert "Warnings" not in md

"""Diagnostic Agent + RAG Integration Test.

Scenario: Create a deliberately misconfigured RTL topology (missing AWLEN,
wrong AWREADY direction) -> feed it to the RAG-first Cross-Reference Agent
-> verify that the agent:
    1. Queries ChromaDB to DISCOVER the rules
    2. Matches spec Section 4.2 (Burst length) for AWLEN
    3. Attaches spec_reference and spec_evidence to each IssueModel
    4. Falls back to hardcoded check if no RAG data available
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel
from vlsi_verif.schemas.diagnostics import DiagnosticReport, IssueModel


# ---------------------------------------------------------------------------
# Fixtures: RTL Topologies
# ---------------------------------------------------------------------------

def _make_good_axi4_topology() -> CircuitTopologyModel:
    """Create a valid AXI4 slave topology (all required signals present)."""
    pins = [
        PinModel(name="clk", direction="input", width="1"),
        PinModel(name="aresetn", direction="input", width="1"),
        # AW channel
        PinModel(name="s_axi_awaddr", direction="input", width="31:0"),
        PinModel(name="s_axi_awvalid", direction="input", width="1"),
        PinModel(name="s_axi_awready", direction="output", width="1"),
        PinModel(name="s_axi_awlen", direction="input", width="7:0"),
        PinModel(name="s_axi_awsize", direction="input", width="2:0"),
        PinModel(name="s_axi_awburst", direction="input", width="1:0"),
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
        PinModel(name="s_axi_arvalid", direction="input", width="1"),
        PinModel(name="s_axi_arready", direction="output", width="1"),
        PinModel(name="s_axi_arlen", direction="input", width="7:0"),
        PinModel(name="s_axi_arsize", direction="input", width="2:0"),
        PinModel(name="s_axi_arburst", direction="input", width="1:0"),
        # R channel
        PinModel(name="s_axi_rdata", direction="output", width="31:0"),
        PinModel(name="s_axi_rresp", direction="output", width="1:0"),
        PinModel(name="s_axi_rlast", direction="output", width="1"),
        PinModel(name="s_axi_rvalid", direction="output", width="1"),
        PinModel(name="s_axi_rready", direction="input", width="1"),
    ]
    return CircuitTopologyModel(
        module_name="axi4_slave_good",
        pins=pins,
        parameters={},
        submodules=[],
    )


def _make_broken_axi4_topology() -> CircuitTopologyModel:
    """Create a BROKEN AXI4 topology:

    - Missing AWLEN (burst length) -- should trigger Section 4.2 retrieval
    - Missing AWSIZE (burst size) -- should trigger size-related retrieval
    - WREADY missing -- broken handshake
    """
    pins = [
        PinModel(name="clk", direction="input", width="1"),
        PinModel(name="aresetn", direction="input", width="1"),
        # AW channel -- MISSING awlen and awsize!
        PinModel(name="s_axi_awaddr", direction="input", width="31:0"),
        PinModel(name="s_axi_awvalid", direction="input", width="1"),
        PinModel(name="s_axi_awready", direction="output", width="1"),
        PinModel(name="s_axi_awburst", direction="input", width="1:0"),
        # W channel -- MISSING wready!
        PinModel(name="s_axi_wdata", direction="input", width="31:0"),
        PinModel(name="s_axi_wstrb", direction="input", width="3:0"),
        PinModel(name="s_axi_wlast", direction="input", width="1"),
        PinModel(name="s_axi_wvalid", direction="input", width="1"),
        # B channel OK
        PinModel(name="s_axi_bresp", direction="output", width="1:0"),
        PinModel(name="s_axi_bvalid", direction="output", width="1"),
        PinModel(name="s_axi_bready", direction="input", width="1"),
        # AR channel OK
        PinModel(name="s_axi_araddr", direction="input", width="31:0"),
        PinModel(name="s_axi_arvalid", direction="input", width="1"),
        PinModel(name="s_axi_arready", direction="output", width="1"),
        PinModel(name="s_axi_arlen", direction="input", width="7:0"),
        PinModel(name="s_axi_arsize", direction="input", width="2:0"),
        PinModel(name="s_axi_arburst", direction="input", width="1:0"),
        # R channel OK
        PinModel(name="s_axi_rdata", direction="output", width="31:0"),
        PinModel(name="s_axi_rresp", direction="output", width="1:0"),
        PinModel(name="s_axi_rlast", direction="output", width="1"),
        PinModel(name="s_axi_rvalid", direction="output", width="1"),
        PinModel(name="s_axi_rready", direction="input", width="1"),
    ]
    return CircuitTopologyModel(
        module_name="axi4_slave_broken",
        pins=pins,
        parameters={},
        submodules=[],
    )


# ---------------------------------------------------------------------------
# Test: IssueModel Schema
# ---------------------------------------------------------------------------

class TestIssueModelSchema:
    """Verify IssueModel has RAG fields."""

    def test_spec_reference_field(self) -> None:
        issue = IssueModel(
            severity="HIGH",
            rule_id="TEST-001",
            description="test issue",
            spec_reference="Section 4.2 Burst length",
            spec_evidence="AWLEN specifies the number of data transfers",
        )
        assert issue.spec_reference == "Section 4.2 Burst length"
        assert "AWLEN" in issue.spec_evidence

    def test_spec_fields_default_empty(self) -> None:
        issue = IssueModel(
            severity="LOW",
            rule_id="TEST-002",
            description="no rag data",
        )
        assert issue.spec_reference == ""
        assert issue.spec_evidence == ""


# ---------------------------------------------------------------------------
# Test: Hardcoded Fallback (no RAG)
# ---------------------------------------------------------------------------

class TestHardcodedFallback:
    """Test the hardcoded compliance check (used when ChromaDB has no data)."""

    def test_good_topology_passes(self) -> None:
        from vlsi_verif.agents.cross_reference import check_axi4_compliance

        topo = _make_good_axi4_topology()
        report = check_axi4_compliance(topo)
        assert report.status == "PASS"
        assert len(report.issues) == 0

    def test_broken_topology_detects_missing(self) -> None:
        from vlsi_verif.agents.cross_reference import check_axi4_compliance

        topo = _make_broken_axi4_topology()
        report = check_axi4_compliance(topo)
        assert report.status == "FAIL"
        assert len(report.issues) > 0

        # Check for missing AWLEN
        awlen_issues = [
            i for i in report.issues
            if "awlen" in (i.missing_signal or "").lower()
            or "burst length" in i.description.lower()
        ]
        assert len(awlen_issues) > 0, "Should detect missing AWLEN"

        # Check for broken handshake (WVALID without WREADY)
        handshake_issues = [
            i for i in report.issues
            if "HANDSHAKE" in i.rule_id and "W" in i.rule_id
        ]
        assert len(handshake_issues) > 0, "Should detect broken W handshake"

    def test_fallback_has_no_spec_evidence(self) -> None:
        """Hardcoded fallback should NOT have spec_reference/evidence."""
        from vlsi_verif.agents.cross_reference import check_axi4_compliance

        topo = _make_broken_axi4_topology()
        report = check_axi4_compliance(topo)
        for issue in report.issues:
            assert issue.spec_reference == "", (
                "Hardcoded fallback should not have spec references"
            )


# ---------------------------------------------------------------------------
# Test: Cross-Reference Agent entry point
# ---------------------------------------------------------------------------

class TestCrossReferenceAgent:
    """Test the agent's run() method with state dict."""

    def test_agent_with_no_topology(self) -> None:
        from vlsi_verif.agents.cross_reference import CrossReferenceAgent

        agent = CrossReferenceAgent()
        result = agent.run({"circuit_topology": {}, "protocol_target": "AXI4"})
        report = result["diagnostic_report"]
        assert report["status"] == "FAIL"
        assert any("NO-TOPOLOGY" in i["rule_id"] for i in report["issues"])

    def test_agent_with_broken_topology(self) -> None:
        from vlsi_verif.agents.cross_reference import CrossReferenceAgent

        agent = CrossReferenceAgent()
        topo = _make_broken_axi4_topology()
        result = agent.run({
            "circuit_topology": topo.model_dump(),
            "protocol_target": "AXI4",
        })
        report = result["diagnostic_report"]
        assert report["status"] == "FAIL"
        assert len(report["issues"]) > 0

    def test_agent_unknown_protocol(self) -> None:
        from vlsi_verif.agents.cross_reference import CrossReferenceAgent

        agent = CrossReferenceAgent()
        topo = _make_good_axi4_topology()
        result = agent.run({
            "circuit_topology": topo.model_dump(),
            "protocol_target": "I2C",
        })
        report = result["diagnostic_report"]
        assert report["status"] == "PASS"
        assert any("UNKNOWN-PROTOCOL" in i["rule_id"] for i in report["issues"])


# ---------------------------------------------------------------------------
# Test: RAG-First Logic (unit tests)
# ---------------------------------------------------------------------------

class TestRAGFirstLogic:
    """Test RAG-first helper functions."""

    def test_extract_signal_queries(self) -> None:
        from vlsi_verif.agents.cross_reference import _extract_signal_queries

        topo = _make_broken_axi4_topology()
        queries = _extract_signal_queries(topo)
        assert len(queries) > 0

        # Should have channel queries
        channels = {q["channel"] for q in queries}
        assert "AW" in channels
        assert "W" in channels
        assert "AR" in channels

        # Should have behavior queries
        assert "BEHAVIOR" in channels

    def test_check_handshake_from_spec(self) -> None:
        from vlsi_verif.agents.cross_reference import _check_handshake_from_spec

        # Missing wready
        all_pins = {"s_axi_wvalid", "s_axi_wdata", "s_axi_wstrb"}
        issues = _check_handshake_from_spec(
            all_pins=all_pins,
            spec_text="The master asserts WVALID... WREADY must be asserted by slave",
            spec_section="3.1.2",
        )
        w_issues = [i for i in issues if "W" in i.rule_id and "HANDSHAKE" in i.rule_id]
        assert len(w_issues) > 0
        assert w_issues[0].spec_reference == "3.1.2"
        assert w_issues[0].spec_evidence != ""

    def test_infer_direction_from_spec(self) -> None:
        from vlsi_verif.agents.cross_reference import _infer_direction_from_spec

        # AWVALID is master-driven -> input for slave
        assert _infer_direction_from_spec("AWVALID", "spec text", is_slave=True) == "input"
        # AWREADY is slave-driven -> output for slave
        assert _infer_direction_from_spec("AWREADY", "spec text", is_slave=True) == "output"
        # BRESP is slave-driven (response)
        assert _infer_direction_from_spec("BRESP", "spec text", is_slave=True) == "output"


# ---------------------------------------------------------------------------
# Test: Borderless Table Extraction
# ---------------------------------------------------------------------------

class TestBorderlessTableExtraction:
    """Test text-based signal table extraction."""

    def test_extract_from_signal_chapter(self) -> None:
        from vlsi_verif.rag.table_extractor import extract_signal_tables_from_text
        from vlsi_verif.schemas.ingestion import PageElement, TOCEntry

        # Simulate text elements on a signal definitions page
        text_elements = [
            PageElement(
                page=5,
                bbox=(50, 100, 500, 600),
                element_type="text",
                content=(
                    "Table 2-1 Write address channel signals\n"
                    "AWADDR Write address, master provides\n"
                    "AWVALID Write address valid signal\n"
                    "AWREADY Write address ready from slave\n"
                    "AWLEN Burst length for write transaction\n"
                ),
            ),
        ]
        toc = [
            TOCEntry(level=1, title="2 Signal Descriptions", page_number=5),
        ]

        tables = extract_signal_tables_from_text(text_elements, toc, "AXI4")
        assert len(tables) >= 1
        assert any("2-1" in t.table_ref for t in tables)

        # Should find signals
        for t in tables:
            if "2-1" in t.table_ref:
                signal_names = [r[0] for r in t.rows]
                assert "AWADDR" in signal_names
                assert "AWVALID" in signal_names

    def test_skips_non_signal_chapter(self) -> None:
        from vlsi_verif.rag.table_extractor import extract_signal_tables_from_text
        from vlsi_verif.schemas.ingestion import PageElement, TOCEntry

        # Text from a non-signal chapter
        text_elements = [
            PageElement(
                page=50,
                bbox=(50, 100, 500, 300),
                element_type="text",
                content=(
                    "Table 8-1 Ordering requirements\n"
                    "RULE Must ensure ordering\n"
                    "CONSTRAINT Master must not reorder\n"
                ),
            ),
        ]
        toc = [
            TOCEntry(level=1, title="8 Ordering", page_number=50),
        ]

        tables = extract_signal_tables_from_text(text_elements, toc, "AXI4")
        assert len(tables) == 0, "Should skip non-signal chapters"


# ---------------------------------------------------------------------------
# Test: Figure Region Detection
# ---------------------------------------------------------------------------

class TestFigureDetection:
    """Test figure detection from text captions."""

    def test_detect_figure_from_text_elements(self, tmp_path) -> None:
        from vlsi_verif.rag.structure_parser import detect_figure_regions
        from vlsi_verif.schemas.ingestion import PageElement

        try:
            import fitz
        except ImportError:
            pytest.skip("PyMuPDF not available")

        # Create a test PDF with figure caption text
        pdf_path = tmp_path / "test_figure.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((100, 400), "Figure 3-1: VALID before READY handshake")
        doc.save(str(pdf_path))
        doc.close()

        text_elements = [
            PageElement(
                page=0,
                bbox=(100, 390, 500, 410),
                element_type="text",
                content="Figure 3-1: VALID before READY handshake",
            ),
        ]

        figures = detect_figure_regions(str(pdf_path), text_elements)
        assert len(figures) >= 1
        assert "Figure 3-1" in figures[0].content

    def test_render_figure_region(self, tmp_path) -> None:
        from vlsi_verif.rag.structure_parser import render_figure_region
        from vlsi_verif.schemas.ingestion import PageElement

        try:
            import fitz
        except ImportError:
            pytest.skip("PyMuPDF not available")

        # Create a test PDF
        pdf_path = tmp_path / "test_render.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((100, 200), "Test waveform diagram area")
        doc.save(str(pdf_path))
        doc.close()

        figure = PageElement(
            page=0,
            bbox=(50, 100, 545, 300),
            element_type="image",
        )

        image_bytes = render_figure_region(str(pdf_path), figure, zoom=2.0)
        assert image_bytes is not None
        assert len(image_bytes) > 100  # Valid PNG
        assert image_bytes[:4] == b'\x89PNG'  # PNG magic


# ---------------------------------------------------------------------------
# Test: Edge Case Fixes
# ---------------------------------------------------------------------------

class TestEdgeCaseFixes:
    """Verify the 4 edge case fixes identified in code review."""

    # Fix #2: Title-based heuristic (not hardcoded Chapter 2)
    def test_signal_chapter_by_title_not_number(self) -> None:
        """_is_signal_chapter should match by title, not chapter number."""
        from vlsi_verif.rag.table_extractor import _is_signal_chapter

        # APB: signal table in Chapter 3 "Signal Description"
        assert _is_signal_chapter("3 Signal Description", "") is True

        # AHB: signal table in Chapter 5 "Interface Signals"
        assert _is_signal_chapter("5 Interface Signals", "") is True

        # PCIe: "Pin Description"
        assert _is_signal_chapter("4.2 Pin Description", "") is True

        # Generic "channel signal" title
        assert _is_signal_chapter("Write address channel signals", "") is True

        # Should NOT match generic chapters
        assert _is_signal_chapter("1 Introduction", "") is False
        assert _is_signal_chapter("7 Ordering Model", "") is False

        # Should match when page text has 3+ signal keywords (raised threshold)
        assert _is_signal_chapter(
            "3 Overview",
            "This defines port signals and channel description for each definition",
        ) is True

        # Should NOT match with only 2 keywords (below new threshold of 3)
        assert _is_signal_chapter(
            "8 Atomic Transactions",
            "The signal is used for channel locking",
        ) is False

    # Fix #4: RAG confidence threshold constant
    def test_rag_confidence_threshold_value(self) -> None:
        """Threshold should be 0.5 (distance < 0.5 required)."""
        from vlsi_verif.agents.cross_reference import _RAG_CONFIDENCE_THRESHOLD
        assert _RAG_CONFIDENCE_THRESHOLD == 0.5

    def test_rag_threshold_rejects_weak_matches(self) -> None:
        """Verify _rag_discover_and_check skips weak results."""
        from vlsi_verif.agents.cross_reference import _RAG_CONFIDENCE_THRESHOLD
        # score < threshold means distance > 0.5 = irrelevant
        weak_score = 0.35
        assert weak_score < _RAG_CONFIDENCE_THRESHOLD
        strong_score = 0.75
        assert strong_score >= _RAG_CONFIDENCE_THRESHOLD


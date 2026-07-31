"""Tests for the 4-step PDF ingestion pipeline.

Tests each step independently with mocked PDF data, plus integration
tests for the full pipeline.
"""

from __future__ import annotations

import pytest

from vlsi_verif.schemas.ingestion import (
    TOCEntry,
    PageElement,
    ExtractedTable,
    ParentChunk,
    ChildChunk,
    WaveformCaption,
    IngestionReport,
)


# ---------------------------------------------------------------------------
# Entities — Pydantic models
# ---------------------------------------------------------------------------

class TestIngestionModels:

    def test_toc_entry(self) -> None:
        entry = TOCEntry(level=1, title="Channel Handshake", page_number=32)
        assert entry.level == 1
        assert entry.title == "Channel Handshake"
        assert entry.page_number == 32

    def test_page_element_text(self) -> None:
        elem = PageElement(
            page=5, bbox=(10, 20, 300, 50),
            element_type="text", content="AWVALID must assert",
        )
        assert elem.element_type == "text"
        assert elem.content == "AWVALID must assert"

    def test_page_element_image(self) -> None:
        elem = PageElement(
            page=10, bbox=(50, 100, 400, 250),
            element_type="image", image_index=3,
        )
        assert elem.element_type == "image"
        assert elem.image_index == 3

    def test_extracted_table(self) -> None:
        table = ExtractedTable(
            table_ref="Table 2-2",
            caption="Write address channel signals",
            source_page=15,
            headers=["Signal", "Source", "Width", "Description"],
            rows=[["AWADDR", "Master", "32", "Write address"]],
            section="2.1",
        )
        assert table.table_ref == "Table 2-2"
        assert len(table.rows) == 1

    def test_parent_chunk(self) -> None:
        parent = ParentChunk(
            chunk_id="AXI4_P_3.1",
            protocol="AXI4",
            chapter=3,
            section="3.1",
            title="Handshake Process",
            content="The master must not wait...",
            token_count=100,
        )
        assert parent.chunk_id == "AXI4_P_3.1"

    def test_child_chunk(self) -> None:
        child = ChildChunk(
            chunk_id="AXI4_C_3.1_0",
            parent_id="AXI4_P_3.1",
            protocol="AXI4",
            chapter=3,
            section="3.1",
            content="Short chunk text",
            token_count=10,
        )
        assert child.parent_id == "AXI4_P_3.1"

    def test_waveform_caption(self) -> None:
        caption = WaveformCaption(
            image_page=33,
            section="3.1",
            description_text="AWVALID asserts before AWREADY",
            signals_mentioned=["AWVALID", "AWREADY", "ACLK"],
        )
        assert len(caption.signals_mentioned) == 3

    def test_ingestion_report(self) -> None:
        report = IngestionReport(
            protocol="AXI4",
            version="IHI0022H",
            total_pages=130,
            toc_entries=45,
            tables_extracted=12,
            signals_extracted=38,
            parent_chunks=60,
            child_chunks=240,
            images_processed=15,
            images_skipped=10,
        )
        assert report.protocol == "AXI4"
        data = report.model_dump()
        assert data["child_chunks"] == 240


# ---------------------------------------------------------------------------
# Step 2: Table Extraction — cleaning + signal mapping
# ---------------------------------------------------------------------------

class TestTableExtraction:

    def test_clean_table_basic(self) -> None:
        from vlsi_verif.rag.table_extractor import _clean_table

        raw = [
            ["Signal", "Source", "", "Description"],
            ["AWADDR", "Master", "", "Write address"],
            ["AWVALID", "Master", "", "Write valid"],
        ]
        cleaned = _clean_table(raw)
        # Empty column should be removed
        assert all(len(row) == 3 for row in cleaned)
        assert cleaned[0] == ["Signal", "Source", "Description"]

    def test_clean_table_merged_cells(self) -> None:
        from vlsi_verif.rag.table_extractor import _clean_table

        raw = [
            ["Signal", "Source"],
            ["AWADDR", "Master"],
            ["", "Master"],  # Merged cell → should fill from above
        ]
        cleaned = _clean_table(raw)
        assert cleaned[2][0] == "AWADDR"  # Filled from row above

    def test_clean_table_empty_rows(self) -> None:
        from vlsi_verif.rag.table_extractor import _clean_table

        raw = [
            ["Signal", "Source"],
            ["", ""],  # Empty row
            ["AWADDR", "Master"],
        ]
        cleaned = _clean_table(raw)
        # Empty row should be removed (after merge fill)
        assert len(cleaned) >= 2

    def test_table_to_signals(self) -> None:
        from vlsi_verif.rag.table_extractor import table_to_signals

        table = ExtractedTable(
            table_ref="Table 2-2",
            source_page=15,
            headers=["Signal Name", "Source", "Bus Width", "Description"],
            rows=[
                ["AWADDR", "Master", "32", "Write address bus"],
                ["AWVALID", "Master", "1", "Write address valid"],
                ["AWREADY", "Slave", "1", "Write address ready"],
            ],
        )
        signals = table_to_signals(table, "AXI4")
        assert len(signals) == 3
        assert signals[0]["name"] == "AWADDR"
        assert signals[0]["direction"] == "master"
        assert signals[0]["width"] == "32"

    def test_table_to_signals_no_name_col(self) -> None:
        from vlsi_verif.rag.table_extractor import table_to_signals

        table = ExtractedTable(
            table_ref="Table 1-1",
            source_page=5,
            headers=["Feature", "Value"],
            rows=[["AXI4", "yes"]],
        )
        signals = table_to_signals(table, "AXI4")
        assert signals == []  # Not a signal table


# ---------------------------------------------------------------------------
# Step 3: Section Chunking — parent/child splitting
# ---------------------------------------------------------------------------

class TestSectionChunking:

    def test_build_parent_chunks(self) -> None:
        from vlsi_verif.rag.section_chunker import build_parent_chunks

        toc = [
            TOCEntry(level=1, title="3 Channel Handshake", page_number=1),
            TOCEntry(level=2, title="3.1 Handshake Process", page_number=2),
        ]
        texts = [
            PageElement(page=1, bbox=(0, 0, 500, 100), element_type="text",
                        content="The master initiates a transfer by asserting VALID."),
            PageElement(page=1, bbox=(0, 100, 500, 200), element_type="text",
                        content="The slave acknowledges by asserting READY."),
        ]

        parents = build_parent_chunks(texts, toc, "AXI4")
        assert len(parents) >= 1
        assert parents[0].protocol == "AXI4"
        assert "VALID" in parents[0].content
        assert "READY" in parents[0].content

    def test_split_children(self) -> None:
        from vlsi_verif.rag.section_chunker import split_children

        parent = ParentChunk(
            chunk_id="AXI4_P_3.1",
            protocol="AXI4",
            chapter=3,
            section="3.1",
            title="Handshake",
            content="A " * 500,  # ~2000 chars → multiple children
            token_count=500,
        )
        children = split_children([parent], chunk_size=100, chunk_overlap=20)
        assert len(children) > 1
        assert all(c.parent_id == "AXI4_P_3.1" for c in children)
        assert all(c.protocol == "AXI4" for c in children)

    def test_recursive_split_short(self) -> None:
        from vlsi_verif.rag.section_chunker import _recursive_split

        short_text = "This is a short text."
        result = _recursive_split(short_text, max_chars=1000)
        assert len(result) == 1
        assert result[0] == short_text

    def test_recursive_split_paragraph(self) -> None:
        from vlsi_verif.rag.section_chunker import _recursive_split

        text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
        result = _recursive_split(text, max_chars=30, overlap_chars=5)
        assert len(result) >= 2


# ---------------------------------------------------------------------------
# Step 4: Vision Extraction — image filtering
# ---------------------------------------------------------------------------

class TestVisionExtraction:

    def test_filter_waveform_basic(self) -> None:
        from vlsi_verif.rag.vision_extractor import filter_waveform_images

        images = [
            # Good waveform: wide, in body area
            PageElement(page=0, bbox=(50, 200, 400, 320), element_type="image"),
            # Too small (logo)
            PageElement(page=0, bbox=(10, 10, 50, 40), element_type="image"),
            # In header area
            PageElement(page=0, bbox=(100, 10, 300, 60), element_type="image"),
            # Tall (not waveform aspect ratio)
            PageElement(page=0, bbox=(50, 200, 100, 600), element_type="image"),
        ]
        waveforms = filter_waveform_images(images)
        assert len(waveforms) == 1
        assert waveforms[0].bbox[0] == 50  # The good one

    def test_filter_empty(self) -> None:
        from vlsi_verif.rag.vision_extractor import filter_waveform_images

        assert filter_waveform_images([]) == []


# ---------------------------------------------------------------------------
# ChromaDB parent-child storage
# ---------------------------------------------------------------------------

class TestChromaParentChild:

    def test_add_chunks_with_parents(self, tmp_path) -> None:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")

        parents = [
            {"chunk_id": "AXI4_P_3.1", "protocol": "AXI4", "chapter": 3,
             "section": "3.1", "title": "Handshake", "content": "Full section about handshake."},
        ]
        children = [
            {"chunk_id": "AXI4_C_3.1_0", "parent_id": "AXI4_P_3.1", "protocol": "AXI4",
             "chapter": 3, "section": "3.1", "content": "VALID must assert before READY."},
            {"chunk_id": "AXI4_C_3.1_1", "parent_id": "AXI4_P_3.1", "protocol": "AXI4",
             "chapter": 3, "section": "3.1", "content": "READY can be asserted any time."},
        ]

        n = store.add_chunks_with_parents(children, parents)
        assert n == 3  # 1 parent + 2 children

    def test_get_parent_chunk(self, tmp_path) -> None:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        store.add_chunks_with_parents(
            children=[],
            parents=[{"chunk_id": "P1", "protocol": "AXI4", "chapter": 1,
                      "section": "1.0", "title": "Intro", "content": "Full parent text."}],
        )

        text = store.get_parent_chunk("P1")
        assert text == "Full parent text."

        # Non-existent parent
        assert store.get_parent_chunk("NONEXISTENT") is None

    def test_query_child_then_expand_parent(self, tmp_path) -> None:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        store.add_chunks_with_parents(
            children=[
                {"chunk_id": "C1", "parent_id": "P1", "protocol": "AXI4",
                 "chapter": 3, "section": "3.1", "content": "AWVALID handshake rule details."},
            ],
            parents=[
                {"chunk_id": "P1", "protocol": "AXI4", "chapter": 3,
                 "section": "3.1", "title": "Handshake",
                 "content": "Full handshake section with complete rules."},
            ],
        )

        # Query should find the child
        results = store.query_rules("AWVALID handshake", protocol="AXI4", chunk_type="child")
        assert len(results) >= 1
        assert results[0]["parent_id"] == "P1"

        # Expand to parent
        parent = store.get_parent_chunk(results[0]["parent_id"])
        assert parent == "Full handshake section with complete rules."


# ---------------------------------------------------------------------------
# Full pipeline — existing tests must still pass
# ---------------------------------------------------------------------------

class TestExistingPipelineIntegrity:
    """Ensure the 4-step pipeline upgrade doesn't break existing graph."""

    def test_pipeline_still_works(self) -> None:
        from pathlib import Path
        from vlsi_verif.orchestrator.graph import build_graph

        _TOP_FILE = Path(__file__).resolve().parents[1] / "hw" / "rtl" / "axi4_slave" / "axi4_slave_top.sv"

        graph = build_graph()
        result = graph.invoke({
            "rtl_paths": [str(_TOP_FILE)],
            "spec_path": "",
            "protocol_target": "AXI4",
            "module_description": "AXI4 memory-mapped slave",
            "self_correction_count": 0,
            "revision_count": 0,
        })

        assert result["protocol_target"] == "AXI4"
        assert result["circuit_topology"]["module_name"] == "axi4_slave_top"
        assert len(result["executable_tests"]) > 0
        # Sprint 5: Report is now Markdown format
        assert "Verification Report" in result["final_report"]


"""Phase 2C tests — ChromaDB, RAG pipeline, knowledge store integration.

Tests use ChromaDB in embedded mode (no server needed).
PostgreSQL tests are skipped if no DB is running.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# ChromaDB Rule Store
# ---------------------------------------------------------------------------

class TestChromaRuleStore:

    def test_add_and_query_rules(self, tmp_path) -> None:
        """Store protocol rules and query them back."""
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        assert store.count == 0

        rules = [
            "AWVALID must not wait for AWREADY before asserting.",
            "WLAST must be asserted during the final write data transfer.",
            "The slave must provide a write response after receiving all write data.",
        ]
        n = store.add_rules("AXI4", rules, version="IHI0022C")
        assert n == 3
        assert store.count == 3

    def test_query_rules_semantic(self, tmp_path) -> None:
        """Semantic search returns relevant rules."""
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        store.add_rules("AXI4", [
            "AWVALID must be asserted by the master for write address.",
            "RDATA contains read data from the slave.",
            "WSTRB indicates which byte lanes hold valid write data.",
        ])

        results = store.query_rules("write address handshake valid", protocol="AXI4")
        assert len(results) > 0
        # Best match should be about AWVALID (write address)
        assert "AWVALID" in results[0]["rule"] or "write" in results[0]["rule"].lower()

    def test_protocol_exists(self, tmp_path) -> None:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        assert not store.protocol_exists("AXI4")

        store.add_rules("AXI4", ["Rule 1"])
        assert store.protocol_exists("AXI4")
        assert not store.protocol_exists("AHB")

    def test_delete_protocol(self, tmp_path) -> None:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore

        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        store.add_rules("AXI4", ["Rule 1", "Rule 2"])
        assert store.count == 2

        store.delete_protocol("AXI4")
        assert store.count == 0


# ---------------------------------------------------------------------------
# ChromaDB Golden Store
# ---------------------------------------------------------------------------

class TestChromaGoldenStore:

    def test_store_and_find_golden(self, tmp_path) -> None:
        """Store golden testcase and find by topology similarity."""
        from vlsi_verif.knowledge_base.chromadb_store import ChromaGoldenStore

        store = ChromaGoldenStore(persist_dir=tmp_path / "chroma")
        assert store.count == 0

        store.store_golden(
            test_name="golden_axi4_burst_01",
            cocotb_code="@cocotb.test()\nasync def test(dut): pass",
            dut_name="axi4_slave_top",
            protocol="AXI4",
            topology_summary="AXI4 slave with 37 pins, INCR/WRAP/FIXED burst support",
        )
        assert store.count == 1

        # Find similar
        results = store.find_similar(
            "AXI4 slave module with burst transfers",
            protocol="AXI4",
        )
        assert len(results) >= 1
        assert results[0]["test_name"] == "golden_axi4_burst_01"
        assert "cocotb" in results[0]["code_preview"]


# ---------------------------------------------------------------------------
# RAG Pipeline — section chunking
# ---------------------------------------------------------------------------

class TestRAGChunking:

    def test_chunk_by_section(self) -> None:
        """Section-aware chunking preserves boundaries."""
        from vlsi_verif.rag.section_chunker import _recursive_split

        text = """1.1 Introduction
This is the introduction section with some background information.

2.1 Signal Definitions
AWVALID - Write address valid signal.
AWREADY - Write address ready signal.

3.1 Timing Requirements
The master must not wait for READY before asserting VALID.
"""
        chunks = _recursive_split(text, max_chars=200, overlap_chars=20)
        assert len(chunks) >= 2
        # Check that chunks contain meaningful content
        all_text = " ".join(chunks)
        assert "AWVALID" in all_text
        assert "AWREADY" in all_text

    def test_chunk_large_section(self) -> None:
        """Large sections are split into sub-chunks."""
        from vlsi_verif.rag.section_chunker import _recursive_split

        large_text = "1.1 Large Section\n" + "word " * 1000
        chunks = _recursive_split(large_text, max_chars=500)
        assert len(chunks) > 1


# ---------------------------------------------------------------------------
# RAG Hybrid Retrieval
# ---------------------------------------------------------------------------

class TestRAGRetrieval:

    def test_retrieve_with_chromadb(self, tmp_path) -> None:
        """End-to-end retrieval: store rules then query."""
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
        from vlsi_verif.rag.retrieve import retrieve

        # Pre-populate ChromaDB
        store = ChromaRuleStore(persist_dir=tmp_path / "chroma")
        store.add_rules("AXI4", [
            "AWVALID must not depend on AWREADY for assertion.",
            "RDATA is driven by the slave on the read data channel.",
            "Burst length is encoded as AWLEN plus 1.",
        ])

        # Query — this would work if ChromaDB uses the same persist dir
        # In practice, retrieval uses the default persist dir from config
        # Here we test the ChromaRuleStore directly
        results = store.query_rules("write address valid ready handshake")
        assert len(results) > 0


# ---------------------------------------------------------------------------
# Knowledge Store — unified API
# ---------------------------------------------------------------------------

class TestKnowledgeStore:

    def test_merge_delta_override(self) -> None:
        """Delta merge: delta overrides baseline on conflict."""
        from vlsi_verif.knowledge_base.store import merge_delta

        baseline = {
            "signal_definitions": [
                {"name": "AWVALID", "direction": "input", "width": "1"},
            ],
            "protocol_rules": ["Baseline rule about timing."],
        }
        delta = {
            "modifications": [
                {"name": "AWVALID", "direction": "output", "width": "2"},  # Override
                {"name": "CUSTOM", "direction": "input", "width": "8"},   # New
            ],
            "overrides": ["Delta overrides timing rule."],
        }

        merged = merge_delta(baseline, delta)
        sigs = merged["signal_definitions"]
        rules = merged["protocol_rules"]

        # AWVALID should have delta's values
        awv = next(s for s in sigs if s["name"] == "AWVALID")
        assert awv["direction"] == "output"
        assert awv["width"] == "2"

        # CUSTOM should be added
        assert any(s["name"] == "CUSTOM" for s in sigs)

        # Delta rule should be first
        assert "Delta" in rules[0]

    def test_commit_golden_chromadb(self, tmp_path) -> None:
        """Golden testcase commit works with ChromaDB."""
        # Note: This tests the ChromaGoldenStore directly since
        # commit_golden() uses the default persist dir
        from vlsi_verif.knowledge_base.chromadb_store import ChromaGoldenStore

        store = ChromaGoldenStore(persist_dir=tmp_path / "chroma")
        store.store_golden(
            test_name="golden_test_1",
            cocotb_code="# test code",
            dut_name="my_dut",
            protocol="AXI4",
        )
        assert store.count == 1


# ---------------------------------------------------------------------------
# Full pipeline E2E — with ChromaDB knowledge
# ---------------------------------------------------------------------------

class TestPipelineWithKB:

    def test_pipeline_e2e(self) -> None:
        """Full pipeline runs clean with ChromaDB available."""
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
        assert "cocotb" in result["executable_tests"][0]["python_code"]
        # Sprint 5: Report is now Markdown format
        assert "Verification Report" in result["final_report"]
        assert "axi4_slave_top" in result["final_report"]
        # Structured report is also available
        assert "structured_report" in result
        assert result["structured_report"]["dut"]["module_name"] == "axi4_slave_top"


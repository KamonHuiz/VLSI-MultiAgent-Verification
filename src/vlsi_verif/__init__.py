"""VLSI Multi-Agent Verification — planning & orchestration layer.

A multi-agent AI system (LangChain + LangGraph) that reads a hardware spec and
produces a structured, reviewable **verification plan**. The plan is then handed
off to Claude Code, which implements the RTL/UVM/SVA/testbench code.

Layers (see docs/PROJECT_OVERVIEW.md for the full architecture):
    - agents/          domain agents (spec analyzer, testcase proposer, ...)
    - rag/             spec ingestion + retrieval (structure-aware, hybrid)
    - orchestrator/    LangGraph state graph tying the agents together
    - knowledge_base/  versioned per-protocol knowledge store (reuse baseline)
"""

__version__ = "0.1.0"

__all__ = ["__version__"]

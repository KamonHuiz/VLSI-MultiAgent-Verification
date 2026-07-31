"""VLSI Multi-Agent Verification — NanoChip v1.2.

An autonomous multi-agent hardware verification pipeline that:

    1. Ingests RTL (.v/.sv), module descriptions, and protocol spec PDFs
    2. Parses RTL via pyverilog AST → CircuitTopologyModel (no LLM on raw code)
    3. Analyses specs: Full ingest or Delta over existing baseline
    4. Cross-references RTL vs spec rules → DiagnosticReport
    5. Generates verification plan (testcases, coverage, SVA targets)
    6. Human-in-the-Loop approval gate
    7. Generates cocotb tests, runs simulation in iverilog sandbox
    8. Self-correction loop (max 3 retries)
    9. Quality Gate: 100% pass + HW bug detection → Golden Testcase
    10. Commits [Topology Vector + Golden Testcase] → ChromaDB for few-shot reuse

Architecture layers:
    - agents/          10 domain agents (Nodes 1-13)
    - schemas/         Pydantic v2 data contracts (5 domain modules)
    - orchestrator/    LangGraph 13-node state machine
    - rag/             Spec ingestion + hybrid retrieval
    - knowledge_base/  PostgreSQL + ChromaDB versioned protocol store
    - simulation/      Icarus Verilog sandbox execution
    - utils/           pyverilog RTL parser wrapper
"""

__version__ = "1.2.0"

__all__ = ["__version__"]

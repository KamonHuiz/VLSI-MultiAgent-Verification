"""Versioned knowledge store — unified API over PostgreSQL + ChromaDB.

Key operations:
    - ``load_baseline()``   → PostgreSQL + ChromaDB (signal defs + protocol rules)
    - ``save_baseline()``   → PostgreSQL + ChromaDB
    - ``merge_delta()``     → In-memory merge (delta overrides baseline)
    - ``commit_golden()``   → ChromaDB golden_testcases collection
    - ``find_similar()``    → ChromaDB similarity search for few-shot learning
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _get_postgres():
    """Get a PostgresSignalStore (lazy, catches connection errors)."""
    try:
        from vlsi_verif.knowledge_base.postgres import PostgresSignalStore
        store = PostgresSignalStore()
        store.connect()
        return store
    except Exception as e:
        logger.debug("PostgreSQL not available: %s", e)
        return None


def _get_chroma_rules():
    """Get a ChromaRuleStore (lazy)."""
    try:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
        return ChromaRuleStore()
    except Exception as e:
        logger.debug("ChromaDB rules store not available: %s", e)
        return None


def _get_chroma_golden():
    """Get a ChromaGoldenStore (lazy)."""
    try:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaGoldenStore
        return ChromaGoldenStore()
    except Exception as e:
        logger.debug("ChromaDB golden store not available: %s", e)
        return None


def load_baseline(protocol: str) -> dict[str, Any] | None:
    """Load baseline knowledge for a protocol from PostgreSQL + ChromaDB.

    Returns BaselineSpec as a dict, or None if no baseline exists.
    """
    # Try PostgreSQL first (structured signals)
    pg = _get_postgres()
    if pg:
        baseline = pg.get_baseline(protocol)
        if baseline:
            # Enrich with ChromaDB rules
            chroma = _get_chroma_rules()
            if chroma and chroma.protocol_exists(protocol):
                # Get all rules for this protocol
                results = chroma.query_rules(
                    query=f"{protocol} protocol rules",
                    protocol=protocol,
                    n_results=100,
                )
                baseline["protocol_rules"] = [r["rule"] for r in results]
            return baseline

    # Try ChromaDB only (rules without structured signals)
    chroma = _get_chroma_rules()
    if chroma and chroma.protocol_exists(protocol):
        results = chroma.query_rules(
            query=f"{protocol} protocol rules",
            protocol=protocol,
            n_results=100,
        )
        return {
            "protocol": protocol,
            "version": "",
            "signal_definitions": [],
            "protocol_rules": [r["rule"] for r in results],
        }

    return None


def save_baseline(protocol: str, spec_data: dict[str, Any]) -> None:
    """Commit a new protocol baseline to PostgreSQL + ChromaDB."""
    signals = spec_data.get("signal_definitions", [])
    rules = spec_data.get("protocol_rules", [])
    version = spec_data.get("version", "")

    # Store structured signals in PostgreSQL
    pg = _get_postgres()
    if pg:
        pg.store_baseline(protocol, version=version, signals=signals)
        logger.info("Saved %d signals to PostgreSQL for %s", len(signals), protocol)

    # Store rules in ChromaDB
    chroma = _get_chroma_rules()
    if chroma:
        chroma.add_rules(protocol, rules, version=version)
        logger.info("Saved %d rules to ChromaDB for %s", len(rules), protocol)


def merge_delta(
    baseline: dict[str, Any],
    delta: dict[str, Any],
) -> dict[str, Any]:
    """Merge delta modifications over an existing baseline.

    Strict precedence: **Delta ALWAYS overrides Baseline on conflict.**
    """
    baseline_sigs = baseline.get("signal_definitions", [])
    delta_sigs = delta.get("modifications", [])
    baseline_rules = baseline.get("protocol_rules", [])
    delta_rules = delta.get("overrides", [])

    # Merge signals: delta wins on name conflict
    merged_map: dict[str, dict] = {}
    for sig in baseline_sigs:
        merged_map[sig.get("name", "").upper()] = sig
    for sig in delta_sigs:
        merged_map[sig.get("name", "").upper()] = sig

    # Merge rules: delta first, dedup
    seen: set[str] = set()
    merged_rules: list[str] = []
    for rule in delta_rules + baseline_rules:
        key = rule[:50].lower()
        if key not in seen:
            seen.add(key)
            merged_rules.append(rule)

    return {
        "signal_definitions": list(merged_map.values()),
        "protocol_rules": merged_rules,
    }


def commit_golden(
    topology_vector: list[float],
    golden_testcase: dict[str, Any],
) -> None:
    """Store a golden testcase in ChromaDB for few-shot learning."""
    chroma = _get_chroma_golden()
    if not chroma:
        logger.warning("ChromaDB not available — golden testcase not stored")
        return

    chroma.store_golden(
        test_name=golden_testcase.get("test_name", "unnamed"),
        cocotb_code=golden_testcase.get("cocotb_code", ""),
        dut_name=golden_testcase.get("dut_name", ""),
        protocol=golden_testcase.get("protocol", ""),
        topology_summary=golden_testcase.get("dut_name", ""),
    )


def find_similar_golden(
    topology_summary: str,
    protocol: str | None = None,
    n_results: int = 3,
) -> list[dict[str, Any]]:
    """Find golden testcases similar to a given topology for few-shot learning."""
    chroma = _get_chroma_golden()
    if not chroma:
        return []
    return chroma.find_similar(topology_summary, protocol, n_results)

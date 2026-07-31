"""Hybrid, hierarchical retrieval with parent-child chunk expansion.

Combines:
    - **Semantic search**: ChromaDB cosine similarity on child chunks
    - **Parent expansion**: Retrieve full parent context to fight "Lost in the Middle"
    - **Keyword boosting**: BM25-style exact match boost for signal names
    - **Type filtering**: Filter by chunk type (text, vision, parent)

Layer: **Use Cases** (depends on Adapter interfaces).
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


def retrieve(
    query: str,
    protocol: str | None = None,
    k: int = 5,
    expand_parents: bool = True,
) -> list[dict[str, Any]]:
    """Return the top-k relevant spec contexts for a query.

    Parent-child retrieval flow:
        1. Vector search finds matching child chunks
        2. Extract parent_ids from matched children
        3. Load full parent chunks (complete section text)
        4. Return parents ranked by best child score

    Args:
        query:          Natural-language query or signal name.
        protocol:       Filter to specific protocol (optional).
        k:              Max results to return.
        expand_parents: If True, return parent chunks instead of children.

    Returns:
        List of dicts with 'content', 'score', 'protocol', 'section',
        'parent_id' keys.
    """
    try:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
        store = ChromaRuleStore(task_type="RETRIEVAL_QUERY")
    except Exception as e:
        logger.warning("ChromaDB not available for retrieval: %s", e)
        return []

    # Search child chunks (not parents — parents are too large for embedding match)
    results = store.query_rules(
        query,
        protocol=protocol,
        n_results=k * 3,  # Over-fetch for dedup after parent expansion
        chunk_type="child",
    )

    # Fallback: if no child chunks found, search all types
    if not results:
        results = store.query_rules(query, protocol=protocol, n_results=k * 2)

    if not results:
        return []

    # Keyword boost: signal name matches
    signal_patterns = re.findall(r"[A-Z][A-Z0-9_]{2,}", query)

    scored = []
    for r in results:
        base_score = 1.0 - r.get("distance", 1.0)

        # Keyword boost
        boost = 0.0
        content = r.get("rule", "").upper()
        for pat in signal_patterns:
            if pat in content:
                boost += 0.15

        final_score = min(base_score + boost, 1.0)
        scored.append({
            "content": r.get("rule", ""),
            "score": round(final_score, 4),
            "protocol": r.get("protocol", ""),
            "section": r.get("section", ""),
            "parent_id": r.get("parent_id", ""),
            "type": r.get("type", ""),
        })

    scored.sort(key=lambda x: x["score"], reverse=True)

    # Parent expansion: replace children with full parent text
    if expand_parents:
        expanded = _expand_to_parents(scored, store, k)
        return expanded

    return scored[:k]


def _expand_to_parents(
    scored_children: list[dict[str, Any]],
    store: Any,
    k: int,
) -> list[dict[str, Any]]:
    """Replace child results with full parent chunks.

    Deduplicates by parent_id and keeps the highest-scoring child's
    score for each parent.
    """
    parent_best: dict[str, dict[str, Any]] = {}

    for child in scored_children:
        parent_id = child.get("parent_id", "")
        if not parent_id:
            # No parent — return child as-is
            if child["content"] not in parent_best:
                parent_best[child["content"]] = child
            continue

        if parent_id not in parent_best or child["score"] > parent_best[parent_id]["score"]:
            # Load parent content
            parent_text = store.get_parent_chunk(parent_id)
            if parent_text:
                parent_best[parent_id] = {
                    "content": parent_text,
                    "score": child["score"],
                    "protocol": child["protocol"],
                    "section": child["section"],
                    "parent_id": parent_id,
                    "type": "parent",
                }
            else:
                # Parent not found, keep child
                parent_best[parent_id] = child

    # Sort by score
    results = sorted(parent_best.values(), key=lambda x: x["score"], reverse=True)
    return results[:k]


def retrieve_for_signal(
    signal_name: str,
    protocol: str | None = None,
    k: int = 3,
) -> list[dict[str, Any]]:
    """Retrieve spec rules relevant to a specific signal.

    Targeted retrieval for cross-reference and diagnostic agents.
    """
    query = f"{signal_name} signal specification requirements protocol rules"
    return retrieve(query, protocol=protocol, k=k)

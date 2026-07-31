"""ChromaDB integration for vectorised protocol rules and golden testcases.

Uses ChromaDB in **embedded mode** (no server needed) with persistent storage
in ``data/vector_store/``.

Embedding strategy:
    - **Primary**: Google ``text-embedding-004`` via ``google-genai`` SDK
      with ``task_type`` differentiation (RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY)
    - **Fallback**: ChromaDB default (all-MiniLM-L6-v2 on local CPU)

Two collections:
    - ``protocol_rules``: Spec rules chunked by section for semantic retrieval
    - ``golden_testcases``: [Topology Vector + cocotb code] for few-shot learning
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Embedding model and batch size for Google API
_GOOGLE_EMBEDDING_MODEL = "text-embedding-004"
_EMBEDDING_BATCH_SIZE = 100


class GoogleEmbeddingFunction:
    """ChromaDB-compatible embedding wrapper for Google text-embedding-004.

    Uses ``task_type`` to differentiate between document ingestion and query
    retrieval, which significantly improves search relevance.
    """

    def __init__(self, api_key: str, task_type: str = "RETRIEVAL_DOCUMENT"):
        self._api_key = api_key
        self._task_type = task_type

    def __call__(self, input: list[str]) -> list[list[float]]:
        """Embed a batch of texts using Google Embedding API."""
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self._api_key)
        all_embeddings: list[list[float]] = []

        # Batch to avoid API limits
        for i in range(0, len(input), _EMBEDDING_BATCH_SIZE):
            batch = input[i : i + _EMBEDDING_BATCH_SIZE]
            result = client.models.embed_content(
                model=_GOOGLE_EMBEDDING_MODEL,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=self._task_type,
                ),
            )
            all_embeddings.extend([e.values for e in result.embeddings])

        return all_embeddings


def _get_embedding_function(
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> GoogleEmbeddingFunction | None:
    """Factory: return Google embedding function if API key is available.

    Returns None to use ChromaDB's default local embedding model.
    """
    try:
        from vlsi_verif.config import get_settings
        api_key = get_settings().gemini_api_key
        if api_key:
            logger.info(
                "Using Google text-embedding-004 (task_type=%s)",
                task_type,
            )
            return GoogleEmbeddingFunction(api_key, task_type)
    except Exception as e:
        logger.debug("Google Embedding unavailable: %s", e)

    logger.info("Falling back to ChromaDB default local embedding")
    return None


def _get_client(persist_dir: str | Path | None = None):
    """Get a ChromaDB persistent client."""
    import chromadb

    if persist_dir is None:
        from vlsi_verif.config import get_settings
        persist_dir = str(get_settings().vector_store_dir)

    persist_path = Path(persist_dir)
    persist_path.mkdir(parents=True, exist_ok=True)

    return chromadb.PersistentClient(path=str(persist_path))


class ChromaRuleStore:
    """Manage protocol rules in ChromaDB for semantic retrieval.

    Uses Google text-embedding-004 when GEMINI_API_KEY is available,
    with task_type differentiation for better retrieval accuracy.
    Falls back to ChromaDB's default local embedding otherwise.
    """

    def __init__(
        self,
        persist_dir: str | Path | None = None,
        task_type: str = "RETRIEVAL_DOCUMENT",
    ):
        self._client = _get_client(persist_dir)
        embed_fn = _get_embedding_function(task_type)

        create_kwargs: dict[str, Any] = {
            "name": "protocol_rules",
            "metadata": {"hnsw:space": "cosine"},
        }
        if embed_fn is not None:
            create_kwargs["embedding_function"] = embed_fn

        self._collection = self._client.get_or_create_collection(**create_kwargs)

    @property
    def count(self) -> int:
        """Number of rules stored."""
        return self._collection.count()

    def add_rules(
        self,
        protocol: str,
        rules: list[str],
        version: str = "",
    ) -> int:
        """Store protocol rules as vectorised documents.

        Args:
            protocol: Protocol identifier (e.g. 'AXI4').
            rules:    List of rule text strings.
            version:  Spec version for metadata.

        Returns:
            Number of rules added.
        """
        if not rules:
            return 0

        ids = [f"{protocol}_{version}_{i}" for i in range(len(rules))]
        metadatas = [
            {"protocol": protocol, "version": version, "index": i}
            for i in range(len(rules))
        ]

        self._collection.upsert(
            ids=ids,
            documents=rules,
            metadatas=metadatas,
        )
        logger.info("Added %d rules for %s to ChromaDB", len(rules), protocol)
        return len(rules)

    def add_chunks_with_parents(
        self,
        children: list[dict[str, Any]],
        parents: list[dict[str, Any]],
    ) -> int:
        """Store parent and child chunks with rich metadata.

        Child chunks are embedded for vector search.
        Parent chunks are stored as-is for full-context retrieval.

        Args:
            children: List of dicts with keys: chunk_id, parent_id, protocol,
                      chapter, section, content, token_count
            parents:  List of dicts with keys: chunk_id, protocol, chapter,
                      section, title, content

        Returns:
            Total number of chunks stored (children + parents).
        """
        if not children and not parents:
            return 0

        # Store parents (for retrieval by parent_id)
        if parents:
            p_ids = [p["chunk_id"] for p in parents]
            p_docs = [p["content"] for p in parents]
            p_metas = [
                {
                    "protocol": p.get("protocol", ""),
                    "chapter": str(p.get("chapter", 0)),
                    "section": p.get("section", ""),
                    "title": p.get("title", ""),
                    "type": "parent",
                    "parent_id": p["chunk_id"],
                }
                for p in parents
            ]
            self._collection.upsert(ids=p_ids, documents=p_docs, metadatas=p_metas)

        # Store children (for embedding search)
        if children:
            c_ids = [c["chunk_id"] for c in children]
            c_docs = [c["content"] for c in children]
            c_metas = [
                {
                    "protocol": c.get("protocol", ""),
                    "chapter": str(c.get("chapter", 0)),
                    "section": c.get("section", ""),
                    "parent_id": c.get("parent_id", ""),
                    "type": "child",
                }
                for c in children
            ]
            self._collection.upsert(ids=c_ids, documents=c_docs, metadatas=c_metas)

        total = len(parents) + len(children)
        logger.info("Stored %d chunks (%d parents + %d children)", total, len(parents), len(children))
        return total

    def get_parent_chunk(self, parent_id: str) -> str | None:
        """Retrieve the full parent chunk text by parent_id.

        Used for parent-child retrieval: vector search finds a child,
        then the full parent is fetched for LLM context.
        """
        results = self._collection.get(
            ids=[parent_id],
        )
        if results["documents"]:
            return results["documents"][0]
        return None

    def query_rules(
        self,
        query: str,
        protocol: str | None = None,
        n_results: int = 5,
        chunk_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantic search for relevant protocol rules.

        Args:
            query:      Natural-language query.
            protocol:   Filter to specific protocol (optional).
            n_results:  Max results to return.
            chunk_type: Filter by type: 'child', 'parent', 'vision' (optional).

        Returns:
            List of dicts with 'rule', 'distance', 'protocol', 'parent_id' keys.
        """
        where_clauses: list[dict[str, Any]] = []
        if protocol:
            where_clauses.append({"protocol": protocol})
        if chunk_type:
            where_clauses.append({"type": chunk_type})

        where: dict[str, Any] | None = None
        if len(where_clauses) > 1:
            where = {"$and": where_clauses}
        elif len(where_clauses) == 1:
            where = where_clauses[0]

        results = self._collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where,
        )

        output = []
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            output.append({
                "rule": doc,
                "distance": dist,
                "protocol": meta.get("protocol", ""),
                "version": meta.get("version", ""),
                "parent_id": meta.get("parent_id", ""),
                "section": meta.get("section", ""),
                "type": meta.get("type", ""),
            })
        return output

    def protocol_exists(self, protocol: str) -> bool:
        """Check if any rules exist for a protocol."""
        results = self._collection.get(
            where={"protocol": protocol},
            limit=1,
        )
        return len(results["ids"]) > 0

    def delete_protocol(self, protocol: str) -> None:
        """Remove all rules for a protocol."""
        results = self._collection.get(where={"protocol": protocol})
        if results["ids"]:
            self._collection.delete(ids=results["ids"])


class ChromaGoldenStore:
    """Manage golden testcases in ChromaDB for few-shot learning."""

    def __init__(self, persist_dir: str | Path | None = None):
        self._client = _get_client(persist_dir)
        self._collection = self._client.get_or_create_collection(
            name="golden_testcases",
            metadata={"hnsw:space": "cosine"},
        )

    @property
    def count(self) -> int:
        return self._collection.count()

    def store_golden(
        self,
        test_name: str,
        cocotb_code: str,
        dut_name: str,
        protocol: str,
        topology_summary: str = "",
    ) -> None:
        """Store a golden testcase with its topology context.

        The topology summary is used as the document for embedding,
        enabling similarity search against new RTL topologies.
        """
        doc = (
            f"DUT: {dut_name}, Protocol: {protocol}. "
            f"Topology: {topology_summary}. "
            f"Test: {test_name}"
        )
        metadata = {
            "test_name": test_name,
            "dut_name": dut_name,
            "protocol": protocol,
            "code_preview": cocotb_code[:500],
        }

        self._collection.upsert(
            ids=[test_name],
            documents=[doc],
            metadatas=[metadata],
        )
        logger.info("Stored golden testcase: %s", test_name)

    def find_similar(
        self,
        topology_summary: str,
        protocol: str | None = None,
        n_results: int = 3,
    ) -> list[dict[str, Any]]:
        """Find golden testcases similar to a given topology.

        Used for few-shot learning when generating tests for new RTL.
        """
        where = {"protocol": protocol} if protocol else None

        results = self._collection.query(
            query_texts=[topology_summary],
            n_results=n_results,
            where=where,
        )

        output = []
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            output.append({
                "test_name": meta.get("test_name", ""),
                "dut_name": meta.get("dut_name", ""),
                "protocol": meta.get("protocol", ""),
                "code_preview": meta.get("code_preview", ""),
                "distance": dist,
            })
        return output

"""Project Knowledge Base — versioned protocol store + few-shot memory.

Storage backends:
    - **PostgreSQL** — structured signal tables, baseline metadata
    - **ChromaDB**   — vectorised protocol rules + golden testcase memory

All operations gracefully degrade if a backend is unavailable.
"""

from .store import (
    load_baseline,
    save_baseline,
    merge_delta,
    commit_golden,
    find_similar_golden,
)
from .postgres import PostgresSignalStore
from .chromadb_store import ChromaRuleStore, ChromaGoldenStore

__all__ = [
    "load_baseline",
    "save_baseline",
    "merge_delta",
    "commit_golden",
    "find_similar_golden",
    "PostgresSignalStore",
    "ChromaRuleStore",
    "ChromaGoldenStore",
]

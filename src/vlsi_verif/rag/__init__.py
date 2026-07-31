"""RAG pipeline for protocol spec analysis.

4-step ingestion pipeline:
    Step 1: structure_parser  — TOC + layout classification
    Step 2: table_extractor   — Tables → PostgreSQL
    Step 3: section_chunker   — Parent/child chunks → ChromaDB
    Step 4: vision_extractor  — Waveform images → text → ChromaDB

Retrieval:
    - Parent-child expansion (child match → full parent context)
    - Hybrid semantic + keyword search
"""

from .ingest import ingest_spec
from .retrieve import retrieve, retrieve_for_signal

__all__ = ["ingest_spec", "retrieve", "retrieve_for_signal"]

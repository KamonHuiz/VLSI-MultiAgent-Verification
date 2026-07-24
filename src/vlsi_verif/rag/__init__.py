"""RAG pipeline for reading long, table-heavy hardware specs.

Not default chunking — specs (AXI, PCIe, DDR, ...) need:
    - structure-aware chunking (keep signal tables / timing diagrams intact)
    - table & register-map extraction into structured data
    - hierarchical retrieval (section first, then detail chunk)
    - hybrid search (keyword for signal names/error codes + semantic)

Implementations live on the ``features/rag`` branch. See ``ingest`` / ``retrieve``.
"""

__all__: list[str] = []

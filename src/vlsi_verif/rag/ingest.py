"""Spec ingestion orchestrator — 4-step PDF processing pipeline.

Coordinates the full ingestion workflow:
    Step 1: Structure Parsing (TOC + layout classification)
    Step 2: Table Extraction → PostgreSQL
    Step 3: Section-Aware Parent/Child Chunking → ChromaDB
    Step 4: Vision Extraction (waveforms) → ChromaDB

Layer: **Frameworks** (outermost ring — wires all layers together).
"""

from __future__ import annotations

import logging
from pathlib import Path

from vlsi_verif.schemas.ingestion import IngestionReport

logger = logging.getLogger(__name__)


def _detect_protocol(pdf_path: Path, text_hint: str = "") -> str:
    """Auto-detect protocol from filename or content."""
    fname = pdf_path.stem.upper()
    for keyword, protocol in [("AXI", "AXI4"), ("AHB", "AHB"), ("APB", "APB")]:
        if keyword in fname or keyword in text_hint.upper():
            return protocol
    return "UNKNOWN"


def ingest_spec(
    pdf_path: Path | str,
    protocol: str = "",
    version: str = "",
) -> IngestionReport:
    """Run the full 4-step ingestion pipeline on a spec PDF.

    Args:
        pdf_path:  Path to the protocol spec PDF.
        protocol:  Protocol identifier (auto-detected if empty).
        version:   Spec version for metadata.

    Returns:
        IngestionReport with counts from each step.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"Spec PDF not found: {pdf_path}")

    logger.info("=" * 60)
    logger.info("Starting 4-step ingestion: %s", pdf_path.name)
    logger.info("=" * 60)

    # Auto-detect protocol
    if not protocol:
        protocol = _detect_protocol(pdf_path)
        logger.info("Auto-detected protocol: %s", protocol)

    # ── Step 1: Structure Parsing ──────────────────────────────────────
    logger.info("Step 1: Structure Parsing (TOC + layout)...")
    from vlsi_verif.rag.structure_parser import extract_toc, classify_page_elements

    toc = extract_toc(pdf_path)
    text_elements, table_elements, image_elements = classify_page_elements(pdf_path, toc)

    # Count total pages
    import fitz
    doc = fitz.open(str(pdf_path))
    total_pages = len(doc)
    doc.close()

    logger.info(
        "Step 1 done: %d TOC entries, %d text blocks, %d table blocks, %d image blocks",
        len(toc), len(text_elements), len(table_elements), len(image_elements),
    )

    # ── Step 2: Table Extraction → PostgreSQL ──────────────────────────
    logger.info("Step 2: Table Extraction...")
    from vlsi_verif.rag.table_extractor import extract_tables, table_to_signals
    from vlsi_verif.rag.table_extractor import extract_signal_tables_from_text

    extracted_tables = extract_tables(pdf_path, table_elements, toc)

    # Step 2B: Borderless table fallback (text-based, scoped to signal chapters)
    borderless_tables = extract_signal_tables_from_text(text_elements, toc, protocol)
    extracted_tables.extend(borderless_tables)

    total_signals = 0

    for table in extracted_tables:
        signals = table_to_signals(table, protocol)
        total_signals += len(signals)

        # Store in PostgreSQL (graceful if not available)
        try:
            from vlsi_verif.knowledge_base.postgres import PostgresSignalStore
            pg = PostgresSignalStore()
            pg.connect()

            # Ensure baseline exists
            if not pg.protocol_exists(protocol):
                pg.store_baseline(protocol, version=version)

            # Store signals
            if signals:
                pg.store_signals(protocol, signals)

            # Store raw table
            pg.store_raw_table(
                protocol=protocol,
                table_ref=table.table_ref,
                caption=table.caption,
                source_page=table.source_page,
                section=table.section,
                data={"headers": table.headers, "rows": table.rows},
            )
        except Exception as e:
            logger.debug("PostgreSQL not available, skipping: %s", e)

    logger.info(
        "Step 2 done: %d tables (%d grid + %d borderless), %d signals extracted",
        len(extracted_tables), len(extracted_tables) - len(borderless_tables),
        len(borderless_tables), total_signals,
    )

    # ── Step 3: Section-Aware Chunking → ChromaDB ──────────────────────
    logger.info("Step 3: Section-Aware Chunking...")
    from vlsi_verif.rag.section_chunker import build_parent_chunks, split_children

    parents = build_parent_chunks(text_elements, toc, protocol)
    children = split_children(parents, chunk_size=250, chunk_overlap=50)

    # Store in ChromaDB
    chunks_stored = 0
    try:
        from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
        store = ChromaRuleStore()

        parent_dicts = [p.model_dump() for p in parents]
        child_dicts = [c.model_dump() for c in children]
        chunks_stored = store.add_chunks_with_parents(child_dicts, parent_dicts)
    except Exception as e:
        logger.warning("ChromaDB storage failed: %s", e)

    logger.info("Step 3 done: %d parents, %d children -> %d stored", len(parents), len(children), chunks_stored)

    # ── Step 4: Vision Extraction → ChromaDB ───────────────────────────
    logger.info("Step 4: Vision Extraction (waveforms + figures)...")
    from vlsi_verif.rag.vision_extractor import filter_waveform_images, process_all_waveforms
    from vlsi_verif.rag.structure_parser import detect_figure_regions

    # 4A: Embedded raster images
    waveforms = filter_waveform_images(image_elements)

    # 4B: Vector graphics detected via "Figure X-Y" captions
    figure_regions = detect_figure_regions(pdf_path, text_elements)
    waveforms.extend(figure_regions)

    captions = process_all_waveforms(pdf_path, waveforms, toc, protocol)

    images_processed = len(captions)
    images_skipped = len(image_elements) - len(filter_waveform_images(image_elements))

    # Store vision-derived text in ChromaDB as chunks
    if captions:
        try:
            from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
            store = ChromaRuleStore()

            vision_docs = [c.description_text for c in captions]
            vision_metas = [
                {
                    "protocol": protocol,
                    "section": c.section,
                    "type": "vision",
                    "image_page": str(c.image_page),
                    "parent_id": c.parent_id,
                }
                for c in captions
            ]
            vision_ids = [f"{protocol}_V_{c.image_page}_{i}" for i, c in enumerate(captions)]

            store._collection.upsert(
                ids=vision_ids,
                documents=vision_docs,
                metadatas=vision_metas,
            )
            logger.info("Stored %d vision chunks in ChromaDB", len(captions))
        except Exception as e:
            logger.warning("Vision chunk storage failed: %s", e)

    logger.info(
        "Step 4 done: %d waveforms processed (%d figures detected), %d skipped",
        images_processed, len(figure_regions), images_skipped,
    )

    # ── Save baseline to knowledge store ───────────────────────────────
    try:
        from vlsi_verif.knowledge_base import save_baseline
        from vlsi_verif.agents.spec_analyzer_full import extract_rules_regex

        all_text = " ".join(e.content for e in text_elements)
        rules = extract_rules_regex(all_text)

        all_signals: list[dict] = []
        for table in extracted_tables:
            all_signals.extend(table_to_signals(table, protocol))

        save_baseline(protocol, {
            "version": version,
            "signal_definitions": all_signals,
            "protocol_rules": rules,
        })
    except Exception as e:
        logger.debug("Baseline save skipped: %s", e)

    # ── Build report ───────────────────────────────────────────────────
    report = IngestionReport(
        protocol=protocol,
        version=version,
        pdf_path=str(pdf_path),
        total_pages=total_pages,
        toc_entries=len(toc),
        tables_extracted=len(extracted_tables),
        signals_extracted=total_signals,
        parent_chunks=len(parents),
        child_chunks=len(children),
        images_processed=images_processed,
        images_skipped=images_skipped,
    )

    logger.info("=" * 60)
    logger.info("Ingestion complete: %s", report.model_dump_json(indent=2))
    logger.info("=" * 60)

    return report

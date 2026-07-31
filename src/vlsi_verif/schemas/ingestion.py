"""Ingestion pipeline data contracts.

Pure domain models — no infrastructure imports. Used across all 4 ingestion
steps to pass structured data between pipeline stages.

Layer: **Entities** (innermost ring of Clean Architecture).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TOCEntry(BaseModel):
    """A single entry in the PDF Table of Contents (bookmark tree).

    Extracted by ``fitz.Document.get_toc()`` in Step 1.
    """

    level: int = Field(description="Heading depth: 1 = Chapter, 2 = Section, 3 = Subsection")
    title: str = Field(description="Heading text, e.g. 'Channel Handshake'")
    page_number: int = Field(description="1-indexed page number where this heading starts")


class PageElement(BaseModel):
    """A classified content block on a PDF page.

    After layout analysis in Step 1, every block on a page is tagged as
    one of: text, table, or image.
    """

    page: int = Field(description="0-indexed page number")
    bbox: tuple[float, float, float, float] = Field(
        description="Bounding box (x0, y0, x1, y1) in PDF coordinates",
    )
    element_type: Literal["text", "table", "image"] = Field(
        description="Content classification: text, table, or image",
    )
    content: str = Field(
        default="",
        description="Raw text content (for text blocks) or empty for table/image",
    )
    image_index: int | None = Field(
        default=None,
        description="Index into page.get_images() for image elements",
    )


class ExtractedTable(BaseModel):
    """A table extracted from the PDF, cleaned and structured.

    Output of Step 2. Ready for PostgreSQL INSERT.
    """

    table_ref: str = Field(
        description="Table identifier from the spec, e.g. 'Table 2-2'",
    )
    caption: str = Field(default="", description="Table caption/title")
    source_page: int = Field(description="0-indexed page where the table was found")
    headers: list[str] = Field(
        default_factory=list,
        description="Column header names",
    )
    rows: list[list[str]] = Field(
        default_factory=list,
        description="Table data rows (list of lists)",
    )
    section: str = Field(
        default="",
        description="Section heading the table belongs to",
    )


class ParentChunk(BaseModel):
    """A full-section text block for LLM context.

    Step 3 groups text by section to create parent chunks (1000-1500 tokens).
    When a child chunk matches a query, the full parent is retrieved for the LLM.
    """

    chunk_id: str = Field(description="Unique ID, e.g. 'AXI4_P_3.1'")
    protocol: str = Field(description="Protocol identifier")
    chapter: int = Field(default=0, description="Chapter number")
    section: str = Field(description="Section identifier, e.g. '3.1'")
    title: str = Field(default="", description="Section heading text")
    content: str = Field(description="Full section text content")
    token_count: int = Field(default=0, description="Approximate token count")


class ChildChunk(BaseModel):
    """A small embedding-sized chunk derived from a parent.

    Step 3 splits parents into children (200-300 tokens, 50 token overlap)
    for vector embedding in ChromaDB.
    """

    chunk_id: str = Field(description="Unique ID, e.g. 'AXI4_C_3.1_0'")
    parent_id: str = Field(description="Reference to the parent chunk")
    protocol: str = Field(description="Protocol identifier")
    chapter: int = Field(default=0, description="Chapter number")
    section: str = Field(description="Section identifier")
    content: str = Field(description="Chunk text for embedding")
    token_count: int = Field(default=0, description="Approximate token count")


class WaveformCaption(BaseModel):
    """Text description of a timing waveform image.

    Step 4 uses Gemini Vision to translate waveform diagrams into
    structured text descriptions of timing rules.
    """

    image_page: int = Field(description="Page where the waveform was found")
    section: str = Field(description="Section the waveform belongs to")
    parent_id: str = Field(default="", description="Parent chunk ID for context")
    description_text: str = Field(
        description="LLM-generated text description of the waveform timing",
    )
    signals_mentioned: list[str] = Field(
        default_factory=list,
        description="Signal names visible in the waveform (e.g. ACLK, AWVALID)",
    )


class IngestionReport(BaseModel):
    """Summary report of a completed ingestion run.

    Returned by the orchestrator after all 4 steps complete.
    """

    protocol: str = Field(description="Protocol that was ingested")
    version: str = Field(default="", description="Spec version")
    pdf_path: str = Field(default="", description="Source PDF path")
    total_pages: int = Field(default=0, description="Total PDF pages")
    toc_entries: int = Field(default=0, description="TOC entries extracted")
    tables_extracted: int = Field(default=0, description="Tables → PostgreSQL")
    signals_extracted: int = Field(default=0, description="Signal definitions found")
    parent_chunks: int = Field(default=0, description="Parent chunks created")
    child_chunks: int = Field(default=0, description="Child chunks → ChromaDB")
    images_processed: int = Field(default=0, description="Waveform images → text")
    images_skipped: int = Field(default=0, description="Non-waveform images skipped")

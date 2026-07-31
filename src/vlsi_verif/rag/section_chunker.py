"""Step 3 — Section-Aware Chunking: text → parent/child chunks → ChromaDB.

Groups text blocks by section (using TOC from Step 1), creates parent chunks
for full context, then splits into smaller child chunks for vector embedding.

Layer: **Use Cases** (depends on Entities).
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from vlsi_verif.schemas.ingestion import (
    ChildChunk,
    PageElement,
    ParentChunk,
    TOCEntry,
)

logger = logging.getLogger(__name__)

# Rough token estimate: 1 token ≈ 4 chars for English text
_CHARS_PER_TOKEN = 4


def _estimate_tokens(text: str) -> int:
    """Rough token count estimate."""
    return len(text) // _CHARS_PER_TOKEN


def _section_id(title: str) -> str:
    """Extract section number from title, e.g. '3.1 Handshake' → '3.1'."""
    m = re.match(r"((?:\d+\.)*\d+)", title)
    return m.group(1) if m else title[:30].replace(" ", "_")


def _chapter_from_section(section_id: str) -> int:
    """Extract chapter number from section ID, e.g. '3.1' → 3."""
    try:
        return int(section_id.split(".")[0])
    except (ValueError, IndexError):
        return 0


# ---------------------------------------------------------------------------
# Parent Chunk Builder
# ---------------------------------------------------------------------------

def build_parent_chunks(
    text_elements: list[PageElement],
    toc: list[TOCEntry],
    protocol: str,
    max_parent_tokens: int = 1500,
) -> list[ParentChunk]:
    """Group text blocks by section to create parent chunks.

    Each parent chunk contains the full text of one section, prefixed
    with a Markdown heading for context.

    Args:
        text_elements:     Text blocks from Step 1, sorted by page.
        toc:              Table of Contents entries from Step 1.
        protocol:         Protocol identifier (e.g. 'AXI4').
        max_parent_tokens: Maximum tokens per parent chunk.

    Returns:
        List of ParentChunk models.
    """
    if not text_elements:
        return []

    # Build page → section mapping from TOC
    page_to_section = _build_page_section_map(toc)

    # Group text elements by section
    section_texts: dict[str, list[str]] = {}
    section_titles: dict[str, str] = {}

    for elem in sorted(text_elements, key=lambda e: (e.page, e.bbox[1])):
        section_title = page_to_section.get(elem.page, "")
        if not section_title and toc:
            # Find closest section before this page
            for entry in reversed(toc):
                if entry.page_number - 1 <= elem.page:
                    section_title = entry.title
                    break

        sec_id = _section_id(section_title) if section_title else f"page_{elem.page}"

        if sec_id not in section_texts:
            section_texts[sec_id] = []
            section_titles[sec_id] = section_title or f"Page {elem.page + 1}"

        section_texts[sec_id].append(elem.content)

    # Build parent chunks
    parents: list[ParentChunk] = []

    for sec_id, texts in section_texts.items():
        title = section_titles[sec_id]
        chapter = _chapter_from_section(sec_id)

        # Prefix with Markdown heading
        full_content = f"### {title}\n\n" + "\n\n".join(texts)
        token_count = _estimate_tokens(full_content)

        # Split oversized parents
        if token_count > max_parent_tokens:
            sub_chunks = _split_oversized_parent(full_content, max_parent_tokens)
            for i, sub in enumerate(sub_chunks):
                chunk_id = f"{protocol}_P_{sec_id}_{i}"
                parents.append(ParentChunk(
                    chunk_id=chunk_id,
                    protocol=protocol,
                    chapter=chapter,
                    section=sec_id,
                    title=title,
                    content=sub,
                    token_count=_estimate_tokens(sub),
                ))
        else:
            chunk_id = f"{protocol}_P_{sec_id}"
            parents.append(ParentChunk(
                chunk_id=chunk_id,
                protocol=protocol,
                chapter=chapter,
                section=sec_id,
                title=title,
                content=full_content,
                token_count=token_count,
            ))

    logger.info("Built %d parent chunks for %s", len(parents), protocol)
    return parents


def _build_page_section_map(toc: list[TOCEntry]) -> dict[int, str]:
    """Build a mapping from 0-indexed page number to section title."""
    page_map: dict[int, str] = {}
    if not toc:
        return page_map

    for i, entry in enumerate(toc):
        page_start = entry.page_number - 1  # Convert to 0-indexed
        # Page range: until next TOC entry
        page_end = (toc[i + 1].page_number - 1) if i + 1 < len(toc) else page_start + 10
        for p in range(page_start, page_end):
            if p not in page_map:
                page_map[p] = entry.title

    return page_map


def _split_oversized_parent(text: str, max_tokens: int) -> list[str]:
    """Split an oversized parent into smaller pieces at paragraph boundaries."""
    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for para in paragraphs:
        para_tokens = _estimate_tokens(para)
        if current_tokens + para_tokens > max_tokens and current:
            chunks.append("\n\n".join(current))
            current = [para]
            current_tokens = para_tokens
        else:
            current.append(para)
            current_tokens += para_tokens

    if current:
        chunks.append("\n\n".join(current))

    return chunks


# ---------------------------------------------------------------------------
# Child Chunk Splitter
# ---------------------------------------------------------------------------

def split_children(
    parents: list[ParentChunk],
    chunk_size: int = 250,
    chunk_overlap: int = 50,
) -> list[ChildChunk]:
    """Split parent chunks into smaller child chunks for embedding.

    Uses recursive character splitting with overlap to maintain
    context across chunk boundaries.

    Args:
        parents:       Parent chunks from ``build_parent_chunks()``.
        chunk_size:    Target size in tokens for each child.
        chunk_overlap: Overlap in tokens between consecutive children.

    Returns:
        List of ChildChunk models.
    """
    children: list[ChildChunk] = []

    for parent in parents:
        child_texts = _recursive_split(
            parent.content,
            max_chars=chunk_size * _CHARS_PER_TOKEN,
            overlap_chars=chunk_overlap * _CHARS_PER_TOKEN,
        )

        for i, text in enumerate(child_texts):
            child_id = f"{parent.chunk_id.replace('_P_', '_C_')}_{i}"
            children.append(ChildChunk(
                chunk_id=child_id,
                parent_id=parent.chunk_id,
                protocol=parent.protocol,
                chapter=parent.chapter,
                section=parent.section,
                content=text,
                token_count=_estimate_tokens(text),
            ))

    logger.info(
        "Split %d parents into %d children (size=%d, overlap=%d)",
        len(parents), len(children), chunk_size, chunk_overlap,
    )
    return children


def _recursive_split(
    text: str,
    max_chars: int = 1000,
    overlap_chars: int = 200,
) -> list[str]:
    """Split text recursively at natural boundaries.

    Split hierarchy: double newline → single newline → sentence → space.
    """
    if len(text) <= max_chars:
        return [text] if text.strip() else []

    # Try splitting at double newlines first
    for separator in ["\n\n", "\n", ". ", " "]:
        parts = text.split(separator)
        if len(parts) <= 1:
            continue

        chunks: list[str] = []
        current = parts[0]

        for part in parts[1:]:
            candidate = current + separator + part
            if len(candidate) > max_chars and current.strip():
                chunks.append(current.strip())
                # Overlap: keep the end of current chunk
                if overlap_chars > 0 and len(current) > overlap_chars:
                    current = current[-overlap_chars:] + separator + part
                else:
                    current = part
            else:
                current = candidate

        if current.strip():
            chunks.append(current.strip())

        if len(chunks) > 1:
            return chunks

    # Last resort: hard split at max_chars
    chunks = []
    for i in range(0, len(text), max_chars - overlap_chars):
        chunk = text[i : i + max_chars]
        if chunk.strip():
            chunks.append(chunk.strip())
    return chunks

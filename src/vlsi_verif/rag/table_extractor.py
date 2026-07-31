"""Step 2 — Tabular Extraction: PDF tables → cleaned data → PostgreSQL.

Processes bounding boxes tagged as ``table`` in Step 1. Extracts structured
grid data, cleans noise, and stores signal definitions in PostgreSQL.

Layer: **Use Cases** (depends on Entities + Adapter interfaces).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from vlsi_verif.schemas.ingestion import ExtractedTable, PageElement, TOCEntry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Table Extraction
# ---------------------------------------------------------------------------

def extract_tables(
    pdf_path: str | Path,
    table_elements: list[PageElement],
    toc: list[TOCEntry] | None = None,
) -> list[ExtractedTable]:
    """Extract structured table data from PDF pages.

    Uses PyMuPDF ``find_tables()`` (fitz 1.23+) as primary extractor.
    Falls back to regex-based extraction if find_tables is unavailable.
    """
    if not table_elements:
        return []

    import fitz

    doc = fitz.open(str(pdf_path))
    extracted: list[ExtractedTable] = []
    table_counter = 0

    # Group table elements by page
    pages_with_tables = sorted({te.page for te in table_elements})

    for page_num in pages_with_tables:
        page = doc[page_num]

        try:
            page_tables = page.find_tables()
        except AttributeError:
            logger.warning("fitz.find_tables() not available, skipping page %d", page_num)
            continue

        for tab in page_tables.tables:
            table_counter += 1
            raw_data = tab.extract()

            if not raw_data or len(raw_data) < 2:
                continue

            # Clean the raw table
            cleaned = _clean_table(raw_data)
            if not cleaned:
                continue

            headers = cleaned[0]
            rows = cleaned[1:]

            # Detect table reference (e.g. "Table 2-2") from surrounding text
            table_ref = _detect_table_ref(page, tab.bbox, table_counter)

            # Find section from TOC
            section = _find_section_for_page(page_num, toc) if toc else ""

            extracted.append(ExtractedTable(
                table_ref=table_ref,
                caption=_extract_caption(page, tab.bbox),
                source_page=page_num,
                headers=headers,
                rows=rows,
                section=section,
            ))

    doc.close()
    logger.info("Extracted %d tables from %s", len(extracted), Path(pdf_path).name)
    return extracted


def _clean_table(raw_data: list[list[str | None]]) -> list[list[str]]:
    """Clean raw table data: remove empty cols, fill merged cells, normalize."""
    if not raw_data:
        return []

    # Replace None with empty string
    cleaned = [
        [str(cell).strip() if cell is not None else "" for cell in row]
        for row in raw_data
    ]

    # Remove completely empty columns
    n_cols = len(cleaned[0]) if cleaned else 0
    empty_cols: set[int] = set()
    for col_idx in range(n_cols):
        if all(row[col_idx] == "" for row in cleaned if col_idx < len(row)):
            empty_cols.add(col_idx)

    if empty_cols:
        cleaned = [
            [cell for i, cell in enumerate(row) if i not in empty_cols]
            for row in cleaned
        ]

    # Fill merged cells (empty cell → value from above)
    for row_idx in range(1, len(cleaned)):
        for col_idx in range(len(cleaned[row_idx])):
            if cleaned[row_idx][col_idx] == "" and row_idx > 0:
                if col_idx < len(cleaned[row_idx - 1]):
                    cleaned[row_idx][col_idx] = cleaned[row_idx - 1][col_idx]

    # Remove rows that are entirely empty
    cleaned = [row for row in cleaned if any(cell != "" for cell in row)]

    return cleaned


def _detect_table_ref(page, bbox, fallback_idx: int) -> str:
    """Detect table reference like 'Table 2-2' from text near the table."""
    # Search above the table bbox for "Table X-Y" pattern
    search_rect = (bbox[0], max(0, bbox[1] - 50), bbox[2], bbox[1])

    try:
        text_above = page.get_text("text", clip=search_rect)
        match = re.search(r"Table\s+[\dA-Z]+-\d+", text_above, re.IGNORECASE)
        if match:
            return match.group(0)
    except Exception:
        pass

    return f"Table-{fallback_idx}"


def _extract_caption(page, bbox) -> str:
    """Extract table caption from text immediately above the table."""
    search_rect = (bbox[0], max(0, bbox[1] - 40), bbox[2], bbox[1])
    try:
        text = page.get_text("text", clip=search_rect).strip()
        return text[:200] if text else ""
    except Exception:
        return ""


def _find_section_for_page(page_num: int, toc: list[TOCEntry]) -> str:
    """Find the section heading for a given page number."""
    # page_num is 0-indexed, toc page_number is 1-indexed
    target = page_num + 1
    current_section = ""
    for entry in toc:
        if entry.page_number <= target:
            current_section = entry.title
        else:
            break
    return current_section


# ---------------------------------------------------------------------------
# Signal Mapping
# ---------------------------------------------------------------------------

# Common column name patterns for signal tables
_NAME_COLS = {"signal", "name", "port", "pin", "signal name"}
_DIR_COLS = {"source", "direction", "dir", "type", "driven by"}
_WIDTH_COLS = {"width", "bits", "size", "bus width", "bit width"}
_DESC_COLS = {"description", "desc", "function", "comment", "notes"}


def _match_col(header: str, patterns: set[str]) -> bool:
    """Check if a header matches any of the expected patterns."""
    h = header.lower().strip()
    return any(p in h for p in patterns)


def table_to_signals(
    table: ExtractedTable,
    protocol: str,
) -> list[dict[str, str]]:
    """Map an extracted table to signal definitions for PostgreSQL.

    Detects columns for name, direction, width, description by matching
    header patterns. Returns empty list if the table doesn't look like
    a signal definition table.
    """
    if not table.headers or not table.rows:
        return []

    # Map headers to column roles
    col_map: dict[str, int] = {}
    for idx, hdr in enumerate(table.headers):
        if _match_col(hdr, _NAME_COLS) and "name" not in col_map:
            col_map["name"] = idx
        elif _match_col(hdr, _DIR_COLS) and "direction" not in col_map:
            col_map["direction"] = idx
        elif _match_col(hdr, _WIDTH_COLS) and "width" not in col_map:
            col_map["width"] = idx
        elif _match_col(hdr, _DESC_COLS) and "description" not in col_map:
            col_map["description"] = idx

    # Must have at least a name column to be a signal table
    if "name" not in col_map:
        return []

    signals: list[dict[str, str]] = []
    for row in table.rows:
        name = row[col_map["name"]] if col_map["name"] < len(row) else ""
        if not name or name == table.headers[col_map["name"]]:
            continue  # Skip header repeat or empty

        signal = {
            "name": name.strip(),
            "direction": "",
            "width": "",
            "description": "",
        }

        if "direction" in col_map and col_map["direction"] < len(row):
            signal["direction"] = row[col_map["direction"]].strip().lower()
        if "width" in col_map and col_map["width"] < len(row):
            signal["width"] = row[col_map["width"]].strip()
        if "description" in col_map and col_map["description"] < len(row):
            signal["description"] = row[col_map["description"]].strip()

        signals.append(signal)

    return signals


# ---------------------------------------------------------------------------
# Borderless Table Extraction (text-based fallback)
# ---------------------------------------------------------------------------

# Keywords that indicate a page may contain signal definitions
_SIGNAL_KEYWORDS = {"signal", "channel", "definition", "description", "port"}

# Section TITLE patterns that indicate signal definition chapters
# Works across protocols: AXI4 Ch.2, APB Ch.3, AHB Ch.5, PCIe, etc.
_SIGNAL_TITLE_PATTERNS = {
    "signal description", "signal properties", "interface signal",
    "signal definition", "port description", "pin description",
    "channel signal", "signal summary", "signal list",
}


def _is_signal_chapter(section: str, page_text: str) -> bool:
    """Check if a page is likely to contain signal definitions.

    Uses TITLE-BASED heuristic (not hardcoded chapter numbers) so it works
    across different protocol specs where signal tables may be in any chapter.
    """
    section_lower = section.lower()
    text_lower = page_text.lower()

    # Primary: check section TITLE for signal-related patterns
    for pattern in _SIGNAL_TITLE_PATTERNS:
        if pattern in section_lower:
            return True

    # Secondary: generic "signal" in title (e.g. "2.3 Write address channel signals")
    if "signal" in section_lower and any(w in section_lower for w in ("channel", "write", "read", "address", "data")):
        return True

    # Tertiary: check page text for high density of signal keywords
    keyword_count = sum(1 for kw in _SIGNAL_KEYWORDS if kw in text_lower)
    return keyword_count >= 3  # Raised from 2 to 3 for stricter filtering


def extract_signal_tables_from_text(
    text_elements: list[PageElement],
    toc: list[TOCEntry] | None = None,
    protocol: str = "",
) -> list[ExtractedTable]:
    """Extract signal tables from text blocks (borderless table fallback).

    Scans text blocks for structured signal definitions that aren't
    detected by find_tables() — common in AMBA specs where signal
    tables use formatting (bold, indentation) instead of grid lines.

    Only processes pages in signal-related chapters (Chapter 2,
    sections with 'signal' or 'channel' keywords).
    """
    tables: list[ExtractedTable] = []

    # Group text elements by page
    page_texts: dict[int, list[PageElement]] = {}
    for elem in text_elements:
        page_texts.setdefault(elem.page, []).append(elem)

    # Table detection pattern: "Table X-Y" followed by signal-like content
    table_header_re = re.compile(
        r"Table\s+([\dA-Z]+-\d+)\s*[:\.]?\s*(.*)",
        re.IGNORECASE,
    )

    # Signal line pattern: SIGNAL_NAME description or SIGNAL_NAME - description
    signal_line_re = re.compile(
        r"^([A-Z][A-Z0-9_]{2,})\s+[-:]?\s*(.+)",
        re.MULTILINE,
    )

    for page_num, elements in sorted(page_texts.items()):
        # Get section for scope checking
        section = ""
        if toc:
            for entry in reversed(toc):
                if entry.page_number - 1 <= page_num:
                    section = entry.title
                    break

        full_text = "\n".join(e.content for e in elements)

        # Scope guard: only process signal-related pages
        if not _is_signal_chapter(section, full_text):
            continue

        # Find "Table X-Y" references in text
        for match in table_header_re.finditer(full_text):
            table_ref = f"Table {match.group(1)}"
            caption = match.group(2).strip()

            # Extract signal lines following the table reference
            start_pos = match.end()
            remaining = full_text[start_pos:start_pos + 2000]

            signals_found = signal_line_re.findall(remaining)
            if len(signals_found) >= 2:  # At least 2 signals = likely a signal table
                rows = [[name, desc] for name, desc in signals_found]
                tables.append(ExtractedTable(
                    table_ref=table_ref,
                    caption=caption,
                    source_page=page_num,
                    headers=["Signal", "Description"],
                    rows=rows,
                    section=section,
                ))

    if tables:
        logger.info("Extracted %d borderless signal tables from text", len(tables))
    return tables


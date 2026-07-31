"""Step 1 — Structure Parsing: TOC extraction + page layout classification.

Extracts the Table of Contents (bookmark tree) from a PDF and classifies
every content block on each page as text, table, or image.

Layer: **Use Cases** (depends only on Entities).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from vlsi_verif.schemas.ingestion import TOCEntry, PageElement

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# TOC Extraction
# ---------------------------------------------------------------------------

def extract_toc(pdf_path: str | Path) -> list[TOCEntry]:
    """Extract Table of Contents from PDF bookmarks via PyMuPDF.

    Uses ``fitz.Document.get_toc()`` which returns ``[[level, title, page], ...]``.
    Falls back to regex-based heading detection if no bookmarks are found.
    """
    import fitz

    doc = fitz.open(str(pdf_path))
    raw_toc = doc.get_toc()

    entries: list[TOCEntry] = []
    if raw_toc:
        for level, title, page in raw_toc:
            entries.append(TOCEntry(
                level=level,
                title=title.strip(),
                page_number=page,
            ))
        logger.info("Extracted %d TOC entries from bookmarks", len(entries))
    else:
        # Fallback: scan for numbered headings in page text
        logger.info("No bookmarks found, scanning for headings...")
        entries = _scan_headings(doc)

    doc.close()
    return entries


def _scan_headings(doc) -> list[TOCEntry]:
    """Fallback: detect section headings by font size and numbering pattern."""
    heading_re = re.compile(
        r"^((?:\d+\.)+\d*)\s+(.+)",
        re.MULTILINE,
    )
    entries: list[TOCEntry] = []
    seen_titles: set[str] = set()

    for page_num in range(len(doc)):
        page = doc[page_num]
        blocks = page.get_text("dict")["blocks"]

        for block in blocks:
            if block.get("type") != 0:  # text block
                continue
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line.get("spans", []))
                text = text.strip()

                # Check for numbered heading pattern
                m = heading_re.match(text)
                if m and text not in seen_titles:
                    seen_titles.add(text)
                    section_num = m.group(1)
                    level = section_num.count(".")
                    if level == 0:
                        level = 1
                    entries.append(TOCEntry(
                        level=min(level, 3),
                        title=text,
                        page_number=page_num + 1,  # 1-indexed
                    ))

    logger.info("Scanned %d headings from page text", len(entries))
    return entries


# ---------------------------------------------------------------------------
# Page Layout Classification
# ---------------------------------------------------------------------------

def classify_page_elements(
    pdf_path: str | Path,
    toc: list[TOCEntry] | None = None,
) -> tuple[list[PageElement], list[PageElement], list[PageElement]]:
    """Classify every content block on each page as text, table, or image.

    Uses PyMuPDF's block analysis: ``page.get_text("dict")`` for text/image
    blocks and ``page.find_tables()`` for table regions.

    Returns:
        (text_elements, table_elements, image_elements)
    """
    import fitz

    doc = fitz.open(str(pdf_path))
    texts: list[PageElement] = []
    tables: list[PageElement] = []
    images: list[PageElement] = []

    for page_num in range(len(doc)):
        page = doc[page_num]

        # Detect table regions first (fitz 1.23+)
        table_bboxes: list[tuple[float, ...]] = []
        try:
            page_tables = page.find_tables()
            for tab in page_tables.tables:
                bbox = tab.bbox
                table_bboxes.append(bbox)
                tables.append(PageElement(
                    page=page_num,
                    bbox=(bbox[0], bbox[1], bbox[2], bbox[3]),
                    element_type="table",
                ))
        except AttributeError:
            # fitz version doesn't support find_tables
            pass

        # Extract text and image blocks
        page_dict = page.get_text("dict")

        for block in page_dict.get("blocks", []):
            # PyMuPDF stores bbox as a tuple in block["bbox"]
            block_bbox = block.get("bbox")
            if not block_bbox or len(block_bbox) != 4:
                continue
            bbox = tuple(block_bbox)

            # Skip if inside a detected table region
            if _bbox_overlaps_any(bbox, table_bboxes):
                continue

            if block.get("type") == 0:  # Text block
                content = ""
                for line in block.get("lines", []):
                    line_text = "".join(
                        span["text"] for span in line.get("spans", [])
                    )
                    content += line_text + "\n"
                content = content.strip()

                if content and len(content) > 5:  # Skip tiny fragments
                    texts.append(PageElement(
                        page=page_num,
                        bbox=bbox,
                        element_type="text",
                        content=content,
                    ))

            elif block.get("type") == 1:  # Image block
                # Get image dimensions to filter small icons
                width = bbox[2] - bbox[0]
                height = bbox[3] - bbox[1]

                if width > 50 and height > 30:  # Skip tiny icons
                    images.append(PageElement(
                        page=page_num,
                        bbox=bbox,
                        element_type="image",
                    ))

    doc.close()

    logger.info(
        "Classified page elements: %d text, %d table, %d image blocks",
        len(texts), len(tables), len(images),
    )
    return texts, tables, images


def _bbox_overlaps_any(
    bbox: tuple[float, ...],
    regions: list[tuple[float, ...]],
    threshold: float = 0.5,
) -> bool:
    """Check if a bbox overlaps with any region by more than threshold ratio."""
    for region in regions:
        overlap = _compute_overlap(bbox, region)
        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        if area > 0 and overlap / area > threshold:
            return True
    return False


def _compute_overlap(
    a: tuple[float, ...],
    b: tuple[float, ...],
) -> float:
    """Compute the area of intersection between two bounding boxes."""
    x_overlap = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    y_overlap = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return x_overlap * y_overlap


# ---------------------------------------------------------------------------
# Figure Region Detection (for vector graphics / timing diagrams)
# ---------------------------------------------------------------------------

def detect_figure_regions(
    pdf_path: str | Path,
    text_elements: list[PageElement],
) -> list[PageElement]:
    """Detect figure/waveform regions from 'Figure X-Y' captions in text.

    Many technical PDFs (like AMBA specs) draw timing waveforms using
    vector PDF drawing commands — these won't appear as embedded images.
    This function finds figures by locating their caption text and
    inferring the bounding box of the diagram.

    Scans BOTH above and below the caption because:
        - Some specs place captions ABOVE figures
        - Some specs place captions BELOW figures

    Uses PyMuPDF page.get_pixmap() to render the figure region as a
    raster image for Gemini Vision processing.
    """
    import fitz

    figure_re = re.compile(
        r"Figure\s+([\dA-Z]+-\d+)\s*[:\.]?\s*(.*)",
        re.IGNORECASE,
    )

    figure_elements: list[PageElement] = []
    doc = fitz.open(str(pdf_path))

    for elem in text_elements:
        match = figure_re.search(elem.content)
        if not match:
            continue

        page = doc[elem.page]
        page_width = page.rect.width
        page_height = page.rect.height
        caption_y_center = (elem.bbox[1] + elem.bbox[3]) / 2

        # Strategy: scan for the figure region both ABOVE and BELOW caption
        # Figures are typically 150-350pt tall, spanning most of page width

        # Region ABOVE caption (caption below figure)
        region_above = (
            20,                              # left margin
            max(50, caption_y_center - 300),  # top bound
            page_width - 20,                 # right margin
            caption_y_center - 5,            # just above caption
        )

        # Region BELOW caption (caption above figure)
        region_below = (
            20,
            caption_y_center + 5,             # just below caption
            page_width - 20,
            min(page_height - 50, caption_y_center + 300),
        )

        above_height = region_above[3] - region_above[1]
        below_height = region_below[3] - region_below[1]

        # Primary: count vector drawing commands (lines/curves) in each region
        # This is far more reliable than text density for waveform diagrams
        drawings_above = 0
        drawings_below = 0
        try:
            for d in page.get_drawings():
                d_rect = d.get("rect")
                if not d_rect:
                    continue
                d_center_y = (d_rect.y0 + d_rect.y1) / 2
                if region_above[1] <= d_center_y <= region_above[3]:
                    drawings_above += 1
                elif region_below[1] <= d_center_y <= region_below[3]:
                    drawings_below += 1
        except Exception:
            pass  # get_drawings() may not be available in all fitz versions

        # Fallback: text density comparison (less text = more likely graphics)
        text_above = page.get_text("text", clip=fitz.Rect(*region_above)).strip()
        text_below = page.get_text("text", clip=fitz.Rect(*region_below)).strip()

        # Decision logic: prefer drawings count, fallback to text density
        if drawings_above > 0 or drawings_below > 0:
            # Use vector drawing density as primary signal
            if drawings_above > drawings_below and above_height > 50:
                figure_bbox = region_above
            elif drawings_below > 0 and below_height > 50:
                figure_bbox = region_below
            elif above_height > 50:
                figure_bbox = region_above
            else:
                continue
        elif above_height > 50 and (len(text_above) < len(text_below) or below_height < 30):
            figure_bbox = region_above
        elif below_height > 50:
            figure_bbox = region_below
        else:
            continue  # No valid region found

        figure_elements.append(PageElement(
            page=elem.page,
            bbox=figure_bbox,
            element_type="image",
            content=f"Figure {match.group(1)}: {match.group(2).strip()}",
        ))

    doc.close()

    logger.info("Detected %d figure regions from text captions", len(figure_elements))
    return figure_elements


def render_figure_region(
    pdf_path: str | Path,
    figure: PageElement,
    zoom: float = 2.0,
) -> bytes | None:
    """Render a figure region from the PDF page as PNG bytes.

    Uses PyMuPDF page.get_pixmap() with matrix scaling for quality.
    No external dependencies (no Poppler needed).

    Args:
        pdf_path: Path to the source PDF.
        figure:   PageElement with the figure bounding box.
        zoom:     Rendering scale factor (2.0 = 144 DPI).

    Returns:
        PNG image bytes, or None on failure.
    """
    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        page = doc[figure.page]

        clip = fitz.Rect(*figure.bbox)
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, clip=clip)
        image_bytes = pix.tobytes("png")

        doc.close()
        return image_bytes

    except Exception as e:
        logger.warning("Failed to render figure on page %d: %s", figure.page, e)
        return None


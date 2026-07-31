"""Step 4 — Vision Extraction: waveform images → Gemini Vision → text → ChromaDB.

Filters timing waveform images from the PDF, uses Gemini Vision to translate
them into structured text descriptions, and stores the results in ChromaDB.

Layer: **Use Cases** (depends on Entities + Gemini adapter).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from vlsi_verif.schemas.ingestion import PageElement, TOCEntry, WaveformCaption

logger = logging.getLogger(__name__)

# Minimum dimensions (in PDF points) for a waveform diagram
_MIN_WAVEFORM_WIDTH = 150
_MIN_WAVEFORM_HEIGHT = 60


# ---------------------------------------------------------------------------
# Image Filtering
# ---------------------------------------------------------------------------

def filter_waveform_images(
    image_elements: list[PageElement],
) -> list[PageElement]:
    """Filter image elements to keep only likely timing waveforms.

    Heuristics:
        - Width > 150pt and Height > 60pt (exclude small logos/icons)
        - Not in header/footer region (top 50pt or bottom 50pt)
        - Aspect ratio > 1.5 (waveforms are typically wide and short)
    """
    waveforms: list[PageElement] = []

    for img in image_elements:
        x0, y0, x1, y1 = img.bbox
        width = x1 - x0
        height = y1 - y0

        # Size filter
        if width < _MIN_WAVEFORM_WIDTH or height < _MIN_WAVEFORM_HEIGHT:
            continue

        # Skip header/footer (typical page height ~842pt for A4)
        if y0 < 50 or y0 > 780:
            continue

        # Aspect ratio filter (waveforms are wide)
        if height > 0 and width / height < 1.2:
            continue

        waveforms.append(img)

    skipped = len(image_elements) - len(waveforms)
    logger.info(
        "Filtered waveforms: %d kept, %d skipped (logos/icons/small)",
        len(waveforms), skipped,
    )
    return waveforms


# ---------------------------------------------------------------------------
# Vision-to-Text Conversion
# ---------------------------------------------------------------------------

def describe_waveform(
    pdf_path: str | Path,
    image_element: PageElement,
    section_title: str = "",
    protocol: str = "",
) -> WaveformCaption | None:
    """Use Gemini Vision to translate a waveform diagram into text.

    Extracts the image from the PDF page, sends it to Gemini with a
    domain-specific prompt, and returns a structured WaveformCaption.

    Falls back gracefully if Gemini is not available.
    """
    try:
        from vlsi_verif.config import get_settings
        settings = get_settings()
        if not settings.gemini_api_key:
            logger.debug("No Gemini API key — skipping vision extraction")
            return None
    except Exception:
        return None

    # Extract image bytes from PDF
    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        page = doc[image_element.page]

        # Render the bounding box region as an image
        clip = fitz.Rect(*image_element.bbox)
        mat = fitz.Matrix(2.0, 2.0)  # 2x zoom for quality
        pix = page.get_pixmap(matrix=mat, clip=clip)
        image_bytes = pix.tobytes("png")
        doc.close()

    except Exception as e:
        logger.warning("Failed to extract image from page %d: %s", image_element.page, e)
        return None

    # Call Gemini Vision
    try:
        from google import genai
        from google.genai import types

        settings = get_settings()
        client = genai.Client(api_key=settings.gemini_api_key)

        prompt = (
            f"This is a timing waveform diagram from a {protocol or 'hardware'} "
            f"protocol specification"
            f"{f', Section: {section_title}' if section_title else ''}.\n\n"
            "Translate the timing logic of this waveform into a precise textual "
            "description. Include:\n"
            "1. Which signals are shown and their timing relationships\n"
            "2. Handshake sequences (which signal asserts first, which responds)\n"
            "3. Clock cycle requirements (how many cycles between events)\n"
            "4. Any conditions or rules the waveform demonstrates\n\n"
            "Be precise about signal names and timing. Use the exact signal names "
            "visible in the diagram."
        )

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                prompt,
            ],
        )

        description = response.text.strip()

        # Extract signal names mentioned
        import re
        signal_names = re.findall(
            r"\b[A-Z][A-Z0-9_]{2,}\b",
            description,
        )
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique_signals: list[str] = []
        for s in signal_names:
            if s not in seen:
                seen.add(s)
                unique_signals.append(s)

        return WaveformCaption(
            image_page=image_element.page,
            section=section_title,
            description_text=description,
            signals_mentioned=unique_signals[:20],  # Cap at 20
        )

    except Exception as e:
        logger.warning("Gemini Vision failed for page %d: %s", image_element.page, e)
        return None


def process_all_waveforms(
    pdf_path: str | Path,
    waveform_elements: list[PageElement],
    toc: list[TOCEntry] | None = None,
    protocol: str = "",
) -> list[WaveformCaption]:
    """Process all waveform images through Gemini Vision.

    Args:
        pdf_path:          Path to the source PDF.
        waveform_elements: Filtered waveform images from Step 1.
        toc:               Table of Contents for section mapping.
        protocol:          Protocol identifier.

    Returns:
        List of WaveformCaption results (only successful ones).
    """
    if not waveform_elements:
        return []

    captions: list[WaveformCaption] = []

    for img in waveform_elements:
        # Find section title for this image
        section_title = ""
        if toc:
            for entry in reversed(toc):
                if entry.page_number - 1 <= img.page:
                    section_title = entry.title
                    break

        caption = describe_waveform(pdf_path, img, section_title, protocol)
        if caption:
            captions.append(caption)

    logger.info("Processed %d/%d waveforms via Vision", len(captions), len(waveform_elements))
    return captions

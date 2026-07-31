"""Node 3A — Spec Analyzer (Full Path).

Performs full ingestion of the protocol spec PDF:
    1. Extracts text + tables from PDF via PyMuPDF (fitz)
    2. Uses Gemini to extract structured signal definitions and rules
    3. Falls back to regex-based extraction if no Gemini API key

Output: BaselineSpec with signal_definitions and protocol_rules.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from .base import BaseAgent

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# PDF text extraction via PyMuPDF
# ---------------------------------------------------------------------------

def extract_pdf_text(pdf_path: str | Path) -> str:
    """Extract all text from a PDF using PyMuPDF."""
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(pdf_path))
        pages: list[str] = []
        for page in doc:
            pages.append(page.get_text())
        doc.close()
        return "\n\n".join(pages)
    except ImportError:
        logger.warning("PyMuPDF not available, trying pypdf fallback")
        return _extract_pdf_pypdf(pdf_path)
    except Exception as e:
        logger.error("Failed to extract PDF text: %s", e)
        return ""


def _extract_pdf_pypdf(pdf_path: str | Path) -> str:
    """Fallback PDF extraction using pypdf."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as e:
        logger.error("pypdf extraction failed: %s", e)
        return ""


# ---------------------------------------------------------------------------
# Regex-based signal extraction (no LLM needed)
# ---------------------------------------------------------------------------

# Common AXI4 signal table patterns
_SIGNAL_TABLE_RE = re.compile(
    r"(?P<name>[A-Z][A-Z0-9_]*(?:VALID|READY|ADDR|DATA|RESP|LEN|SIZE|BURST|ID|LAST|STRB|LOCK|CACHE|PROT|QOS|REGION))"
    r"\s+(?:(?P<dir>Input|Output|Master|Slave)\s+)?"
    r"(?:(?P<width>\d+)\s*(?:bits?|bit)?)?"
    r"(?:\s+(?P<desc>[^\n]+))?",
    re.IGNORECASE,
)

_RULE_RE = re.compile(
    r"(?:(?:must|shall|should|required)\b[^.]*\.)",
    re.IGNORECASE,
)


def extract_signals_regex(text: str) -> list[dict[str, str]]:
    """Extract signal definitions from spec text using regex."""
    signals: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in _SIGNAL_TABLE_RE.finditer(text):
        name = m.group("name").upper()
        if name in seen:
            continue
        seen.add(name)
        signals.append({
            "name": name,
            "direction": (m.group("dir") or "").lower(),
            "width": m.group("width") or "",
            "description": (m.group("desc") or "").strip(),
        })
    return signals


def extract_rules_regex(text: str) -> list[str]:
    """Extract protocol rules (must/shall/should statements) from spec text."""
    rules: list[str] = []
    seen: set[str] = set()
    for m in _RULE_RE.finditer(text):
        rule = m.group(0).strip()
        # Deduplicate by first 50 chars
        key = rule[:50].lower()
        if key not in seen and len(rule) > 20:
            seen.add(key)
            rules.append(rule)
    return rules[:100]  # Cap at 100 rules


# ---------------------------------------------------------------------------
# Gemini-powered extraction
# ---------------------------------------------------------------------------

def extract_with_gemini(text: str, protocol: str) -> tuple[list[dict], list[str]]:
    """Use Gemini to extract structured signals and rules from spec text.

    Returns (signal_definitions, protocol_rules).
    Falls back to regex on failure.
    """
    try:
        from vlsi_verif.agents.base import gemini_direct
        client, model_name = gemini_direct()
    except Exception:
        return extract_signals_regex(text), extract_rules_regex(text)

    # Truncate text to avoid token limits (use first ~30K chars)
    truncated = text[:30000]

    prompt = f"""You are a hardware protocol specification analyst. Extract structured data from this {protocol} specification text.

Return a JSON object with exactly two keys:
1. "signal_definitions": array of objects with keys "name", "direction" (input/output), "width" (string), "description"
2. "protocol_rules": array of strings — each string is a protocol rule (must/shall/should statements)

Extract all signal definitions from tables and all protocol rules. Be thorough.

Specification text:
{truncated}

Return ONLY valid JSON, no markdown or explanations.
"""

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        result_text = response.text.strip()

        # Clean markdown fences
        if result_text.startswith("```json"):
            result_text = result_text[7:].strip()
        if result_text.startswith("```"):
            result_text = result_text[3:].strip()
        if result_text.endswith("```"):
            result_text = result_text[:-3].strip()

        data = json.loads(result_text)
        signals = data.get("signal_definitions", [])
        rules = data.get("protocol_rules", [])
        return signals, rules
    except Exception as e:
        logger.warning("Gemini extraction failed, using regex: %s", e)
        return extract_signals_regex(text), extract_rules_regex(text)


class SpecAnalyzerFull(BaseAgent):
    """Full spec ingest: PDF → signal definitions + protocol rules → baseline."""

    name = "spec_analyzer_full"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Parse entire protocol spec PDF and create a new baseline."""
        spec_path = state.get("spec_path", "")
        protocol = state.get("protocol_target", "")

        if not spec_path or not Path(spec_path).exists():
            logger.info("No spec PDF available — using empty baseline for %s", protocol)
            return {
                "baseline_spec": {
                    "protocol": protocol,
                    "version": "",
                    "signal_definitions": [],
                    "protocol_rules": [],
                },
                "merged_rules": {
                    "signal_definitions": [],
                    "protocol_rules": [],
                },
            }

        # Extract text from PDF
        logger.info("Extracting text from spec PDF: %s", spec_path)
        text = extract_pdf_text(spec_path)

        if not text:
            logger.warning("Empty text extracted from PDF")
            return {
                "baseline_spec": {
                    "protocol": protocol,
                    "version": "",
                    "signal_definitions": [],
                    "protocol_rules": [],
                },
                "merged_rules": {
                    "signal_definitions": [],
                    "protocol_rules": [],
                },
            }

        # Extract signals and rules
        from vlsi_verif.config import get_settings
        settings = get_settings()

        if settings.gemini_api_key:
            signals, rules = extract_with_gemini(text, protocol)
        else:
            signals = extract_signals_regex(text)
            rules = extract_rules_regex(text)

        logger.info(
            "Extracted %d signal definitions and %d protocol rules from %s",
            len(signals), len(rules), spec_path,
        )

        baseline = {
            "protocol": protocol,
            "version": "",
            "signal_definitions": signals,
            "protocol_rules": rules,
        }

        return {
            "baseline_spec": baseline,
            "merged_rules": {
                "signal_definitions": signals,
                "protocol_rules": rules,
            },
        }

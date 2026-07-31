"""Node 3B — Spec Analyzer (Delta Path).

Activated when a baseline already exists for the target protocol.
Extracts only the changed/added parts of the new spec.

Merge rule (strict precedence):
    **Delta Spec ALWAYS overrides Baseline Spec on conflict.**
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .base import BaseAgent
from .spec_analyzer_full import extract_pdf_text, extract_signals_regex, extract_rules_regex

logger = logging.getLogger(__name__)


def merge_specs(
    baseline_signals: list[dict],
    baseline_rules: list[str],
    delta_signals: list[dict],
    delta_rules: list[str],
) -> tuple[list[dict], list[str]]:
    """Merge baseline and delta spec data.

    Strict precedence: Delta ALWAYS overrides Baseline on conflict.
    Signals are matched by name; rules are deduplicated by prefix.
    """
    # Merge signals: delta wins on name conflict
    merged_sig_map: dict[str, dict] = {}
    for sig in baseline_signals:
        merged_sig_map[sig.get("name", "").upper()] = sig
    for sig in delta_signals:
        merged_sig_map[sig.get("name", "").upper()] = sig  # Override

    # Merge rules: delta rules added, dedup by first 50 chars
    seen_prefixes: set[str] = set()
    merged_rules: list[str] = []

    # Delta rules first (they take precedence)
    for rule in delta_rules:
        prefix = rule[:50].lower()
        if prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            merged_rules.append(rule)

    # Then baseline rules (only if not overridden)
    for rule in baseline_rules:
        prefix = rule[:50].lower()
        if prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            merged_rules.append(rule)

    return list(merged_sig_map.values()), merged_rules


class SpecAnalyzerDelta(BaseAgent):
    """Delta spec extraction + merge with existing baseline."""

    name = "spec_analyzer_delta"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Extract delta changes and merge over existing baseline."""
        spec_path = state.get("spec_path", "")
        protocol = state.get("protocol_target", "")
        baseline = state.get("baseline_spec") or {}

        baseline_signals = baseline.get("signal_definitions", [])
        baseline_rules = baseline.get("protocol_rules", [])

        if not spec_path or not Path(spec_path).exists():
            logger.info("No delta spec PDF — returning baseline as-is")
            return {
                "delta_spec": {
                    "base_protocol": protocol,
                    "base_version": baseline.get("version", ""),
                    "modifications": [],
                    "overrides": [],
                },
                "merged_rules": {
                    "signal_definitions": baseline_signals,
                    "protocol_rules": baseline_rules,
                },
            }

        # Extract delta from new spec PDF
        text = extract_pdf_text(spec_path)
        delta_signals = extract_signals_regex(text) if text else []
        delta_rules = extract_rules_regex(text) if text else []

        # Merge with strict precedence
        merged_sigs, merged_rules = merge_specs(
            baseline_signals, baseline_rules,
            delta_signals, delta_rules,
        )

        return {
            "delta_spec": {
                "base_protocol": protocol,
                "base_version": baseline.get("version", ""),
                "modifications": delta_signals,
                "overrides": delta_rules,
            },
            "merged_rules": {
                "signal_definitions": merged_sigs,
                "protocol_rules": merged_rules,
            },
        }

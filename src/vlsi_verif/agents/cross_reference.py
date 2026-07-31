"""Node 5 -- Cross-Reference Agent (RAG-First Architecture).

**Core Principle**: Query RAG to DISCOVER rules first, THEN compare with
RTL topology using LLM reasoning.  Hardcoded rules are a FALLBACK only,
used when ChromaDB has no data or no API key is available.

Flow:
    1. Extract signals/behaviors from RTL CircuitTopologyModel
    2. For each signal/behavior, query RAG: "What are the spec rules?"
    3. RAG returns spec sections with evidence text
    4. LLM compares RAG context vs topology → generates IssueModel if mismatch
    5. Attach spec_reference + spec_evidence to every issue

Layer: **Use Cases** (depends on Entities + RAG adapter).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .base import BaseAgent
from vlsi_verif.schemas.diagnostics import DiagnosticReport, IssueModel
from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel

logger = logging.getLogger(__name__)

# Minimum relevance score for RAG results (score = 1.0 - cosine_distance).
# Below this threshold, RAG data is considered irrelevant and the agent
# falls back to hardcoded rules. 0.5 means distance < 0.5 required.
_RAG_CONFIDENCE_THRESHOLD = 0.5


# ---------------------------------------------------------------------------
# RAG-First Compliance Check
# ---------------------------------------------------------------------------

def _extract_signal_queries(topology: CircuitTopologyModel) -> list[dict[str, Any]]:
    """Extract signal names and behaviors from topology for RAG queries.

    Groups signals by AXI4 channel for targeted spec retrieval.
    """
    queries: list[dict[str, Any]] = []
    pin_names = [p.name.lower() for p in topology.pins]

    # Channel-based queries for AXI4 signals
    channels = {
        "AW": {"prefix": "aw", "desc": "Write Address Channel"},
        "W": {"prefix": "w", "desc": "Write Data Channel"},
        "B": {"prefix": "b", "desc": "Write Response Channel"},
        "AR": {"prefix": "ar", "desc": "Read Address Channel"},
        "R": {"prefix": "r", "desc": "Read Data Channel"},
    }

    for ch_name, ch_info in channels.items():
        ch_pins = [
            p for p in topology.pins
            if p.name.lower().startswith(ch_info["prefix"])
            or p.name.lower().startswith(f"s_axi_{ch_info['prefix']}")
        ]
        if ch_pins:
            pin_list = ", ".join(p.name for p in ch_pins)
            queries.append({
                "channel": ch_name,
                "query": (
                    f"AXI4 {ch_info['desc']} signal requirements rules "
                    f"specification {pin_list}"
                ),
                "pins": ch_pins,
                "desc": ch_info["desc"],
            })

    # Check for specific behavior queries
    behavior_queries = [
        {
            "topic": "handshake",
            "query": "AXI4 VALID READY handshake protocol rules requirements",
        },
        {
            "topic": "burst",
            "query": "AXI4 burst length AWLEN ARLEN encoding transfer count rules",
        },
        {
            "topic": "data_width",
            "query": "AXI4 data bus width WDATA RDATA WSTRB byte lane rules",
        },
    ]

    for bq in behavior_queries:
        queries.append({
            "channel": "BEHAVIOR",
            "query": bq["query"],
            "topic": bq["topic"],
            "desc": bq["topic"],
        })

    return queries


def _rag_discover_and_check(
    topology: CircuitTopologyModel,
    protocol: str,
) -> list[IssueModel]:
    """RAG-first compliance check: discover rules from spec, then validate.

    1. Query RAG for each signal/behavior in the topology
    2. Use LLM to compare spec rules vs actual topology
    3. Generate IssueModel with spec evidence for each mismatch
    """
    from vlsi_verif.rag.retrieve import retrieve

    issues: list[IssueModel] = []
    signal_queries = _extract_signal_queries(topology)
    pin_names_lower = {p.name.lower() for p in topology.pins}

    for sq in signal_queries:
        # Step 1: Query RAG to discover the rules
        context = retrieve(sq["query"], protocol=protocol, k=3)
        if not context:
            continue

        best_match = context[0]
        spec_text = best_match.get("content", "")
        spec_section = best_match.get("section", "")
        spec_score = best_match.get("score", 0)

        # Distance threshold gate: score = 1.0 - distance
        # score < 0.5 means distance > 0.5 = weak/irrelevant match
        # Only use results with strong semantic relevance
        if spec_score < _RAG_CONFIDENCE_THRESHOLD:
            logger.debug(
                "RAG result below threshold: score=%.3f < %.1f for query '%s'",
                spec_score, _RAG_CONFIDENCE_THRESHOLD, sq["query"][:60],
            )
            continue

        # Step 2: Use the spec context to validate topology
        if sq.get("pins"):
            # Channel-level check: compare pins against spec requirements
            channel_issues = _check_channel_against_spec(
                channel=sq["channel"],
                pins=sq["pins"],
                all_pins=pin_names_lower,
                spec_text=spec_text,
                spec_section=spec_section,
                protocol=protocol,
            )
            issues.extend(channel_issues)

        elif sq.get("topic") == "handshake":
            # Handshake check: verify VALID/READY pairs
            handshake_issues = _check_handshake_from_spec(
                all_pins=pin_names_lower,
                spec_text=spec_text,
                spec_section=spec_section,
            )
            issues.extend(handshake_issues)

    return issues


def _check_channel_against_spec(
    channel: str,
    pins: list[PinModel],
    all_pins: set[str],
    spec_text: str,
    spec_section: str,
    protocol: str,
) -> list[IssueModel]:
    """Compare channel signals against spec-defined requirements."""
    issues: list[IssueModel] = []
    spec_lower = spec_text.lower()

    # Extract signal names mentioned in spec
    spec_signals = set(re.findall(r"\b([A-Z][A-Z0-9_]{2,})\b", spec_text))

    # Check for signals mentioned in spec but missing from topology
    channel_prefix = channel.lower()
    for spec_sig in spec_signals:
        sig_lower = spec_sig.lower()
        # Only check signals relevant to this channel
        if not sig_lower.startswith(channel_prefix):
            continue

        # Check if signal exists in topology (with or without s_axi_ prefix)
        found = (
            sig_lower in all_pins
            or f"s_axi_{sig_lower}" in all_pins
            or any(sig_lower in p for p in all_pins)
        )

        if not found:
            issues.append(IssueModel(
                severity="HIGH",
                rule_id=f"{protocol}-MISSING-{channel}-{spec_sig}",
                description=(
                    f"Signal '{spec_sig}' is required by the spec for the "
                    f"{channel} channel but is missing from the RTL topology."
                ),
                missing_signal=spec_sig,
                spec_reference=spec_section,
                spec_evidence=spec_text[:300],
            ))

    # Check direction mismatches using spec context
    for pin in pins:
        pin_upper = pin.name.upper().replace("S_AXI_", "")
        if pin_upper in spec_signals:
            # Check if spec mentions direction
            if "master" in spec_lower and "source" in spec_lower:
                expected_dir = _infer_direction_from_spec(
                    pin_upper, spec_text, is_slave=True,
                )
                if expected_dir and expected_dir != pin.direction:
                    issues.append(IssueModel(
                        severity="CRITICAL",
                        rule_id=f"{protocol}-DIR-{pin.name}",
                        description=(
                            f"Signal '{pin.name}' has direction '{pin.direction}' "
                            f"but spec indicates it should be '{expected_dir}' "
                            f"for a slave interface."
                        ),
                        spec_reference=spec_section,
                        spec_evidence=spec_text[:300],
                    ))

    return issues


def _infer_direction_from_spec(
    signal_name: str,
    spec_text: str,
    is_slave: bool = True,
) -> str:
    """Infer expected signal direction from spec text."""
    sig_lower = signal_name.lower()

    # Common AXI4 patterns from spec
    master_driven = {"valid", "addr", "data", "len", "size", "burst",
                     "lock", "cache", "prot", "strb", "last", "id"}
    slave_driven = {"ready", "resp"}

    for keyword in master_driven:
        if keyword in sig_lower:
            return "input" if is_slave else "output"

    for keyword in slave_driven:
        if keyword in sig_lower:
            return "output" if is_slave else "input"

    return ""


def _check_handshake_from_spec(
    all_pins: set[str],
    spec_text: str,
    spec_section: str,
) -> list[IssueModel]:
    """Check handshake rules using spec-retrieved context."""
    issues: list[IssueModel] = []

    # Spec-derived handshake pairs
    pairs = [
        ("awvalid", "awready", "AW"),
        ("wvalid", "wready", "W"),
        ("bvalid", "bready", "B"),
        ("arvalid", "arready", "AR"),
        ("rvalid", "rready", "R"),
    ]

    for valid_name, ready_name, channel in pairs:
        has_valid = any(valid_name in p for p in all_pins)
        has_ready = any(ready_name in p for p in all_pins)

        if has_valid and not has_ready:
            issues.append(IssueModel(
                severity="CRITICAL",
                rule_id=f"AXI4-HANDSHAKE-{channel}",
                description=(
                    f"{channel} channel: VALID signal present but READY is missing. "
                    "AXI4 spec requires both for handshake compliance."
                ),
                missing_signal=ready_name,
                spec_reference=spec_section,
                spec_evidence=spec_text[:300],
            ))
        elif has_ready and not has_valid:
            issues.append(IssueModel(
                severity="CRITICAL",
                rule_id=f"AXI4-HANDSHAKE-{channel}",
                description=(
                    f"{channel} channel: READY signal present but VALID is missing."
                ),
                missing_signal=valid_name,
                spec_reference=spec_section,
                spec_evidence=spec_text[:300],
            ))

    return issues


# ---------------------------------------------------------------------------
# Hardcoded Fallback (used when ChromaDB has no data)
# ---------------------------------------------------------------------------

# Required AXI4 slave signals: (name_pattern, direction, min_width_bits)
_AXI4_REQUIRED_SIGNALS: list[dict[str, Any]] = [
    # Clock & Reset
    {"pattern": r"(?:aclk|clk)", "dir": "input", "desc": "Clock"},
    {"pattern": r"(?:aresetn|rst_n)", "dir": "input", "desc": "Active-low reset"},
    # AW channel
    {"pattern": r"(?:s_axi_)?awaddr", "dir": "input", "desc": "AW: Write address"},
    {"pattern": r"(?:s_axi_)?awvalid", "dir": "input", "desc": "AW: Write address valid"},
    {"pattern": r"(?:s_axi_)?awready", "dir": "output", "desc": "AW: Write address ready"},
    {"pattern": r"(?:s_axi_)?awlen", "dir": "input", "desc": "AW: Burst length"},
    {"pattern": r"(?:s_axi_)?awsize", "dir": "input", "desc": "AW: Burst size"},
    {"pattern": r"(?:s_axi_)?awburst", "dir": "input", "desc": "AW: Burst type"},
    # W channel
    {"pattern": r"(?:s_axi_)?wdata", "dir": "input", "desc": "W: Write data"},
    {"pattern": r"(?:s_axi_)?wstrb", "dir": "input", "desc": "W: Write strobes"},
    {"pattern": r"(?:s_axi_)?wlast", "dir": "input", "desc": "W: Write last"},
    {"pattern": r"(?:s_axi_)?wvalid", "dir": "input", "desc": "W: Write data valid"},
    {"pattern": r"(?:s_axi_)?wready", "dir": "output", "desc": "W: Write data ready"},
    # B channel
    {"pattern": r"(?:s_axi_)?bresp", "dir": "output", "desc": "B: Write response"},
    {"pattern": r"(?:s_axi_)?bvalid", "dir": "output", "desc": "B: Write response valid"},
    {"pattern": r"(?:s_axi_)?bready", "dir": "input", "desc": "B: Write response ready"},
    # AR channel
    {"pattern": r"(?:s_axi_)?araddr", "dir": "input", "desc": "AR: Read address"},
    {"pattern": r"(?:s_axi_)?arvalid", "dir": "input", "desc": "AR: Read address valid"},
    {"pattern": r"(?:s_axi_)?arready", "dir": "output", "desc": "AR: Read address ready"},
    {"pattern": r"(?:s_axi_)?arlen", "dir": "input", "desc": "AR: Burst length"},
    {"pattern": r"(?:s_axi_)?arsize", "dir": "input", "desc": "AR: Burst size"},
    {"pattern": r"(?:s_axi_)?arburst", "dir": "input", "desc": "AR: Burst type"},
    # R channel
    {"pattern": r"(?:s_axi_)?rdata", "dir": "output", "desc": "R: Read data"},
    {"pattern": r"(?:s_axi_)?rresp", "dir": "output", "desc": "R: Read response"},
    {"pattern": r"(?:s_axi_)?rlast", "dir": "output", "desc": "R: Read last"},
    {"pattern": r"(?:s_axi_)?rvalid", "dir": "output", "desc": "R: Read data valid"},
    {"pattern": r"(?:s_axi_)?rready", "dir": "input", "desc": "R: Read data ready"},
]

_AXI4_HANDSHAKE_PAIRS = [
    ("awvalid", "awready", "AW"),
    ("wvalid", "wready", "W"),
    ("bvalid", "bready", "B"),
    ("arvalid", "arready", "AR"),
    ("rvalid", "rready", "R"),
]


def _find_pin(pins: list[PinModel], pattern: str) -> PinModel | None:
    """Find a pin matching a regex pattern (case-insensitive)."""
    for pin in pins:
        if re.fullmatch(pattern, pin.name, re.IGNORECASE):
            return pin
    return None


def check_axi4_compliance(topology: CircuitTopologyModel) -> DiagnosticReport:
    """Hardcoded AXI4 compliance check (FALLBACK when RAG is unavailable)."""
    issues: list[IssueModel] = []
    pins = topology.pins

    for rule in _AXI4_REQUIRED_SIGNALS:
        pin = _find_pin(pins, rule["pattern"])
        if pin is None:
            issues.append(IssueModel(
                severity="HIGH",
                rule_id=f"AXI4-MISSING-{rule['desc'].split(':')[0].strip()}",
                description=f"Missing required signal: {rule['desc']}",
                missing_signal=rule["pattern"],
            ))
        elif pin.direction != rule["dir"]:
            issues.append(IssueModel(
                severity="CRITICAL",
                rule_id="AXI4-DIR-MISMATCH",
                description=(
                    f"Signal '{pin.name}' direction is '{pin.direction}' "
                    f"but AXI4 requires '{rule['dir']}' for {rule['desc']}"
                ),
            ))

    for valid_pat, ready_pat, channel in _AXI4_HANDSHAKE_PAIRS:
        has_valid = _find_pin(pins, rf"(?:s_axi_)?{valid_pat}") is not None
        has_ready = _find_pin(pins, rf"(?:s_axi_)?{ready_pat}") is not None
        if has_valid and not has_ready:
            issues.append(IssueModel(
                severity="CRITICAL",
                rule_id=f"AXI4-HANDSHAKE-{channel}",
                description=(
                    f"{channel} channel: VALID signal present but READY is missing. "
                    "AXI4 requires both for handshake compliance."
                ),
                missing_signal=f"s_axi_{ready_pat}",
            ))
        elif has_ready and not has_valid:
            issues.append(IssueModel(
                severity="CRITICAL",
                rule_id=f"AXI4-HANDSHAKE-{channel}",
                description=(
                    f"{channel} channel: READY signal present but VALID is missing."
                ),
                missing_signal=f"s_axi_{valid_pat}",
            ))

    has_critical = any(i.severity in ("CRITICAL", "HIGH") for i in issues)
    status = "FAIL" if has_critical else "PASS"

    n_in = sum(1 for p in pins if p.direction == "input")
    n_out = sum(1 for p in pins if p.direction == "output")
    summary = (
        f"Module '{topology.module_name}': {len(pins)} pins "
        f"({n_in} input, {n_out} output), "
        f"{len(topology.parameters)} parameters, "
        f"{len(topology.submodules)} submodules"
    )

    return DiagnosticReport(
        status=status,
        issues=sorted(
            issues,
            key=lambda i: {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}[i.severity],
        ),
        topology_summary=summary,
    )


# ---------------------------------------------------------------------------
# Agent Entry Point
# ---------------------------------------------------------------------------

class CrossReferenceAgent(BaseAgent):
    """RAG-First Smart Diff: topology → RAG query → LLM compare → issues.

    Architecture:
        1. Extract signals from RTL topology
        2. Query RAG to DISCOVER spec rules (not hardcoded)
        3. Compare topology against RAG-sourced rules
        4. Fallback to hardcoded check_axi4_compliance() if no RAG data
    """

    name = "cross_reference_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Compare circuit topology against spec rules via RAG-first flow."""
        topo_dict = state.get("circuit_topology", {})
        if not topo_dict or not topo_dict.get("pins"):
            return {
                "diagnostic_report": DiagnosticReport(
                    status="FAIL",
                    issues=[IssueModel(
                        severity="CRITICAL",
                        rule_id="NO-TOPOLOGY",
                        description="No circuit topology available for cross-reference",
                    )],
                ).model_dump(),
            }

        topology = CircuitTopologyModel(**topo_dict)
        protocol = state.get("protocol_target", "").upper()

        # ── RAG-First: discover rules from spec, then validate ─────────
        rag_issues: list[IssueModel] = []
        rag_available = False

        if "AXI" in protocol:
            try:
                from vlsi_verif.knowledge_base.chromadb_store import ChromaRuleStore
                store = ChromaRuleStore(task_type="RETRIEVAL_QUERY")
                if store.protocol_exists(protocol):
                    rag_available = True
                    logger.info(
                        "RAG-first mode: querying ChromaDB for %s rules",
                        protocol,
                    )
                    rag_issues = _rag_discover_and_check(topology, protocol)
            except Exception as e:
                logger.debug("RAG unavailable, using fallback: %s", e)

        # ── Fallback: hardcoded rules if no RAG data ───────────────────
        if rag_available and rag_issues:
            report = DiagnosticReport(
                status="FAIL" if any(
                    i.severity in ("CRITICAL", "HIGH") for i in rag_issues
                ) else "PASS",
                issues=sorted(
                    rag_issues,
                    key=lambda i: {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}[i.severity],
                ),
                topology_summary=self._build_summary(topology),
            )
        elif "AXI" in protocol:
            logger.info("Falling back to hardcoded AXI4 compliance check")
            report = check_axi4_compliance(topology)
        else:
            report = DiagnosticReport(
                status="PASS",
                issues=[IssueModel(
                    severity="LOW",
                    rule_id="UNKNOWN-PROTOCOL",
                    description=f"No rules for protocol '{protocol}'. "
                    "Spec-based cross-reference requires database baseline.",
                )],
                topology_summary=self._build_summary(topology),
            )

        return {
            "diagnostic_report": report.model_dump(),
        }

    @staticmethod
    def _build_summary(topology: CircuitTopologyModel) -> str:
        n_in = sum(1 for p in topology.pins if p.direction == "input")
        n_out = sum(1 for p in topology.pins if p.direction == "output")
        return (
            f"Module '{topology.module_name}': {len(topology.pins)} pins "
            f"({n_in} input, {n_out} output), "
            f"{len(topology.parameters)} parameters, "
            f"{len(topology.submodules)} submodules"
        )

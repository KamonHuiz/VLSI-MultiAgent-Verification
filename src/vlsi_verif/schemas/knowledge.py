"""Knowledge base data contracts.

Used by the Spec Analyzers (Nodes 3A/3B), the Knowledge Commit (Node 13),
and the Quality Gate (Node 12) to manage protocol baselines, delta specs,
and golden testcases stored in PostgreSQL + ChromaDB.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class BaselineSpec(BaseModel):
    """A committed protocol baseline in the Knowledge Base.

    Created by Spec Analyzer - Full (Node 3A) when a protocol is first ingested.
    Stored in PostgreSQL (structured tables) + ChromaDB (vectorised rules).
    """

    protocol: str = Field(description="Protocol identifier, e.g. 'AXI4'")
    version: str = Field(description="Spec version, e.g. 'IHI0022C'")
    signal_definitions: list[dict] = Field(
        default_factory=list,
        description="Structured signal tables extracted from the spec PDF",
    )
    protocol_rules: list[str] = Field(
        default_factory=list,
        description="Section-aware protocol rules (text chunks for ChromaDB)",
    )
    created_at: str = Field(
        default="",
        description="ISO-8601 timestamp of baseline creation",
    )


class DeltaSpec(BaseModel):
    """Modifications layered on top of an existing baseline.

    Created by Spec Analyzer - Delta (Node 3B).  When merged, the strict
    precedence rule applies: **Delta ALWAYS overrides Baseline on conflict**.
    """

    base_protocol: str = Field(
        description="The baseline protocol this delta extends, e.g. 'AXI4'"
    )
    base_version: str = Field(
        description="The baseline version being extended, e.g. 'IHI0022C'"
    )
    modifications: list[dict] = Field(
        default_factory=list,
        description="Changed or added spec items (signals, rules, etc.)",
    )
    overrides: list[str] = Field(
        default_factory=list,
        description="Rules that OVERRIDE baseline — Delta always wins on conflict",
    )


class GoldenTestcase(BaseModel):
    """A verified, high-quality testcase promoted through the Quality Gate.

    Criteria for golden label: 100% pass rate AND proves detection of a real
    hardware bug.  Stored as ``[RTL Topology Vector + Golden Testcase]`` in
    ChromaDB for few-shot learning on future projects.
    """

    test_name: str = Field(description="Unique golden testcase identifier")
    topology_vector: list[float] = Field(
        default_factory=list,
        description="Embedding vector of the CircuitTopologyModel for similarity search",
    )
    cocotb_code: str = Field(
        default="",
        description="The golden cocotb test code that passed quality gate",
    )
    dut_name: str = Field(default="", description="Design-under-test name")
    protocol: str = Field(default="", description="Target protocol")
    pass_rate: float = Field(
        default=1.0,
        description="Must be 1.0 (100%%) for golden label",
    )
    detects_hw_bug: bool = Field(
        default=True,
        description="Must be True for golden label — proves HW bug detection",
    )

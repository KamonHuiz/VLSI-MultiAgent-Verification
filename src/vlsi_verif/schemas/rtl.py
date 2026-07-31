"""RTL topology data contracts.

Used by the RTL Comprehension Agent (Node 2) to represent the deterministic
output of ``pyverilog`` AST parsing.  Raw RTL code is NEVER passed to the LLM —
only these structured models are.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PinModel(BaseModel):
    """A single signal pin on a module interface."""

    name: str = Field(description="Signal pin name, e.g. AWVALID")
    direction: Literal["input", "output", "inout"] = Field(
        description="Direction of the pin"
    )
    width: str = Field(
        description="Bit width range, e.g. '31:0' for 32-bit or '1' for single-bit"
    )


class CircuitTopologyModel(BaseModel):
    """Deterministic representation of an RTL module interface.

    Built by ``pyverilog`` AST parsing — no LLM involved.  This is the primary
    data structure exchanged between the RTL Comprehension Agent and downstream
    agents (Cross-Reference, Planning, etc.).
    """

    module_name: str = Field(description="Top-level module name")
    pins: list[PinModel] = Field(description="All extracted interface pins")
    parameters: dict[str, str] = Field(
        default_factory=dict,
        description="Module parameters, e.g. {'ADDR_WIDTH': '32', 'DATA_WIDTH': '32'}",
    )
    submodules: list[str] = Field(
        default_factory=list,
        description="Names of instantiated submodules",
    )

"""LangGraph orchestration: NanoChip v1.2 pipeline state machine.

A 13-node state graph with 3 conditional branches:
    1. Full vs Delta spec path     (baseline exists in KB?)
    2. HITL approval gate          (engineer approves or rejects plan)
    3. Self-correction loop        (simulation fail → retry up to 3×)

Entry point: ``build_graph()`` → compiled graph for ``.invoke()`` / ``.stream()``.
"""

from .graph import build_graph
from .state import NanoChipState

__all__ = ["build_graph", "NanoChipState"]

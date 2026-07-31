"""Simulation sandbox for NanoChip v1.2.

Provides isolated execution of cocotb tests against RTL compiled with
Icarus Verilog (``iverilog`` + ``vvp``).  Also includes coverage parsing
utilities.

Modules:
    - sandbox    Node 10: compile RTL + run cocotb in isolated subprocess
    - coverage   Parse simulation outputs for coverage metrics
"""

from .sandbox import run_simulation
from .coverage import parse_simulation_output

__all__ = ["run_simulation", "parse_simulation_output"]

"""Execution & simulation data contracts.

Used by the Execution Agent (Node 9) to generate cocotb test code and by the
Sandbox Simulation (Node 10) / Evaluation Agent (Node 11) to capture results.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExecutableTestModel(BaseModel):
    """A generated cocotb test ready for simulation.

    Produced by the Execution Agent from the approved ``VerificationPlanModel``.
    Targets Icarus Verilog (``iverilog`` + ``vvp``) as the default simulator.
    """

    test_name: str = Field(description="Unique test identifier")
    target_simulator: str = Field(
        default="icarus",
        description="Target simulator: 'icarus' (iverilog) or 'questasim'",
    )
    python_code: str = Field(description="Executable cocotb Python testbench code")
    makefile_code: str = Field(
        description="Makefile for compiling RTL and running cocotb tests"
    )


class SimulationResult(BaseModel):
    """Outcome of a single simulation run in the sandbox.

    Captured by the Sandbox (Node 10) and evaluated by the Evaluation Agent
    (Node 11) to decide pass/fail/retry.
    """

    status: Literal["PASS", "FAIL", "ERROR"] = Field(
        description="Overall simulation outcome"
    )
    console_output: str = Field(
        default="",
        description="Full stdout + stderr from the simulation run",
    )
    error_type: str | None = Field(
        default=None,
        description=(
            "Error classification when status != PASS: "
            "'python_syntax' | 'cocotb_error' | 'rtl_compile' | 'runtime'"
        ),
    )
    retry_count: int = Field(
        default=0,
        description="How many self-correction retries have been attempted",
    )
    detects_hw_bug: bool = Field(
        default=False,
        description="Whether this test proves detection of a hardware bug",
    )
    test_count: int = Field(
        default=0,
        description="Total number of cocotb test functions executed",
    )
    pass_count: int = Field(
        default=0,
        description="Number of cocotb tests that passed",
    )
    fail_count: int = Field(
        default=0,
        description="Number of cocotb tests that failed",
    )
    duration_seconds: float = Field(
        default=0.0,
        description="Wall-clock simulation time in seconds",
    )
    correction_hint: str = Field(
        default="",
        description="Targeted fix suggestion for self-correction loop",
    )

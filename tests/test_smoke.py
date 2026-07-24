"""Smoke tests — package imports and core schemas behave. No network/LLM calls."""

from __future__ import annotations

from vlsi_verif import __version__
from vlsi_verif.config import get_settings
from vlsi_verif.schemas import Priority, Testcase, VerificationPlan


def test_version() -> None:
    assert isinstance(__version__, str) and __version__


def test_settings_load_with_defaults() -> None:
    settings = get_settings()
    assert settings.planner_model  # has a sensible default even without .env
    assert settings.specs_dir.name == "specs"


def test_verification_plan_roundtrips() -> None:
    plan = VerificationPlan(
        dut_name="johnson_counter",
        scope="Verify the 4-bit twisted-ring sequence and reset.",
        testcases=[
            Testcase(
                id="TC_JOHNSON_SEQ_01",
                title="Full period sequence",
                intent="Counter cycles through 2*WIDTH valid states.",
                priority=Priority.HIGH,
            )
        ],
    )
    dumped = plan.model_dump()
    assert dumped["dut_name"] == "johnson_counter"
    assert VerificationPlan(**dumped).testcases[0].priority is Priority.HIGH

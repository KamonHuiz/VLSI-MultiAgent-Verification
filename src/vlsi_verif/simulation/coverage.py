"""Simulation output parsing and coverage extraction.

Parses console output from cocotb + iverilog runs to extract pass/fail
status, error classification, and basic coverage metrics.
"""

from __future__ import annotations

import re
from typing import Any


def parse_simulation_output(
    console_output: str,
    exit_code: int = 0,
) -> dict[str, Any]:
    """Parse simulation console output into structured results.

    Args:
        console_output: Combined stdout + stderr from simulation.
        exit_code:      Process exit code (0 = success).

    Returns:
        Dict with keys: status, error_type, detects_hw_bug, test_count,
        pass_count, fail_count
    """
    output_lower = console_output.lower()

    # Count cocotb test results
    pass_count = len(re.findall(r"(?:test\s+\w+\s+)?passed", output_lower))
    fail_count = len(re.findall(r"(?:test\s+\w+\s+)?failed", output_lower))
    total_tests = pass_count + fail_count

    # Determine status
    if exit_code != 0:
        status = "FAIL"
    elif fail_count > 0:
        status = "FAIL"
    elif "error" in output_lower:
        status = "ERROR"
    else:
        status = "PASS"

    # Classify error type
    error_type = None
    if status != "PASS":
        if re.search(r"syntaxerror|indentationerror", output_lower):
            error_type = "python_syntax"
        elif re.search(r"cocotb|testfailure", output_lower):
            error_type = "cocotb_error"
        elif re.search(r"iverilog|vvp.*error|compilation", output_lower):
            error_type = "rtl_compile"
        else:
            error_type = "runtime"

    # Check for HW bug detection evidence
    detects_hw_bug = bool(re.search(
        r"assertion.*fail|mismatch|protocol.*violation|bug.*detect",
        output_lower,
    ))

    return {
        "status": status,
        "error_type": error_type,
        "detects_hw_bug": detects_hw_bug,
        "test_count": total_tests,
        "pass_count": pass_count,
        "fail_count": fail_count,
    }

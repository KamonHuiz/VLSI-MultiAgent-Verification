"""Node 11 — Evaluation Agent (Sprint 4: Enhanced Self-Correction Loop).

Parses simulation console output to classify errors and decide:
    - PASS → advance to Quality Gate
    - FAIL (retries < max, fixable error) → retry with correction hints
    - FAIL (rtl_compile) → skip retry (cannot fix RTL from test code)
    - FAIL (retries >= max) → give up, advance to Quality Gate

Generates targeted ``correction_hint`` for each error type so the
Execution Agent can build focused self-correction prompts.
"""

from __future__ import annotations

import re
from typing import Any

from .base import BaseAgent
from vlsi_verif.schemas.execution import SimulationResult


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------

def classify_error(console_output: str) -> str | None:
    """Classify the type of error from simulation console output.

    Returns:
        Error type string, or None if no error detected.

    Error types (priority order):
        - python_syntax: SyntaxError, IndentationError
        - interface_mismatch: AttributeError for missing DUT pins
        - cocotb_error: Cocotb API misuse, signal access errors
        - rtl_compile: iverilog compilation failure
        - runtime: Generic runtime exceptions
    """
    output_lower = console_output.lower()

    # Python syntax errors (highest priority — easiest to fix)
    if re.search(r"syntaxerror|indentationerror|tablerror", output_lower):
        return "python_syntax"

    # Interface mismatch: test tried to access a DUT pin that doesn't exist
    # This is NOT fixable by rewriting test code — the hardware pin is missing.
    if re.search(
        r"attributeerror.*has no attribute|attributeerror.*no member named|"
        r"attributeerror.*object has no attribute|no attribute.*dut",
        output_lower,
    ):
        # Extract the missing attribute name for reporting
        match = re.search(
            r"attributeerror.*no attribute ['\"]?(\w+)['\"]?",
            output_lower,
        )
        if match:
            missing_pin = match.group(1)
            # Verify it's a signal-like name (not a Python method)
            if not missing_pin.startswith("_") and missing_pin not in (
                "value", "start", "stop", "send", "log",
            ):
                return "interface_mismatch"

    # Cocotb-specific errors
    if re.search(
        r"cocotb\.result\.|testfailure|testsuccess.*false|cocotb error|"
        r"attributeerror.*dut|attributeerror.*signal",
        output_lower,
    ):
        return "cocotb_error"

    # RTL compilation errors (iverilog)
    if re.search(
        r"syntax error|error:.*\.sv|error:.*\.v|vvp: error|iverilog.*error",
        output_lower,
    ):
        return "rtl_compile"

    # General runtime errors
    if re.search(
        r"runtime.*error|assertion.*error|segfault|traceback|exception",
        output_lower,
    ):
        return "runtime"

    return None


# ---------------------------------------------------------------------------
# HW bug detection evidence
# ---------------------------------------------------------------------------

def check_hw_bug_detection(console_output: str) -> bool:
    """Check if the test output shows evidence of hardware bug detection.

    Looks for patterns indicating the test found a design issue:
    assertion failures, mismatch reports, protocol violations.
    """
    output_lower = console_output.lower()
    detection_patterns = [
        r"assertion.*fail",
        r"mismatch.*detect",
        r"protocol.*violation",
        r"bug.*detect",
        r"error.*inject.*caught",
        r"expected.*fail.*passed",
        r"coverage.*hole.*found",
        r"data mismatch",
    ]
    return any(re.search(p, output_lower) for p in detection_patterns)


# ---------------------------------------------------------------------------
# Correction hint generator
# ---------------------------------------------------------------------------

_CORRECTION_HINTS = {
    "python_syntax": (
        "PYTHON SYNTAX ERROR detected. The generated test code has a syntax "
        "issue. Fix indentation, brackets, quotes, or async/await keywords. "
        "Do NOT change test logic, just fix the syntax."
    ),
    "interface_mismatch": (
        "INTERFACE MISMATCH — ABORT. The test code references DUT pins that "
        "do NOT physically exist on the RTL design. This is a hardware "
        "topology issue, NOT a code bug. The verification plan contains "
        "test cases targeting signals absent from the DUT. Retry is USELESS "
        "— the test must be rewritten to only access existing pins."
    ),
    "cocotb_error": (
        "COCOTB ERROR detected. The test code has incorrect signal names or "
        "API usage. Check: (1) signal names match DUT ports exactly "
        "(case-sensitive), (2) use '.value' for signal access, (3) use "
        "cocotb.start_soon() not fork(), (4) @cocotb.test() decorator present."
    ),
    "rtl_compile": (
        "RTL COMPILATION ERROR. This cannot be fixed by modifying test code. "
        "The Verilog/SystemVerilog source has syntax errors or missing modules."
    ),
    "runtime": (
        "RUNTIME ERROR detected. The test logic caused an exception. Check: "
        "(1) handshake timeout loops have proper bounds, (2) assertion "
        "conditions match protocol spec, (3) reset sequence is correct, "
        "(4) clock is started before signal access."
    ),
}


def build_correction_hint(error_type: str | None, console_output: str) -> str:
    """Generate targeted self-correction hint.

    Extracts the most relevant error lines from console output and
    combines with error-type-specific guidance.
    """
    if not error_type:
        return ""

    hint = _CORRECTION_HINTS.get(error_type, _CORRECTION_HINTS["runtime"])

    # Extract key error lines from console output
    error_lines: list[str] = []
    for line in console_output.split("\n"):
        line_lower = line.lower().strip()
        if any(kw in line_lower for kw in (
            "error", "traceback", "assert", "fail", "exception",
            "syntaxerror", "attributeerror", "nameerror",
        )):
            error_lines.append(line.strip())
            if len(error_lines) >= 5:
                break

    if error_lines:
        hint += "\n\nKey error lines:\n" + "\n".join(error_lines)

    return hint


# ---------------------------------------------------------------------------
# Retryability check
# ---------------------------------------------------------------------------

def is_retryable(error_type: str | None) -> bool:
    """Determine if an error type is fixable by self-correction.

    NOT retryable:
        - rtl_compile: RTL has syntax errors, test code can't fix that.
        - interface_mismatch: Test references non-existent DUT pins.
          Rewriting Python won't create hardware pins.
    """
    if error_type in ("rtl_compile", "interface_mismatch"):
        return False
    return True


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class EvaluationAgent(BaseAgent):
    """Evaluate simulation results and trigger self-correction if needed.

    Enhanced in Sprint 4:
        - Generates targeted correction_hint per error type
        - Skips retry for rtl_compile errors (unfixable from test side)
        - Extracts key error lines from console output
    """

    name = "evaluation_agent"

    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Classify simulation outcome and decide next step."""
        raw_results = state.get("simulation_results", [])
        retries = state.get("self_correction_count", 0)

        evaluated: list[dict[str, Any]] = []
        has_retryable_failure = False

        for raw in raw_results:
            result = SimulationResult(**raw) if isinstance(raw, dict) else raw

            # Classify error type if not already set
            error_type = result.error_type
            if result.status != "PASS" and not error_type:
                error_type = classify_error(result.console_output)

            # Check for HW bug detection
            detects = result.detects_hw_bug
            if result.status == "PASS" and not detects:
                detects = check_hw_bug_detection(result.console_output)

            # Build correction hint for self-correction loop
            hint = ""
            if result.status != "PASS":
                hint = build_correction_hint(error_type, result.console_output)
                if is_retryable(error_type):
                    has_retryable_failure = True

            evaluated.append(SimulationResult(
                status=result.status,
                console_output=result.console_output,
                error_type=error_type,
                retry_count=retries,
                detects_hw_bug=detects,
                test_count=result.test_count,
                pass_count=result.pass_count,
                fail_count=result.fail_count,
                duration_seconds=result.duration_seconds,
                correction_hint=hint,
            ).model_dump())

        # Only increment retry count if there are retryable failures
        new_count = retries + 1 if has_retryable_failure else retries

        return {
            "simulation_results": evaluated,
            "self_correction_count": new_count,
        }

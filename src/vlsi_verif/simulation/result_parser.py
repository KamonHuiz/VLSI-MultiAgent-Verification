"""Simulation result parsing — JUnit XML + cocotb log + console output.

Parses structured output from cocotb simulation runs to extract test counts,
pass/fail status, timing info, and error classification.

Supports:
    - ``results.xml`` (JUnit XML produced by cocotb)
    - ``cocotb.log``  (detailed simulation log)
    - Raw console output (stdout + stderr fallback)
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from vlsi_verif.schemas.execution import SimulationResult


# ---------------------------------------------------------------------------
# JUnit XML Parser (results.xml)
# ---------------------------------------------------------------------------

def parse_junit_xml(xml_path: Path) -> dict[str, Any]:
    """Parse cocotb results.xml (JUnit format).

    Returns:
        Dict with keys: test_count, pass_count, fail_count, error_count,
        duration_seconds, failures (list of dicts with name + message)
    """
    result: dict[str, Any] = {
        "test_count": 0,
        "pass_count": 0,
        "fail_count": 0,
        "error_count": 0,
        "duration_seconds": 0.0,
        "failures": [],
    }

    if not xml_path.exists():
        return result

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()

        # <testsuites> or <testsuite> root
        if root.tag == "testsuites":
            suites = root.findall("testsuite")
        elif root.tag == "testsuite":
            suites = [root]
        else:
            return result

        for suite in suites:
            tests = int(suite.get("tests", "0"))
            failures = int(suite.get("failures", "0"))
            errors = int(suite.get("errors", "0"))
            time_str = suite.get("time", "0")

            result["test_count"] += tests
            result["fail_count"] += failures
            result["error_count"] += errors
            result["duration_seconds"] += float(time_str)

            # Extract failure details
            for tc in suite.findall("testcase"):
                tc_name = tc.get("name", "unknown")
                failure_elem = tc.find("failure")
                error_elem = tc.find("error")

                if failure_elem is not None:
                    result["failures"].append({
                        "name": tc_name,
                        "message": (failure_elem.get("message", "")
                                    or failure_elem.text or "")[:500],
                        "type": "failure",
                    })
                elif error_elem is not None:
                    result["failures"].append({
                        "name": tc_name,
                        "message": (error_elem.get("message", "")
                                    or error_elem.text or "")[:500],
                        "type": "error",
                    })

        result["pass_count"] = (
            result["test_count"] - result["fail_count"] - result["error_count"]
        )

    except (ET.ParseError, ValueError, OSError) as e:
        result["parse_error"] = str(e)

    return result


# ---------------------------------------------------------------------------
# Console Output Parser (fallback when no JUnit XML)
# ---------------------------------------------------------------------------

_COCOTB_PASS_RE = re.compile(
    r"(?:test\s+\w+\s+)?passed",
    re.IGNORECASE,
)

_COCOTB_FAIL_RE = re.compile(
    r"(?:test\s+\w+\s+)?failed",
    re.IGNORECASE,
)

_COCOTB_RESULT_LINE_RE = re.compile(
    r"(\w+)\s+(passed|failed)",
    re.IGNORECASE,
)


def parse_console_output(console: str) -> dict[str, Any]:
    """Parse raw console output from cocotb/iverilog simulation.

    Returns:
        Dict with: test_count, pass_count, fail_count, error_type,
        detects_hw_bug, failures
    """
    output_lower = console.lower()

    pass_count = len(_COCOTB_PASS_RE.findall(console))
    fail_count = len(_COCOTB_FAIL_RE.findall(console))
    test_count = pass_count + fail_count

    # Classify error type
    error_type = None
    if re.search(r"syntaxerror|indentationerror|tablerror", output_lower):
        error_type = "python_syntax"
    elif re.search(
        r"cocotb\.result\.|testfailure|testsuccess.*false|cocotb error",
        output_lower,
    ):
        error_type = "cocotb_error"
    elif re.search(
        r"syntax error|error:.*\.sv|error:.*\.v|vvp: error|iverilog.*error",
        output_lower,
    ):
        error_type = "rtl_compile"
    elif re.search(
        r"runtime.*error|segfault|traceback|exception",
        output_lower,
    ):
        error_type = "runtime"

    # Check for HW bug detection evidence
    detects_hw_bug = bool(re.search(
        r"assertion.*fail|mismatch.*detect|protocol.*violation|bug.*detect",
        output_lower,
    ))

    # Extract individual failure messages
    failures = []
    for m in _COCOTB_RESULT_LINE_RE.finditer(console):
        if m.group(2).lower() == "failed":
            failures.append({
                "name": m.group(1),
                "message": "",
                "type": "failure",
            })

    return {
        "test_count": test_count,
        "pass_count": pass_count,
        "fail_count": fail_count,
        "error_type": error_type,
        "detects_hw_bug": detects_hw_bug,
        "failures": failures,
    }


# ---------------------------------------------------------------------------
# Merge All Sources → SimulationResult
# ---------------------------------------------------------------------------

def build_simulation_result(
    console_output: str,
    exit_code: int,
    duration_seconds: float = 0.0,
    work_dir: Path | None = None,
) -> SimulationResult:
    """Build a structured SimulationResult from all available sources.

    Priority: JUnit XML > Console parsing > exit code.
    """
    # Try JUnit XML first (cocotb writes results.xml in work_dir)
    junit_data: dict[str, Any] = {}
    if work_dir:
        xml_path = work_dir / "results.xml"
        if xml_path.exists():
            junit_data = parse_junit_xml(xml_path)

    # Console parsing as fallback
    console_data = parse_console_output(console_output)

    # Merge: prefer JUnit when available
    test_count = junit_data.get("test_count") or console_data.get("test_count", 0)
    pass_count = junit_data.get("pass_count") or console_data.get("pass_count", 0)
    fail_count = junit_data.get("fail_count") or console_data.get("fail_count", 0)
    duration = junit_data.get("duration_seconds") or duration_seconds

    # Determine status
    if exit_code != 0 and not test_count:
        status = "ERROR"
    elif fail_count > 0 or junit_data.get("error_count", 0) > 0:
        status = "FAIL"
    elif exit_code != 0:
        status = "FAIL"
    elif test_count == 0:
        status = "ERROR"  # No tests ran
    else:
        status = "PASS"

    # Error type from console (JUnit doesn't classify error types)
    error_type = console_data.get("error_type") if status != "PASS" else None

    # HW bug detection
    detects_hw_bug = console_data.get("detects_hw_bug", False)

    return SimulationResult(
        status=status,
        console_output=console_output,
        error_type=error_type,
        detects_hw_bug=detects_hw_bug,
        test_count=test_count,
        pass_count=pass_count,
        fail_count=fail_count,
        duration_seconds=duration,
    )

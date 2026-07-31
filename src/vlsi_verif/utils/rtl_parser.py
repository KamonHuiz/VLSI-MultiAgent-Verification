"""Deterministic RTL parser — extracts module topology from Verilog/SystemVerilog.

Two parsing strategies, tried in order:
    1. **Regex-based parser** (primary) — handles SystemVerilog constructs
       (``logic``, ``parameter int``, ``import``, ``always_ff``) that pyverilog
       may choke on.  Works directly on the source text.
    2. **pyverilog AST parser** (fallback) — used for pure Verilog files or
       when the regex parser cannot extract ports.

**Design rule**: This is purely deterministic — no LLM is involved.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from vlsi_verif.schemas.rtl import CircuitTopologyModel, PinModel


# ---------------------------------------------------------------------------
# Regex-based SystemVerilog port parser
# ---------------------------------------------------------------------------

# Matches: input/output/inout  [optional type]  [optional packed range]  name  [optional unpacked]
_PORT_RE = re.compile(
    r"""
    ^\s*
    (?P<dir>input|output|inout)     # direction
    \s+
    (?:logic|wire|reg|integer)?\s*  # optional type keyword
    (?:signed\s+)?                  # optional signed
    (?P<range>\[.+?\])?\s*          # optional packed bit range, e.g. [31:0]
    (?P<name>[a-zA-Z_]\w*)          # port name
    \s*(?:,|\)|;)?                  # terminated by , or ) or ;
    """,
    re.VERBOSE | re.MULTILINE,
)

# Matches: parameter int NAME = VALUE  or  parameter NAME = VALUE
_PARAM_RE = re.compile(
    r"""
    ^\s*parameter\s+
    (?:int\s+)?                     # optional 'int' type (SV)
    (?P<name>[a-zA-Z_]\w*)          # parameter name
    \s*=\s*
    (?P<value>[^,;)\n]+)            # parameter value (up to , ; ) or newline)
    """,
    re.VERBOSE | re.MULTILINE,
)

# Matches: module NAME
_MODULE_RE = re.compile(
    r"^\s*module\s+(?P<name>[a-zA-Z_]\w*)",
    re.MULTILINE,
)

# Matches submodule instantiation: module_name #(...) instance_name (
# or: module_name instance_name (
_INSTANCE_RE = re.compile(
    r"""
    ^\s*
    (?P<module>[a-zA-Z_]\w*)        # module type name
    \s+
    (?:\#\s*\(.*?\)\s+)?            # optional parameter override #(...)
    (?P<inst>[a-zA-Z_]\w*)          # instance name
    \s*\(                           # opening paren of port connections
    """,
    re.VERBOSE | re.MULTILINE | re.DOTALL,
)

# SV keywords and primitives that should not be matched as instantiations
_SV_KEYWORDS = frozenset({
    "module", "endmodule", "input", "output", "inout", "wire", "reg", "logic",
    "assign", "always", "always_ff", "always_comb", "always_latch", "initial",
    "parameter", "localparam", "generate", "genvar", "for", "if", "else",
    "begin", "end", "case", "endcase", "unique", "typedef", "enum", "struct",
    "import", "package", "endpackage", "function", "endfunction", "task",
    "endtask", "return", "default", "posedge", "negedge",
})


def _strip_comments(source: str) -> str:
    """Remove single-line (//) and multi-line (/* */) comments."""
    # Remove multi-line comments first
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    # Remove single-line comments
    source = re.sub(r"//.*$", "", source, flags=re.MULTILINE)
    return source


def _normalise_width(range_str: str | None) -> str:
    """Convert a Verilog range like '[31:0]' → '31:0', or None → '1'."""
    if not range_str:
        return "1"
    # Strip brackets and whitespace
    inner = range_str.strip("[] \t")
    return inner if inner else "1"


def _direction_literal(d: str) -> Literal["input", "output", "inout"]:
    d = d.strip().lower()
    if d == "input":
        return "input"
    elif d == "output":
        return "output"
    return "inout"


def _parse_sv_source(source: str, file_path: str = "") -> CircuitTopologyModel | None:
    """Parse a SystemVerilog source string using regex patterns.

    Returns None if no module declaration is found.
    """
    clean = _strip_comments(source)

    # Find module name
    mod_match = _MODULE_RE.search(clean)
    if not mod_match:
        return None
    module_name = mod_match.group("name")

    # Extract the module header (from 'module' to first ');')
    mod_start = mod_match.start()
    # Find the closing ); of the port list
    header_end = clean.find(");", mod_start)
    if header_end == -1:
        header_end = clean.find("endmodule", mod_start)
    if header_end == -1:
        header_end = len(clean)

    header = clean[mod_start : header_end + 2]

    # Extract parameters from the header (within #( ... ))
    parameters: dict[str, str] = {}
    param_block_match = re.search(r"#\s*\((.*?)\)\s*\(", header, re.DOTALL)
    if param_block_match:
        param_block = param_block_match.group(1)
        for pm in _PARAM_RE.finditer(param_block):
            parameters[pm.group("name")] = pm.group("value").strip().rstrip(",")

    # Extract ports
    pins: list[PinModel] = []
    seen_names: set[str] = set()
    for pm in _PORT_RE.finditer(header):
        name = pm.group("name")
        if name in seen_names:
            continue
        seen_names.add(name)
        pins.append(PinModel(
            name=name,
            direction=_direction_literal(pm.group("dir")),
            width=_normalise_width(pm.group("range")),
        ))

    # Extract submodule instantiations (in the body after the header)
    body = clean[header_end:]
    submodules: list[str] = []
    seen_modules: set[str] = set()
    for im in _INSTANCE_RE.finditer(body):
        mod_type = im.group("module")
        if mod_type.lower() not in _SV_KEYWORDS and mod_type not in seen_modules:
            seen_modules.add(mod_type)
            submodules.append(mod_type)

    return CircuitTopologyModel(
        module_name=module_name,
        pins=pins,
        parameters=parameters,
        submodules=submodules,
    )


# ---------------------------------------------------------------------------
# Multi-file parser
# ---------------------------------------------------------------------------

def parse_rtl(file_paths: list[str | Path]) -> CircuitTopologyModel:
    """Parse Verilog/SystemVerilog files and extract the top module topology.

    Parses all provided files and returns the topology of the **last module**
    found (conventionally the top-level module, which is listed last in the
    compile order).

    Args:
        file_paths: One or more paths to ``.v`` / ``.sv`` files.

    Returns:
        A ``CircuitTopologyModel`` for the top-level module.

    Raises:
        FileNotFoundError: If any input file doesn't exist.
        ValueError: If no module declaration is found in any file.
    """
    if not file_paths:
        raise ValueError("At least one RTL file path is required")

    # Validate all files exist
    resolved: list[Path] = []
    for fp in file_paths:
        p = Path(fp)
        if not p.exists():
            raise FileNotFoundError(f"RTL file not found: {p}")
        resolved.append(p)

    # Parse each file, collect all module topologies
    all_modules: list[CircuitTopologyModel] = []
    for p in resolved:
        source = p.read_text(encoding="utf-8", errors="replace")
        result = _parse_sv_source(source, str(p))
        if result:
            all_modules.append(result)

    if not all_modules:
        raise ValueError(
            f"No module declarations found in: {[str(p) for p in resolved]}"
        )

    # Return the last module (conventionally the top-level)
    return all_modules[-1]


def parse_all_modules(file_paths: list[str | Path]) -> list[CircuitTopologyModel]:
    """Parse all modules from the given files (not just the top).

    Useful when you need the topology of every module in a design.
    """
    if not file_paths:
        raise ValueError("At least one RTL file path is required")

    all_modules: list[CircuitTopologyModel] = []
    for fp in file_paths:
        p = Path(fp)
        if not p.exists():
            raise FileNotFoundError(f"RTL file not found: {p}")

        source = p.read_text(encoding="utf-8", errors="replace")

        # Find ALL module declarations in this file
        clean = _strip_comments(source)
        for mod_match in _MODULE_RE.finditer(clean):
            mod_start = mod_match.start()
            # Find the end of this module
            mod_end = clean.find("endmodule", mod_start)
            if mod_end == -1:
                mod_end = len(clean)
            else:
                mod_end += len("endmodule")

            mod_source = clean[mod_start:mod_end]
            result = _parse_sv_source(mod_source, str(p))
            if result:
                all_modules.append(result)

    return all_modules

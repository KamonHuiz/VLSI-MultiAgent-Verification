"""Entry point for the NanoChip v1.2 multi-agent verification pipeline.

Run with:  uv run python main.py   (or:  uv run vlsi-verif)

CLI commands::

    vlsi-verif config                             # show config
    vlsi-verif run --rtl hw/rtl/axi4_slave/*.sv   # run pipeline
    vlsi-verif ingest --spec hw/specs/spec.pdf    # ingest spec only
    vlsi-verif report reports/dut_20260731.json   # re-render report
    vlsi-verif serve                              # start FastAPI server
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from vlsi_verif import __version__
from vlsi_verif.config import get_settings, PROJECT_ROOT


# ---------------------------------------------------------------------------
# Rich console helpers
# ---------------------------------------------------------------------------

def _get_console():
    """Lazy import Rich console with Windows UTF-8 fix."""
    import os
    import sys

    # Fix Windows encoding: force UTF-8 for Rich emoji/unicode output
    if sys.platform == "win32":
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    from rich.console import Console
    return Console(force_terminal=True)


def _print_config() -> None:
    """Print configuration summary with Rich formatting."""
    console = _get_console()
    settings = get_settings()

    from rich.table import Table
    from rich.panel import Panel

    # Header
    console.print(Panel(
        f"[bold cyan]NanoChip v{__version__}[/] — Multi-Agent Hardware Verification",
        style="bold",
    ))

    # LLM table
    t = Table(title="LLM Providers", show_header=True, header_style="bold magenta")
    t.add_column("Provider", style="cyan")
    t.add_column("Status")
    t.add_column("Model")

    gemini_ok = "✅ set" if settings.gemini_api_key else "❌ MISSING"
    anthropic_ok = "✅ set" if settings.anthropic_api_key else "❌ MISSING"

    t.add_row("Gemini", gemini_ok, settings.gemini_model)
    t.add_row("Gemini Pro", gemini_ok, settings.gemini_pro_model)
    t.add_row("Anthropic", anthropic_ok, settings.planner_model)
    console.print(t)

    # Infra table
    t2 = Table(title="Infrastructure", show_header=True, header_style="bold magenta")
    t2.add_column("Component", style="cyan")
    t2.add_column("Value")

    t2.add_row("PostgreSQL", settings.postgres_dsn)
    t2.add_row("iverilog", settings.iverilog_bin)
    t2.add_row("vvp", settings.vvp_bin)
    t2.add_row("Sim work dir", str(settings.sim_work_dir))
    t2.add_row("Max retries", str(settings.max_self_correction_retries))
    console.print(t2)

    # Paths
    t3 = Table(title="Paths", show_header=True, header_style="bold magenta")
    t3.add_column("Name", style="cyan")
    t3.add_column("Path")
    t3.add_row("Specs", str(settings.specs_dir))
    t3.add_row("Vector Store", str(settings.vector_store_dir))
    t3.add_row("Knowledge Base", str(settings.knowledge_base_dir))
    t3.add_row("Plans", str(settings.plans_dir))
    t3.add_row("Reports", str(PROJECT_ROOT / "reports"))
    console.print(t3)


# ---------------------------------------------------------------------------
# Spec auto-discovery
# ---------------------------------------------------------------------------

def find_spec_for_protocol(protocol: str) -> str:
    """Auto-discover spec PDF for a given protocol in hw/specs/.

    Search order:
        1. hw/specs/<protocol>/   (e.g. hw/specs/axi4/*.pdf)
        2. hw/specs/              (any PDF matching protocol name)
        3. data/specs/            (legacy location)

    Returns path string or empty string if not found.
    """
    protocol_lower = protocol.lower().replace("-", "").replace("_", "")

    search_dirs = [
        PROJECT_ROOT / "hw" / "specs" / protocol_lower,
        PROJECT_ROOT / "hw" / "specs",
        PROJECT_ROOT / "data" / "specs",
    ]

    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for pdf in search_dir.glob("*.pdf"):
            fname = pdf.stem.lower().replace("-", "").replace("_", "")
            if protocol_lower in fname or "amba" in fname:
                return str(pdf)
        if search_dir.name == protocol_lower:
            pdfs = list(search_dir.glob("*.pdf"))
            if pdfs:
                return str(pdfs[0])

    return ""


# ---------------------------------------------------------------------------
# RTL auto-discovery
# ---------------------------------------------------------------------------

def discover_rtl_files(paths: list[str]) -> list[str]:
    """Expand directory paths to individual .sv/.v files.

    If a path is a directory, glob all .sv and .v files in it.
    """
    result = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            result.extend(str(f) for f in sorted(path.glob("*.sv")))
            result.extend(str(f) for f in sorted(path.glob("*.v")))
        elif path.exists():
            result.append(str(path))
        else:
            print(f"Warning: RTL path not found: {p}", file=sys.stderr)
    return result


# ---------------------------------------------------------------------------
# Pipeline runner with Rich live progress
# ---------------------------------------------------------------------------

_NODE_LABELS = {
    "ingest": "📥 Ingestion",
    "rtl_comprehend": "🔬 RTL Comprehension",
    "check_baseline": "🔍 Baseline Check",
    "spec_full": "📋 Full Spec Analysis",
    "spec_delta": "📋 Delta Spec Analysis",
    "merge_specs": "🔀 Merge Specs",
    "cross_reference": "🔗 Cross-Reference",
    "planning": "📝 Planning",
    "package_plan": "📦 Package Plan",
    "hitl_gate": "👤 HITL Gate",
    "execute": "⚙️ Test Generation",
    "simulate": "🚀 Simulation",
    "evaluate": "📊 Evaluation",
    "quality_gate": "🏅 Quality Gate",
    "knowledge_commit": "💾 Knowledge Commit",
    "report": "📄 Report Generation",
}


def run_pipeline(
    rtl_paths: list[str],
    spec_path: str = "",
    protocol: str = "AXI4",
    module_description: str = "",
    verbose: bool = False,
) -> dict:
    """Run the full NanoChip v1.2 verification pipeline with progress.

    Args:
        rtl_paths:          Paths to Verilog/SystemVerilog files.
        spec_path:          Path to the protocol spec PDF.
        protocol:           Target protocol (default: AXI4).
        module_description: Free-text module description.
        verbose:            Print each node as it executes.

    Returns:
        Final pipeline state dict. Exit code: 0=pass, 1=fail, 2=error.
    """
    from vlsi_verif.orchestrator.graph import build_graph

    console = _get_console()

    # Auto-discover spec PDF if not provided
    if not spec_path:
        spec_path = find_spec_for_protocol(protocol)
        if spec_path:
            console.print(f"  [dim]Auto-discovered spec:[/] {spec_path}")

    # Auto-discover RTL files
    rtl_paths = discover_rtl_files(rtl_paths)
    if not rtl_paths:
        console.print("[red]Error: No RTL files found.[/]")
        sys.exit(2)

    console.print(f"  [dim]RTL files:[/] {len(rtl_paths)} files")
    console.print(f"  [dim]Protocol:[/] {protocol}")
    console.print()

    graph = build_graph()
    initial_state = {
        "rtl_paths": rtl_paths,
        "spec_path": spec_path,
        "protocol_target": protocol,
        "module_description": module_description,
        "self_correction_count": 0,
        "revision_count": 0,
    }

    # Use graph.stream() for real-time node progress
    from rich.live import Live
    from rich.table import Table
    from rich.text import Text

    result = {}
    completed_nodes: list[str] = []
    current_node = ""

    def _build_progress_table() -> Table:
        table = Table(title="Pipeline Progress", show_header=False, expand=True)
        table.add_column("Status", width=3)
        table.add_column("Node")
        for name, label in _NODE_LABELS.items():
            if name in completed_nodes:
                table.add_row("✅", f"[green]{label}[/]")
            elif name == current_node:
                table.add_row("🔄", f"[yellow bold]{label}[/]")
            else:
                table.add_row("⬜", f"[dim]{label}[/]")
        return table

    try:
        with Live(_build_progress_table(), console=console, refresh_per_second=2) as live:
            for event in graph.stream(initial_state):
                # event is {node_name: state_update}
                for node_name, update in event.items():
                    current_node = node_name
                    live.update(_build_progress_table())

                    if isinstance(update, dict):
                        result.update(update)

                    completed_nodes.append(node_name)
                    live.update(_build_progress_table())

    except Exception as e:
        console.print(f"\n[red bold]Pipeline error:[/] {e}")
        return {"_exit_code": 2, "_error": str(e)}

    # Merge final state
    result.update(initial_state)
    return result


def print_results(result: dict) -> int:
    """Print pipeline results and return exit code."""
    console = _get_console()

    from rich.panel import Panel
    from rich.table import Table
    from rich.markdown import Markdown

    # Report path
    report_path = result.get("report_path", "")
    structured = result.get("structured_report", {})

    if structured:
        # Summary table
        sim = structured.get("simulation", {})
        compliance = structured.get("spec_compliance", {})
        overall = structured.get("overall_status", "UNKNOWN")

        status_style = "green bold" if overall == "PASS" else "red bold"
        console.print(Panel(
            f"[{status_style}]{overall}[/]",
            title="Overall Status",
            expand=False,
        ))

        t = Table(title="Results Summary")
        t.add_column("Metric", style="cyan")
        t.add_column("Value")
        t.add_row("Tests Generated", str(sim.get("tests_generated", 0)))
        t.add_row("Tests Passed", f"[green]{sim.get('tests_passed', 0)}[/]")
        t.add_row("Tests Failed", f"[red]{sim.get('tests_failed', 0)}[/]")
        t.add_row("Compliance Score", f"{compliance.get('score', 0):.1%}")
        t.add_row("Golden Testcases", str(len(structured.get("golden_testcases", []))))
        t.add_row("Pipeline Duration", f"{structured.get('pipeline_duration_seconds', 0):.2f}s")
        t.add_row("Self-Correction Retries", str(sim.get("self_correction_retries", 0)))
        console.print(t)

        if report_path:
            console.print(f"\n📄 Report saved: [link=file://{report_path}]{report_path}[/link]")

        # Return exit code
        if overall == "PASS":
            return 0
        elif overall == "FAIL":
            return 1
        else:
            return 2

    # Fallback: plain text report
    final_report = result.get("final_report", "")
    if final_report:
        console.print(final_report)

    return 0 if not result.get("_error") else 2


# ---------------------------------------------------------------------------
# Report re-render
# ---------------------------------------------------------------------------

def rerender_report(json_path: str) -> None:
    """Re-render a saved JSON report to Markdown and print it."""
    console = _get_console()
    from rich.markdown import Markdown
    from vlsi_verif.schemas.report import VerificationReport
    from vlsi_verif.agents.report_generator import render_markdown

    path = Path(json_path)
    if not path.exists():
        console.print(f"[red]Report not found: {json_path}[/]")
        sys.exit(1)

    data = json.loads(path.read_text(encoding="utf-8"))
    report = VerificationReport(**data)
    md = render_markdown(report)
    console.print(Markdown(md))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cli() -> None:
    """CLI entry point with subcommands."""
    parser = argparse.ArgumentParser(
        description="NanoChip v1.2 — Multi-Agent Hardware Verification",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  vlsi-verif config
  vlsi-verif run --rtl hw/rtl/axi4_slave/axi4_slave_top.sv
  vlsi-verif run --rtl hw/rtl/axi4_slave/ --protocol AXI4
  vlsi-verif ingest --spec hw/specs/IHI0022C.pdf --protocol AXI4
  vlsi-verif report reports/axi4_slave_top_20260731.json
  vlsi-verif serve
""",
    )

    sub = parser.add_subparsers(dest="command", help="Available commands")

    # --- config ---
    sub.add_parser("config", help="Show configuration summary")

    # --- run ---
    run_p = sub.add_parser("run", help="Run verification pipeline")
    run_p.add_argument(
        "--rtl", nargs="+", required=True,
        help="RTL files or directories containing .sv/.v files",
    )
    run_p.add_argument("--spec", default="", help="Protocol spec PDF path")
    run_p.add_argument("--protocol", default="AXI4", help="Target protocol")
    run_p.add_argument("--desc", default="", help="Module description")
    run_p.add_argument("--verbose", "-v", action="store_true")

    # --- ingest ---
    ingest_p = sub.add_parser("ingest", help="Ingest spec PDF into KB")
    ingest_p.add_argument("--spec", required=True, help="Spec PDF path")
    ingest_p.add_argument("--protocol", default="AXI4", help="Protocol name")

    # --- report ---
    report_p = sub.add_parser("report", help="Re-render a saved JSON report")
    report_p.add_argument("path", help="Path to report .json file")

    # --- serve ---
    serve_p = sub.add_parser("serve", help="Start FastAPI server")
    serve_p.add_argument("--host", default="0.0.0.0")
    serve_p.add_argument("--port", type=int, default=8000)

    # Legacy flags for backward compatibility
    parser.add_argument("--run", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--rtl", nargs="+", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--spec", default="", help=argparse.SUPPRESS)
    parser.add_argument("--protocol", default="AXI4", help=argparse.SUPPRESS)
    parser.add_argument("--desc", default="", help=argparse.SUPPRESS)
    parser.add_argument("--ingest-only", action="store_true", help=argparse.SUPPRESS)

    args = parser.parse_args()

    # Handle subcommands
    if args.command == "config":
        _print_config()
        return

    if args.command == "run":
        result = run_pipeline(
            rtl_paths=args.rtl,
            spec_path=args.spec,
            protocol=args.protocol,
            module_description=args.desc,
            verbose=args.verbose,
        )
        exit_code = print_results(result)
        sys.exit(exit_code)

    if args.command == "ingest":
        from vlsi_verif.rag import ingest_spec
        n = ingest_spec(args.spec, protocol=args.protocol)
        _get_console().print(f"[green]Ingested {n} chunks from {args.spec}[/]")
        return

    if args.command == "report":
        rerender_report(args.path)
        return

    if args.command == "serve":
        from vlsi_verif.api.app import start_server
        start_server(host=args.host, port=args.port)
        return

    # Legacy flag support
    if args.ingest_only:
        if not args.spec:
            print("Error: --spec is required with --ingest-only")
            sys.exit(1)
        from vlsi_verif.rag import ingest_spec
        n = ingest_spec(args.spec, protocol=args.protocol)
        print(f"Ingested {n} chunks from {args.spec}")
        return

    if args.run:
        if not args.rtl:
            print("Error: --rtl is required with --run")
            sys.exit(1)
        result = run_pipeline(
            rtl_paths=args.rtl,
            spec_path=args.spec,
            protocol=args.protocol,
            module_description=args.desc,
        )
        exit_code = print_results(result)
        sys.exit(exit_code)

    # Default: show config
    _print_config()


def main() -> None:
    """Backward-compatible entry point."""
    _print_config()


if __name__ == "__main__":
    cli()

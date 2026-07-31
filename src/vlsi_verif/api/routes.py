"""API route definitions for the NanoChip v1.2 verification service.

Uses ``graph.stream()`` with in-memory job tracking so ``/api/jobs/{job_id}``
can report real-time ``current_node`` and ``progress_pct``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from vlsi_verif import __version__
from vlsi_verif.config import PROJECT_ROOT

from .models import (
    VerifyRequest,
    VerifyResponse,
    JobStatus,
    IngestRequest,
    IngestResponse,
    ReportSummary,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# In-memory job store (PoC — no persistence across restarts)
# ---------------------------------------------------------------------------

_NODE_ORDER = [
    "ingest", "rtl_comprehend", "check_baseline",
    "spec_full", "spec_delta", "merge_specs",
    "cross_reference", "planning", "package_plan", "hitl_gate",
    "execute", "simulate", "evaluate",
    "quality_gate", "knowledge_commit", "report",
]

_jobs: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@router.get("/")
async def health_check():
    """Health check endpoint."""
    return {
        "service": "NanoChip v1.2 Verification API",
        "version": __version__,
        "status": "ok",
    }


@router.get("/api/config")
async def get_config():
    """Return current configuration (secrets redacted)."""
    from vlsi_verif.config import get_settings
    s = get_settings()
    return {
        "gemini_model": s.gemini_model,
        "gemini_api_key": "***" if s.gemini_api_key else "MISSING",
        "max_retries": s.max_self_correction_retries,
        "iverilog": s.iverilog_bin,
        "specs_dir": str(s.specs_dir),
        "reports_dir": str(PROJECT_ROOT / "reports"),
    }


# ---------------------------------------------------------------------------
# Pipeline execution (async)
# ---------------------------------------------------------------------------

def _run_pipeline_sync(job_id: str, request: VerifyRequest) -> None:
    """Run pipeline synchronously in a thread, updating job store."""
    from vlsi_verif.orchestrator.graph import build_graph

    _jobs[job_id]["status"] = "running"

    try:
        graph = build_graph()

        # Discover RTL files
        rtl_paths = []
        for p in request.rtl_paths:
            path = Path(p)
            if path.is_dir():
                rtl_paths.extend(str(f) for f in sorted(path.glob("*.sv")))
                rtl_paths.extend(str(f) for f in sorted(path.glob("*.v")))
            elif path.exists():
                rtl_paths.append(str(path))

        if not rtl_paths:
            _jobs[job_id]["status"] = "failed"
            _jobs[job_id]["error"] = "No RTL files found"
            return

        # Auto-discover spec
        spec_path = request.spec_path
        if not spec_path:
            try:
                from main import find_spec_for_protocol
                spec_path = find_spec_for_protocol(request.protocol)
            except Exception:
                spec_path = ""

        # Auto-ingest PDF spec into ChromaDB if provided
        if spec_path and Path(spec_path).exists() and spec_path.endswith(".pdf"):
            try:
                from vlsi_verif.rag import ingest_spec
                _jobs[job_id]["current_node"] = "spec_ingest"
                n = ingest_spec(spec_path, protocol=request.protocol)
                logger.info("Auto-ingested %d chunks from %s", n, spec_path)
            except Exception as e:
                logger.warning("Spec auto-ingest failed: %s", e)

        initial_state = {
            "rtl_paths": rtl_paths,
            "spec_path": spec_path or "",
            "protocol_target": request.protocol,
            "module_description": request.module_description,
            "self_correction_count": 0,
            "revision_count": 0,
            "job_id": job_id,
        }

        # Use graph.stream() for real-time node tracking
        result = {}
        for event in graph.stream(initial_state):
            for node_name, update in event.items():
                _jobs[job_id]["current_node"] = node_name
                if node_name not in _jobs[job_id]["completed_nodes"]:
                    _jobs[job_id]["completed_nodes"].append(node_name)

                # Calculate progress
                completed = len(_jobs[job_id]["completed_nodes"])
                total = len(_NODE_ORDER)
                _jobs[job_id]["progress_pct"] = round(completed / total * 100, 1)

                if isinstance(update, dict):
                    result.update(update)

        result.update(initial_state)
        _jobs[job_id]["status"] = "completed"
        _jobs[job_id]["result"] = {
            "structured_report": result.get("structured_report"),
            "report_path": result.get("report_path", ""),
            "overall_status": result.get("structured_report", {}).get("overall_status", "UNKNOWN"),
        }
        _jobs[job_id]["progress_pct"] = 100.0

    except Exception as e:
        logger.exception("Pipeline failed for job %s", job_id)
        _jobs[job_id]["status"] = "failed"
        _jobs[job_id]["error"] = str(e)


@router.post("/api/verify", response_model=VerifyResponse)
async def start_verification(request: VerifyRequest):
    """Start a new verification pipeline job (async)."""
    job_id = str(uuid.uuid4())[:8]

    _jobs[job_id] = {
        "status": "queued",
        "current_node": "",
        "completed_nodes": [],
        "progress_pct": 0.0,
        "error": "",
        "result": None,
    }

    # Run in background thread
    asyncio.get_event_loop().run_in_executor(
        None, _run_pipeline_sync, job_id, request,
    )

    return VerifyResponse(
        job_id=job_id,
        status="queued",
        message="Pipeline job queued",
    )


@router.get("/api/jobs/{job_id}", response_model=JobStatus)
async def get_job_status(job_id: str):
    """Get current status of a verification job."""
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    job = _jobs[job_id]
    return JobStatus(
        job_id=job_id,
        status=job["status"],
        current_node=job["current_node"],
        completed_nodes=job["completed_nodes"],
        progress_pct=job["progress_pct"],
        error=job.get("error", ""),
        result=job.get("result"),
    )


# ---------------------------------------------------------------------------
# Spec ingestion
# ---------------------------------------------------------------------------

@router.post("/api/ingest", response_model=IngestResponse)
async def ingest_spec_endpoint(request: IngestRequest):
    """Ingest a protocol spec PDF into the knowledge base."""
    from vlsi_verif.rag import ingest_spec
    try:
        n = ingest_spec(request.spec_path, protocol=request.protocol)
        return IngestResponse(
            chunks_ingested=n,
            spec_path=request.spec_path,
            protocol=request.protocol,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------
# Report management
# ---------------------------------------------------------------------------

@router.get("/api/reports", response_model=list[ReportSummary])
async def list_reports():
    """List all saved verification reports."""
    reports_dir = PROJECT_ROOT / "reports"
    if not reports_dir.exists():
        return []

    summaries = []
    for json_file in sorted(reports_dir.glob("*.json"), reverse=True):
        try:
            data = json.loads(json_file.read_text(encoding="utf-8"))
            summaries.append(ReportSummary(
                filename=json_file.name,
                dut_name=data.get("dut", {}).get("module_name", ""),
                protocol=data.get("protocol", ""),
                overall_status=data.get("overall_status", ""),
                timestamp=data.get("timestamp", ""),
                path=str(json_file),
            ))
        except (json.JSONDecodeError, KeyError):
            summaries.append(ReportSummary(filename=json_file.name))

    return summaries


@router.get("/api/reports/{report_id}")
async def get_report(report_id: str):
    """Fetch a specific report by filename (JSON)."""
    reports_dir = PROJECT_ROOT / "reports"

    # Try exact match first, then with .json extension
    candidates = [
        reports_dir / report_id,
        reports_dir / f"{report_id}.json",
    ]

    for path in candidates:
        if path.exists() and path.suffix == ".json":
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                raise HTTPException(status_code=500, detail="Invalid report JSON")

    raise HTTPException(status_code=404, detail=f"Report {report_id} not found")


@router.get("/api/reports/{report_id}/md")
async def get_report_markdown(report_id: str):
    """Fetch a specific report as rendered Markdown."""
    from fastapi.responses import PlainTextResponse

    reports_dir = PROJECT_ROOT / "reports"

    # Find the matching .md file
    md_candidates = [
        reports_dir / report_id.replace(".json", ".md"),
        reports_dir / f"{report_id}.md",
        reports_dir / report_id,
    ]

    for path in md_candidates:
        if path.exists() and path.suffix == ".md":
            return PlainTextResponse(
                path.read_text(encoding="utf-8"),
                media_type="text/markdown",
            )

    raise HTTPException(status_code=404, detail=f"Markdown report {report_id} not found")

"""NanoChip v1.2 — FastAPI application factory.

Serves the REST API and optional HTMX Web UI dashboard.

Usage::

    # Via CLI
    vlsi-verif serve --port 8000

    # Direct
    uvicorn vlsi_verif.api.app:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from vlsi_verif import __version__
from vlsi_verif.config import PROJECT_ROOT

from .routes import router

logger = logging.getLogger(__name__)

# Template directory
_TEMPLATE_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATE_DIR))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: preload graph on startup."""
    logger.info("NanoChip v%s API starting...", __version__)

    # Ensure reports directory exists
    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    # Pre-import graph module to warm up agent instances
    try:
        from vlsi_verif.orchestrator.graph import build_graph  # noqa: F401
        logger.info("Pipeline graph pre-loaded")
    except Exception as e:
        logger.warning("Could not preload graph: %s", e)

    yield

    logger.info("NanoChip API shutting down")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="NanoChip v1.2 — Hardware Verification API",
        description="Multi-agent AI pipeline for VLSI verification",
        version=__version__,
        lifespan=lifespan,
    )

    # CORS for local development
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API routes
    app.include_router(router)

    # Static files for reports
    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/reports", StaticFiles(directory=str(reports_dir)), name="reports")

    # Web UI routes (Jinja2 + HTMX)
    if _TEMPLATE_DIR.exists():
        @app.get("/ui", response_class=HTMLResponse)
        async def ui_index(request: Request):
            """Main dashboard page."""
            return templates.TemplateResponse(
                request=request,
                name="index.html",
                context={"version": __version__},
            )

        @app.get("/ui/job/{job_id}", response_class=HTMLResponse)
        async def ui_job(request: Request, job_id: str):
            """Job status page with HTMX auto-polling."""
            return templates.TemplateResponse(
                request=request,
                name="job.html",
                context={"job_id": job_id, "version": __version__},
            )

        @app.get("/ui/reports", response_class=HTMLResponse)
        async def ui_reports(request: Request):
            """Report listing page."""
            import json
            reports = []
            for f in sorted(reports_dir.glob("*.json"), reverse=True):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    reports.append({
                        "filename": f.name,
                        "dut": data.get("dut", {}).get("module_name", ""),
                        "status": data.get("overall_status", ""),
                        "timestamp": data.get("timestamp", ""),
                    })
                except (json.JSONDecodeError, KeyError):
                    pass
            return templates.TemplateResponse(
                request=request,
                name="reports.html",
                context={"reports": reports, "version": __version__},
            )

        @app.get("/ui/report/{filename}", response_class=HTMLResponse)
        async def ui_report_detail(request: Request, filename: str):
            """Render a single report as formatted HTML inline."""
            import json as _json
            import markdown as _md

            # Find the matching JSON and MD files
            json_path = reports_dir / filename
            if not json_path.exists():
                json_path = reports_dir / f"{filename}.json"

            md_path = json_path.with_suffix(".md")

            # Read JSON metadata for status/timestamp
            report_name = filename.replace(".json", "")
            overall_status = "UNKNOWN"
            timestamp = ""
            if json_path.exists():
                try:
                    data = _json.loads(json_path.read_text(encoding="utf-8"))
                    overall_status = data.get("overall_status", "UNKNOWN")
                    timestamp = data.get("timestamp", "")
                    report_name = data.get("dut", {}).get("module_name", report_name)
                except _json.JSONDecodeError:
                    pass

            # Convert Markdown → HTML
            report_html = "<p>Markdown report not found.</p>"
            if md_path.exists():
                md_text = md_path.read_text(encoding="utf-8")
                report_html = _md.markdown(
                    md_text,
                    extensions=["tables", "fenced_code", "codehilite"],
                )

            return templates.TemplateResponse(
                request=request,
                name="report_detail.html",
                context={
                    "report_name": report_name,
                    "filename": json_path.name if json_path.exists() else filename,
                    "overall_status": overall_status,
                    "timestamp": timestamp,
                    "report_html": report_html,
                    "version": __version__,
                },
            )

    return app


# Module-level app instance for uvicorn
app = create_app()


def start_server(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Start the uvicorn server."""
    import uvicorn
    uvicorn.run(
        "vlsi_verif.api.app:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )

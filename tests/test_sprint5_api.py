"""Sprint 5 Tests: FastAPI endpoints.

Tests the REST API using httpx TestClient.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# FastAPI test client fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    """Create a FastAPI test client."""
    from fastapi.testclient import TestClient
    from vlsi_verif.api.app import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# API Tests
# ---------------------------------------------------------------------------

class TestHealthCheck:
    """Test health check endpoint."""

    def test_root_returns_200(self, client) -> None:
        resp = client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "version" in data
        assert "NanoChip" in data["service"]

    def test_config_endpoint(self, client) -> None:
        resp = client.get("/api/config")
        assert resp.status_code == 200
        data = resp.json()
        assert "gemini_model" in data
        assert "reports_dir" in data


class TestVerifyEndpoint:
    """Test the /api/verify endpoint."""

    def test_verify_returns_job_id(self, client) -> None:
        resp = client.post("/api/verify", json={
            "rtl_paths": ["hw/rtl/axi4_slave/axi4_slave_top.sv"],
            "protocol": "AXI4",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "job_id" in data
        assert data["status"] == "queued"
        assert len(data["job_id"]) == 8

    def test_verify_with_directory(self, client) -> None:
        resp = client.post("/api/verify", json={
            "rtl_paths": ["hw/rtl/axi4_slave/"],
            "protocol": "AXI4",
        })
        assert resp.status_code == 200
        assert "job_id" in resp.json()


class TestJobStatus:
    """Test the /api/jobs/{job_id} endpoint."""

    def test_unknown_job_returns_404(self, client) -> None:
        resp = client.get("/api/jobs/nonexist")
        assert resp.status_code == 404

    def test_job_status_after_create(self, client) -> None:
        # Create a job
        resp = client.post("/api/verify", json={
            "rtl_paths": ["hw/rtl/axi4_slave/axi4_slave_top.sv"],
            "protocol": "AXI4",
        })
        job_id = resp.json()["job_id"]

        # Check status (may be queued or running)
        resp2 = client.get(f"/api/jobs/{job_id}")
        assert resp2.status_code == 200
        data = resp2.json()
        assert data["job_id"] == job_id
        assert data["status"] in ("queued", "running", "completed", "failed")


class TestReportEndpoints:
    """Test the report listing and retrieval endpoints."""

    def test_list_reports_empty(self, client) -> None:
        """Reports endpoint returns a list (may be empty or have entries)."""
        resp = client.get("/api/reports")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_report_not_found(self, client) -> None:
        resp = client.get("/api/reports/nonexistent.json")
        assert resp.status_code == 404

    def test_markdown_not_found(self, client) -> None:
        resp = client.get("/api/reports/nonexistent/md")
        assert resp.status_code == 404


class TestIngestEndpoint:
    """Test the /api/ingest endpoint."""

    def test_ingest_missing_file(self, client) -> None:
        """Ingest with non-existent file should fail."""
        resp = client.post("/api/ingest", json={
            "spec_path": "/nonexistent/file.pdf",
            "protocol": "AXI4",
        })
        assert resp.status_code == 500


class TestWebUI:
    """Test the Web UI pages are served."""

    def test_ui_index(self, client) -> None:
        resp = client.get("/ui")
        assert resp.status_code == 200
        assert "NanoChip" in resp.text
        assert "Start Verification" in resp.text

    def test_ui_job_page(self, client) -> None:
        resp = client.get("/ui/job/test123")
        assert resp.status_code == 200
        assert "test123" in resp.text

    def test_ui_reports_page(self, client) -> None:
        resp = client.get("/ui/reports")
        assert resp.status_code == 200
        assert "Reports" in resp.text

"""PostgreSQL integration for structured signal data.

Uses ``psycopg2`` for database access. Auto-creates tables on first connect.

Tables:
    - ``protocol_baselines``: Protocol metadata (name, version, created_at)
    - ``signal_definitions``: Structured signal tables from spec PDFs
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

_CREATE_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS protocol_baselines (
    protocol    TEXT PRIMARY KEY,
    version     TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata    JSONB DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS signal_definitions (
    id          SERIAL PRIMARY KEY,
    protocol    TEXT NOT NULL REFERENCES protocol_baselines(protocol) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    direction   TEXT DEFAULT '',
    width       TEXT DEFAULT '',
    description TEXT DEFAULT '',
    UNIQUE (protocol, name)
);

CREATE INDEX IF NOT EXISTS idx_signal_protocol ON signal_definitions(protocol);

CREATE TABLE IF NOT EXISTS spec_tables (
    id           SERIAL PRIMARY KEY,
    protocol     TEXT NOT NULL REFERENCES protocol_baselines(protocol) ON DELETE CASCADE,
    table_ref    TEXT NOT NULL,
    caption      TEXT DEFAULT '',
    source_page  INT DEFAULT 0,
    section      TEXT DEFAULT '',
    raw_json     JSONB NOT NULL,
    UNIQUE (protocol, table_ref)
);

CREATE INDEX IF NOT EXISTS idx_spec_tables_protocol ON spec_tables(protocol);
"""


class PostgresSignalStore:
    """Manage protocol signal definitions in PostgreSQL."""

    def __init__(self, dsn: str | None = None):
        if dsn is None:
            from vlsi_verif.config import get_settings
            dsn = get_settings().postgres_dsn
        self._dsn = dsn
        self._conn = None

    def connect(self) -> None:
        """Establish database connection and create tables if needed."""
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        self._conn.autocommit = True

        with self._conn.cursor() as cur:
            cur.execute(_CREATE_TABLES_SQL)
        logger.info("PostgreSQL connected and tables ensured")

    def _ensure_connected(self) -> None:
        if self._conn is None or self._conn.closed:
            self.connect()

    def close(self) -> None:
        if self._conn and not self._conn.closed:
            self._conn.close()

    def protocol_exists(self, protocol: str) -> bool:
        """Check if a protocol baseline exists in the database."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM protocol_baselines WHERE protocol = %s",
                (protocol,),
            )
            return cur.fetchone() is not None

    def store_baseline(
        self,
        protocol: str,
        version: str = "",
        signals: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Store or update a protocol baseline with its signals."""
        self._ensure_connected()

        with self._conn.cursor() as cur:
            # Upsert baseline
            cur.execute(
                """INSERT INTO protocol_baselines (protocol, version, metadata)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (protocol) DO UPDATE
                   SET version = EXCLUDED.version,
                       metadata = EXCLUDED.metadata""",
                (protocol, version, json.dumps(metadata or {})),
            )

            # Upsert signals
            if signals:
                for sig in signals:
                    cur.execute(
                        """INSERT INTO signal_definitions (protocol, name, direction, width, description)
                           VALUES (%s, %s, %s, %s, %s)
                           ON CONFLICT (protocol, name) DO UPDATE
                           SET direction = EXCLUDED.direction,
                               width = EXCLUDED.width,
                               description = EXCLUDED.description""",
                        (
                            protocol,
                            sig.get("name", ""),
                            sig.get("direction", ""),
                            sig.get("width", ""),
                            sig.get("description", ""),
                        ),
                    )

        logger.info("Stored baseline for %s: %d signals", protocol, len(signals or []))

    def store_signals(self, protocol: str, signals: list[dict[str, Any]]) -> None:
        """Store signal definitions for a protocol (legacy API)."""
        self.store_baseline(protocol, signals=signals)

    def get_signals(self, protocol: str) -> list[dict[str, Any]]:
        """Retrieve all signal definitions for a protocol."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute(
                """SELECT name, direction, width, description
                   FROM signal_definitions WHERE protocol = %s
                   ORDER BY name""",
                (protocol,),
            )
            return [
                {"name": r[0], "direction": r[1], "width": r[2], "description": r[3]}
                for r in cur.fetchall()
            ]

    def get_baseline(self, protocol: str) -> dict[str, Any] | None:
        """Retrieve full baseline: metadata + signals."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT version, created_at, metadata FROM protocol_baselines WHERE protocol = %s",
                (protocol,),
            )
            row = cur.fetchone()
            if not row:
                return None

            signals = self.get_signals(protocol)
            return {
                "protocol": protocol,
                "version": row[0],
                "created_at": row[1].isoformat() if row[1] else "",
                "signal_definitions": signals,
                "metadata": row[2] or {},
            }

    def delete_protocol(self, protocol: str) -> None:
        """Remove a protocol and all its signals."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute("DELETE FROM protocol_baselines WHERE protocol = %s", (protocol,))
        logger.info("Deleted protocol baseline: %s", protocol)

    def store_raw_table(
        self,
        protocol: str,
        table_ref: str,
        caption: str = "",
        source_page: int = 0,
        section: str = "",
        data: dict[str, Any] | None = None,
    ) -> None:
        """Store a raw extracted table from the spec PDF."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute(
                """INSERT INTO spec_tables (protocol, table_ref, caption, source_page, section, raw_json)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (protocol, table_ref) DO UPDATE
                   SET caption = EXCLUDED.caption,
                       source_page = EXCLUDED.source_page,
                       section = EXCLUDED.section,
                       raw_json = EXCLUDED.raw_json""",
                (protocol, table_ref, caption, source_page, section, json.dumps(data or {})),
            )
        logger.info("Stored table %s for %s", table_ref, protocol)

    def get_tables(self, protocol: str) -> list[dict[str, Any]]:
        """Retrieve all raw tables for a protocol."""
        self._ensure_connected()
        with self._conn.cursor() as cur:
            cur.execute(
                """SELECT table_ref, caption, source_page, section, raw_json
                   FROM spec_tables WHERE protocol = %s
                   ORDER BY source_page""",
                (protocol,),
            )
            return [
                {
                    "table_ref": r[0],
                    "caption": r[1],
                    "source_page": r[2],
                    "section": r[3],
                    "data": r[4],
                }
                for r in cur.fetchall()
            ]

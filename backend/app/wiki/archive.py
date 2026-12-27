from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.schemas.harness import WikiPage, WikiVersion
from app.services.grounding import is_citable


def validate_status_change(page: WikiPage, status: str, expected_version: int | None) -> None:
    if expected_version is not None and page.version != expected_version:
        raise ValueError("A newer Wiki version exists. Review the current draft before publishing.")
    if status == "published" and (
        page.confidence == "insufficient" or not any(is_citable(item) for item in page.evidence)
    ):
        raise ValueError("This draft does not contain enough citable evidence to publish.")


class WikiArchive:
    """Stores versions atomically and makes publication replay-safe by source trace."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            with connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS wiki_versions (
                        slug TEXT NOT NULL, version INTEGER NOT NULL,
                        trace_id TEXT NOT NULL UNIQUE, updated_at TEXT NOT NULL,
                        page_json TEXT NOT NULL, PRIMARY KEY (slug, version)
                    )
                """)
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _latest(connection: sqlite3.Connection, slug: str) -> WikiPage | None:
        row = connection.execute(
            "SELECT page_json FROM wiki_versions WHERE slug = ? ORDER BY version DESC LIMIT 1",
            (slug,),
        ).fetchone()
        return WikiPage.model_validate_json(row[0]) if row else None

    def save(self, page: WikiPage) -> WikiPage:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            prior_write = connection.execute(
                "SELECT page_json FROM wiki_versions WHERE trace_id = ?",
                (page.source_trace_id,),
            ).fetchone()
            if prior_write:
                return WikiPage.model_validate_json(prior_write[0])

            existing = self._latest(connection, page.slug)
            if existing:
                page = page.model_copy(update={
                    "id": existing.id,
                    "version": existing.version + 1,
                    "created_at": existing.created_at,
                })
            connection.execute(
                "INSERT INTO wiki_versions VALUES (?, ?, ?, ?, ?)",
                (page.slug, page.version, page.source_trace_id,
                 page.updated_at.isoformat(), page.model_dump_json()),
            )
        return page

    def get(self, slug: str, version: int | None = None) -> WikiPage | None:
        with self._connection() as connection:
            if version is None:
                return self._latest(connection, slug)
            row = connection.execute(
                "SELECT page_json FROM wiki_versions WHERE slug = ? AND version = ?", (slug, version),
            ).fetchone()
            return WikiPage.model_validate_json(row[0]) if row else None

    def versions(self, slug: str) -> list[WikiVersion]:
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT version, json_extract(page_json, '$.status'), trace_id, updated_at
                FROM wiki_versions WHERE slug = ? ORDER BY version DESC
            """, (slug,)).fetchall()
        return [
            WikiVersion(version=version, status=status, source_trace_id=trace_id, updated_at=updated_at)
            for version, status, trace_id, updated_at in rows
        ]

    def list(self) -> list[WikiPage]:
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT wiki_versions.page_json
                FROM wiki_versions
                JOIN (SELECT slug, MAX(version) AS version FROM wiki_versions GROUP BY slug) latest
                    USING (slug, version)
                ORDER BY updated_at DESC
            """).fetchall()
        return [WikiPage.model_validate_json(row[0]) for row in rows]

    def set_status(
        self, slug: str, status: str, expected_version: int | None = None,
    ) -> WikiPage | None:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            page = self._latest(connection, slug)
            if page is None:
                return None
            validate_status_change(page, status, expected_version)
            updated = page.model_copy(update={"status": status, "updated_at": datetime.now(UTC)})
            connection.execute(
                "UPDATE wiki_versions SET page_json = ?, updated_at = ? WHERE trace_id = ?",
                (updated.model_dump_json(), updated.updated_at.isoformat(), updated.source_trace_id),
            )
            return updated

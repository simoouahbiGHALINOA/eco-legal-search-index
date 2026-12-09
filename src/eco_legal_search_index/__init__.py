"""Validated matter/document indexing and deterministic BM25 search."""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_MAX_CONTENT_LENGTH = 1_000_000
_MAX_QUERY_TERMS = 32


def _validate_identifier(value: str | None, field: str, *, optional: bool = False) -> str | None:
    if optional and value is None:
        return None
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must be 1-128 safe identifier characters")
    return value


def _tokens(text: str) -> list[str]:
    return [match.group(0).casefold() for match in _TOKEN.finditer(text)]


def _snippet(content: str, query_terms: set[str], radius: int = 72) -> str:
    lowered = content.casefold()
    offsets = [lowered.find(term) for term in query_terms]
    offsets = [offset for offset in offsets if offset >= 0]
    start = max(0, min(offsets) - radius) if offsets else 0
    end = min(len(content), start + radius * 2)
    prefix = "…" if start else ""
    suffix = "…" if end < len(content) else ""
    return f"{prefix}{content[start:end].strip()}{suffix}"


class EcoLegalSearchIndexStore:
    """Persist matter documents and search them with a title-aware BM25 ranker."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    matter_id TEXT NOT NULL,
                    case_id TEXT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    token_length INTEGER NOT NULL,
                    indexed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS postings (
                    document_id TEXT NOT NULL REFERENCES documents(document_id)
                        ON DELETE CASCADE,
                    term TEXT NOT NULL,
                    body_tf INTEGER NOT NULL,
                    title_tf INTEGER NOT NULL,
                    PRIMARY KEY (document_id, term)
                );
                CREATE INDEX IF NOT EXISTS postings_term_idx ON postings(term);
                CREATE INDEX IF NOT EXISTS documents_matter_idx ON documents(matter_id);
                """
            )

    def index_document(
        self,
        *,
        document_id: str,
        matter_id: str,
        title: str,
        content: str,
        case_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and index or replace a document, including its term postings."""
        document_id = _validate_identifier(document_id, "document_id")  # type: ignore[assignment]
        matter_id = _validate_identifier(matter_id, "matter_id")  # type: ignore[assignment]
        case_id = _validate_identifier(case_id, "case_id", optional=True)
        if not isinstance(title, str) or not title.strip() or len(title) > 500:
            raise ValueError("title must be a non-empty string of at most 500 characters")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content must be a non-empty string")
        if len(content) > _MAX_CONTENT_LENGTH:
            raise ValueError(f"content must not exceed {_MAX_CONTENT_LENGTH} characters")

        title_terms = Counter(_tokens(title))
        body_terms = Counter(_tokens(content))
        all_terms = title_terms.keys() | body_terms.keys()
        if not all_terms:
            raise ValueError("document title and content must contain a searchable term")
        token_length = sum(title_terms.values()) + sum(body_terms.values())
        indexed_at = datetime.now(timezone.utc).isoformat()

        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                """
                INSERT INTO documents(
                    document_id, matter_id, case_id, title, content, token_length, indexed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    matter_id = excluded.matter_id,
                    case_id = excluded.case_id,
                    title = excluded.title,
                    content = excluded.content,
                    token_length = excluded.token_length,
                    indexed_at = excluded.indexed_at
                """,
                (
                    document_id,
                    matter_id,
                    case_id,
                    title.strip(),
                    content,
                    token_length,
                    indexed_at,
                ),
            )
            connection.execute("DELETE FROM postings WHERE document_id = ?", (document_id,))
            connection.executemany(
                "INSERT INTO postings(document_id, term, body_tf, title_tf) "
                "VALUES (?, ?, ?, ?)",
                [
                    (document_id, term, body_terms[term], title_terms[term])
                    for term in sorted(all_terms)
                ],
            )
        return {
            "document_id": document_id,
            "matter_id": matter_id,
            "case_id": case_id,
            "title": title.strip(),
            "token_count": token_length,
            "indexed_at": indexed_at,
        }

    def search(
        self,
        query: str,
        *,
        matter_id: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Return matter-scoped, deterministic BM25 results for a validated query."""
        if not isinstance(query, str) or not query.strip() or len(query) > 512:
            raise ValueError("query must be a non-empty string of at most 512 characters")
        terms = list(dict.fromkeys(_tokens(query)))
        if not terms:
            raise ValueError("query must contain at least one searchable term")
        if len(terms) > _MAX_QUERY_TERMS:
            raise ValueError(f"query must contain no more than {_MAX_QUERY_TERMS} unique terms")
        matter_id = _validate_identifier(matter_id, "matter_id", optional=True)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100")

        scope_sql = " WHERE matter_id = ?" if matter_id is not None else ""
        scope_args: tuple[str, ...] = (matter_id,) if matter_id is not None else ()
        placeholders = ",".join("?" for _ in terms)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            count, avg_length = connection.execute(
                f"SELECT COUNT(*), COALESCE(AVG(token_length), 0) FROM documents{scope_sql}",
                scope_args,
            ).fetchone()
            if not count:
                return []
            filters = " AND d.matter_id = ?" if matter_id is not None else ""
            query_rows = connection.execute(
                f"""
                SELECT d.document_id, d.matter_id, d.case_id, d.title, d.content,
                       d.token_length, p.term, p.body_tf, p.title_tf
                FROM documents AS d
                JOIN postings AS p ON p.document_id = d.document_id
                WHERE p.term IN ({placeholders}){filters}
                """,
                tuple(terms) + scope_args,
            ).fetchall()
            document_frequencies = dict(
                connection.execute(
                    f"""
                    SELECT p.term, COUNT(*)
                    FROM postings AS p
                    JOIN documents AS d ON d.document_id = p.document_id
                    WHERE p.term IN ({placeholders}){filters}
                    GROUP BY p.term
                    """,
                    tuple(terms) + scope_args,
                ).fetchall()
            )

        grouped: dict[str, dict[str, Any]] = {}
        for doc_id, scope, case, title, content, length, term, body_tf, title_tf in query_rows:
            result = grouped.setdefault(
                doc_id,
                {
                    "document_id": doc_id,
                    "matter_id": scope,
                    "case_id": case,
                    "title": title,
                    "content": content,
                    "length": length,
                    "term_frequencies": {},
                },
            )
            result["term_frequencies"][term] = (body_tf, title_tf)

        average_length = avg_length or 1.0
        ranked: list[dict[str, Any]] = []
        query_terms = set(terms)
        for item in grouped.values():
            score = 0.0
            matched: list[str] = []
            for term in terms:
                frequencies = item["term_frequencies"].get(term)
                if frequencies is None:
                    continue
                body_tf, title_tf = frequencies
                term_frequency = body_tf + 2.0 * title_tf
                doc_frequency = document_frequencies[term]
                inverse_frequency = math.log(
                    1 + (count - doc_frequency + 0.5) / (doc_frequency + 0.5)
                )
                denominator = term_frequency + 1.2 * (
                    1 - 0.75 + 0.75 * item["length"] / average_length
                )
                score += inverse_frequency * (
                    term_frequency * (1.2 + 1) / denominator
                )
                matched.append(term)
            ranked.append(
                {
                    "document_id": item["document_id"],
                    "matter_id": item["matter_id"],
                    "case_id": item["case_id"],
                    "title": item["title"],
                    "score": score,
                    "matched_terms": matched,
                    "snippet": _snippet(item["content"], query_terms),
                }
            )
        ranked.sort(key=lambda result: (-result["score"], result["document_id"]))
        return ranked[:limit]


__all__ = ["EcoLegalSearchIndexStore"]

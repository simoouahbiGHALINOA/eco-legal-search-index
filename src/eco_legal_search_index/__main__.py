"""Command-line tools for legal matter and document search."""

from __future__ import annotations

import argparse
import json
import sys

from . import EcoLegalSearchIndexStore


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Index and search legal matter documents.")
    parser.add_argument("--db", default="legal-search.sqlite3", help="SQLite database path")
    commands = parser.add_subparsers(dest="command")

    index = commands.add_parser("index", help="index or replace a document")
    index.add_argument("--document-id", required=True)
    index.add_argument("--matter-id", required=True)
    index.add_argument("--case-id")
    index.add_argument("--title", required=True)
    index.add_argument("--content", required=True)

    search = commands.add_parser("search", help="rank documents by relevance")
    search.add_argument("query")
    search.add_argument("--matter-id", help="restrict results to a matter")
    search.add_argument("--limit", type=int, default=10)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    store = EcoLegalSearchIndexStore(args.db)
    try:
        if args.command == "index":
            result = store.index_document(
                document_id=args.document_id,
                matter_id=args.matter_id,
                case_id=args.case_id,
                title=args.title,
                content=args.content,
            )
        else:
            result = store.search(args.query, matter_id=args.matter_id, limit=args.limit)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

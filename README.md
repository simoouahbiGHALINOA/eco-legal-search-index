# eco-legal-search-index

An offline-first Python search index for legal matter documents. It validates matter/case/document metadata, stores an inverted term index in SQLite, and ranks scoped search results with deterministic BM25 scoring and a title boost.

## Install

Python 3.11 or later is required.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Use the CLI

```powershell
python -m eco_legal_search_index --db matters.sqlite3 index `
  --document-id DOC-17 --matter-id MAT-2026-001 --case-id CASE-9 `
  --title "Motion to compel" `
  --content "The motion requests production of responsive records."
python -m eco_legal_search_index --db matters.sqlite3 search "motion production" `
  --matter-id MAT-2026-001 --limit 5
```

Re-indexing a document replaces its previous metadata and postings. Search returns a stable relevance ordering, matched terms, score, and content snippet; a matter filter restricts the corpus used to calculate ranking statistics.

## Python API

```python
from eco_legal_search_index import EcoLegalSearchIndexStore

index = EcoLegalSearchIndexStore("matters.sqlite3")
index.index_document(
    document_id="DOC-17",
    matter_id="MAT-2026-001",
    case_id="CASE-9",
    title="Motion to compel",
    content="The motion requests production of responsive records.",
)
results = index.search("motion production", matter_id="MAT-2026-001")
```

See [architecture](docs/architecture.md) and the [project page](https://simoouahbighalinoa.github.io/eco-legal-search-index/).

## Development

```powershell
python -m unittest discover -s tests -v
ruff check .
python -m compileall -q src tests
python -m pip wheel --no-deps --no-build-isolation . -w dist
python -m eco_legal_search_index --help
```

## Security and scope

This local component provides lexical retrieval, not legal advice, access control, encryption, or a complete document-management solution. Do not index confidential client files or sensitive personal information in an unsecured deployment. Authentication, authorization, retention policies, and production hosting are outside the project scope.

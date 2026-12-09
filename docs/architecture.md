# Architecture

## Data model

`documents` stores one current version per `document_id`, with validated `matter_id`, optional `case_id`, title, content, token length, and indexing time. Re-indexing is an upsert. `postings` stores a row per document/term with body and title term frequencies; foreign keys and indexes support document replacement and term lookup.

Identifiers use a bounded, conservative character set. Titles are non-empty and bounded, content is non-empty and limited to one million characters, and documents must contain searchable Unicode words. Search queries are bounded, require at least one term, and accept a validated matter filter and a result limit from 1 to 100.

## Retrieval and ranking

The index tokenizes Unicode alphanumeric words and case-folds them. Query terms locate candidates through the postings table. BM25 is calculated using the selected corpus (all documents, or only those in the requested matter); title term frequency is weighted twice as heavily as body frequency. The ranker returns matched terms and a content snippet, and ties are resolved by document identifier for reproducible results.

## Interfaces and operations

`EcoLegalSearchIndexStore` provides `index_document` and `search`. The CLI exposes them as `index` and `search`. The SQLite implementation and scoring require only the Python standard library. Ranking and snippets are lexical aids, not legal analysis or relevance guarantees.

## Trust boundaries

The index stores document text in plaintext SQLite. It has no authentication, authorization, encryption, or production hosting layer. Deployments must apply appropriate controls before processing confidential or personal information. The public project page contains no matter or document data.

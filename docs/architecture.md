# Architecture

The application separates three kinds of information: a reviewed analytical snapshot, a persistent evidence library and curated public context. That separation lets a user add a reference document without silently changing previously reviewed conclusions.

```mermaid
flowchart TD
  U["Uploaded documents"] --> E["Local extraction"]
  E --> I["SQLite evidence index"]
  I --> A["FastAPI service"]
  S["Reviewed snapshot JSON"] --> A
  P["Curated public context"] --> A
  A --> V["Analytical workspace"]
```

## Components

| Component | Responsibility |
| --- | --- |
| `app/main.py` | Serves the application, snapshot, public context, document APIs and upload jobs. |
| `app/documents.py` | Extracts supported files, records source locations, checks originals, manages jobs and searches SQLite FTS5. |
| `app/static/app.js` | Renders the analytical views and handles filters, search, document drilldown and uploads. |
| `app/static/charts.js` | Generates SVG and CSS charts directly from the current snapshot scope. |
| `app/static/ui.js` | Shared formatting, escaping, overlays, API calls and CSV export helpers. |
| `app/static/style.css` | Responsive layout, pastel palette, alert colors and print presentation. |
| `app/data/demo.json` | The public synthetic analytical fixture. |
| `app/data/public_context.json` | Dated public observations, citations and asset provenance. |
| `scripts/import_corpus.py` | Installs a separately reviewed snapshot and indexes a private source bundle. |
| `scripts/build_demo.py` | Rebuilds the synthetic fixture and six accompanying sample sources. |

The frontend uses native browser modules. Python serves it directly; there is no JavaScript compilation pipeline. The backend uses FastAPI, SQLite FTS5, PyMuPDF, openpyxl and python-docx.

## Analytical snapshot

`GET /api/snapshot` reads `snapshot.json` from the configured runtime directory when installed, otherwise the public fixture. The JSON contains metric definitions, dates, project mappings, invoice-version selections, workforce series, reviewed cases and source references.

The frontend selects precomputed project aggregates and applicable findings. It does not conduct a fresh audit when a filter changes. Monetary values retain dollar display fields and integer-cent fields in the supplied snapshot. A reviewed amount may describe exposure, a cost category or a selected source population; finding amounts are not summed into a savings estimate.

The import script can update reviewed document classifications without reclassifying unrelated user uploads. Explicit unresolved mappings remain unresolved even when the source folder has a project name.

## Evidence library

Uploaded originals are stored in the runtime directory. The importer can instead register originals in an external source bundle and leave them in place. The library records SHA-256 hashes, document metadata, source aliases and chunks with page, sheet or row locators.

Exact byte duplicates share an indexed document while retaining their source aliases. This is content deduplication; it does not decide whether two invoices represent the same economic obligation. Search uses local full-text retrieval, including direct source-ID lookup. It is not semantic retrieval or a generative model.

An uploaded file can retain multiple project-and-role associations. Filters match both values within one association. Reviewed classifications remain authoritative; uploading another copy cannot override an unresolved reviewed mapping. A canonical re-import can refresh its extraction when OCR or the extraction version changes while preserving source IDs and richer evidence against an older duplicate copy.

Findings distinguish source excerpts, source cells, derived calculations and review interpretations. An applicable portfolio finding retains its original amount under a project filter, with that scope stated next to the amount. Workforce counts use recorded labor IDs; they are not a resolved employee headcount.

Original downloads are resolved through registered source roots and checked against the recorded hash. If an original moves or changes, the API reports that condition instead of silently serving unrelated evidence. PDF previews open the original; other formats provide extracted text and original-file download.

## API surface

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Runtime status, library counts and explicit AI/SAP connection state. |
| `GET /api/snapshot` | Reviewed snapshot or synthetic fixture, with dataset and recalculation notices. |
| `GET /api/public-context` | Curated public facts and their sources. |
| `GET /api/documents` | Searchable document catalog with type, project and pagination parameters. |
| `GET /api/documents/{id}` | Extracted sections, optionally filtered by page, sheet, row or an exact text/DOCX locator. |
| `GET /api/documents/{id}/download` | Exact registered original. |
| `GET /api/documents/{id}/preview` | Inline original PDF. |
| `GET /api/search` | Ranked matching evidence passages. |
| `POST /api/ask` | Evidence retrieval presented with citations and explicit limits; no model call. |
| `POST /api/uploads` | Multipart files, document role and project; returns a background job ID. |
| `GET /api/jobs/{id}` | Persistent progress, indexed documents, duplicates and extraction errors. |

## Runtime boundary

This V0 runs as one Python process on a user's computer. Upload work runs in-process and is serialized by the document store. Jobs persist their status; a restart marks unfinished work as interrupted. A large shared deployment would need a separate worker system, authentication, authorization, tenant boundaries and operational monitoring.

Same-origin checks and archive validation protect specific local operations. They are not a replacement for user authentication. The launcher therefore uses loopback, and the documented Docker command also binds to loopback on the host.

Requests must use a loopback Host name; an arbitrary hostname cannot address the local pilot. Invalid installed snapshots produce an explicit unavailable state, rather than quietly showing fictional data. Missing public context produces an empty state.

There are no writebacks to SAP, approval actions, outbound messages or connected AI services. A later integration can supply a separately validated snapshot or new source files while keeping the existing analytical and evidence contracts explicit.

# Architecture

The application is a single-process local web application: FastAPI serves native browser modules and local APIs, and SQLite stores evidence and operational history. A reviewed analytical snapshot, uploaded evidence, provisional detections and human review decisions retain separate identities and meanings.

## Data and control flow

```mermaid
flowchart TD
  Files["Documents and exports"] --> Index["Extraction and evidence index"]
  Index --> Rules["Deterministic controls"]
  Index --> Intelligence["Scoped retrieval and optional model"]
  Intelligence --> Grounding["Citation and output validation"]
  Rules --> Cases["Provisional exceptions"]
  Grounding --> Cases
  Cases --> Review["Human review and local proposals"]
  Review --> History["Versioned audit history"]
```

The reviewed snapshot supplies established analytical views and existing reviewed cases. It is not rewritten by this pipeline. Curated public context has its own publication date, entity and site scope. A public filing does not silently become a contract rule or an internal PO balance.

## Implementation boundaries

| Component | Responsibility |
| --- | --- |
| `app/main.py` | Application lifecycle, local request checks, snapshot/public context, uploads, jobs and document routes. |
| `app/documents.py` | Extraction, SHA-256 identity, source roots/aliases, precise chunk locators, SQLite FTS5 and upload persistence. |
| `app/controls.py` | Conservative field extraction and six independent deterministic control families. No model calls. |
| `app/operations.py` | Dataset-scoped exceptions, document associations, control runs, local proposals and versioned review events. |
| `app/operational_routes.py` | Strict action, review and context request contracts plus audit exports. |
| `app/intelligence.py` | Retrieval, reviewed-answer lookup, optional synthesis, citation validation, local fallback and metadata-only run logs. |
| `app/intelligence_routes.py` | Chat, model status and document-review endpoints. |
| `app/llm/config.py` | Trusted process configuration and credential selection. |
| `app/llm/contracts.py` | Typed structured outputs and portable schema. |
| `app/llm/prompts.py` | Versioned instructions, separate from controls and transport. |
| `app/llm/providers.py` | OpenAI, Anthropic, Gemini, Azure and compatible wire adapters. |
| `app/relationships.py` | Explicit invoice-family and evidence relationships; shared CSV references require row overlap. |
| `app/connectors.py` | Enterprise connector interface and honest planned/unconnected implementations. |
| `app/static/app.js` | Analytical views, library, global scope/search, source drawers and navigation. |
| `app/static/workspace.js` | Exceptions, assistant, intake, local actions, audit activity and connection state. |
| `app/static/insights.js` / `investigations.js` | Executive assessment, cent-based period comparison and invoice-family investigation. |
| `app/static/ui.js` / `charts.js` | Escaping, formats, overlays, exports, SVG/CSS charts and calendar-aware display. |
| `scripts/import_corpus.py` | Private source-bundle validation/import and deliberate snapshot installation. |
| `scripts/export_presentation.py` / `app/static/presentation.js` | Self-contained read-only HTML export using the same interface, embedded read-API responses and source text. Mutations and network access are disabled. |

## Financial truth and deterministic controls

`GET /api/snapshot` selects the installed reviewed JSON or the public synthetic fixture. Invalid installed data fails explicitly; it does not quietly substitute fictional results. Project filters select reviewed aggregates rather than conducting a new audit.

Controls parse recognized structured records and explicitly labelled fields. Monetary calculations use decimal arithmetic and integer cents. A finding retains expected/observed values, relevant source locators, method, amount meaning and limitations. Missing scope, unresolved currency, unsupported formats and missing prerequisites are surfaced. Coverage distinguishes eligible records from unevaluated records.

Rate comparisons require applicable approved references with date, classification, rate bucket, currency and explicit source scope. User-entered catalog context is useful for navigation but cannot supply missing contractual authority. Original source integrity is checked before evidence is used.

Finding amounts are not summed as savings: different rules can describe overlapping populations. A numeric mismatch is a source-backed difference, not proof of payment, fraud or recoverability. A resolved review does not automatically become a verified saving.

## Evidence and conversational intelligence

The library retains originals, their content hashes and extracted chunks with PDF page, workbook sheet/row, CSV row or text/DOCX locators. Byte-identical documents share canonical content while preserving aliases and associations. That is file deduplication, separate from detecting a potential duplicate financial obligation.

The assistant searches the persistent collection, including reusable references, within the selected project plus shared evidence. It can answer from reviewed findings or show literal evidence without an LLM. Optional model synthesis uses bounded **retrieve → synthesize → validate** orchestration. It is one structured call, not a self-directed tool-using agent.

The model cannot invent source locations or execute application actions. Returned evidence IDs, exact quotes and numeric literals are checked against retrieved passages. Unsupported output falls back to local evidence; the UI identifies interpretations and insufficient support. This is a grounding safeguard, not semantic proof of a contractual conclusion. See [LLM implementation](llm.md).

All five provider adapters share the same service contract. New protocols belong at the adapter boundary. Configuration, prompts, schemas, orchestration and business rules remain distinct. No hidden provider switching occurs on failure.

## Exception and action lifecycle

Detections become provisional exceptions with stable fingerprints. Reanalysis does not duplicate identical findings or reset completed reviews. Reviewed snapshot cases are imported with their original interpretation and amount meaning. Source updates are recorded separately from human disposition.

Review events require an actor label, reason, valid transition and current record version. Assignment records an owner. Acknowledge/investigate/resolve/dismiss/archive/reopen update local review state and append immutable application events. SQLite triggers prevent updating or deleting audit events through ordinary database operations. This is not a cryptographic or administrator-proof audit ledger.

An action has one primary related exception, invoice or document. Proposed adjustments record an amount as a proposal. Document requests and disputes remain local drafts/records; approval requests remain pending authorization. The external execution endpoint fails explicitly. No SAP update, message, payment or approval is simulated.

Production writebacks belong behind authenticated identities, target-system permissions, approval policy, idempotency keys, reconciliation and durable outcome receipts. The current connector protocol creates the extension boundary without claiming those controls are implemented.

## Runtime persistence

| Store | Contents |
| --- | --- |
| `snapshot.json` | Separately reviewed financial and analytical model. |
| `documents.sqlite3` | Canonical documents, aliases, source roots, chunks, FTS index, jobs and metadata-only intelligence runs. |
| `operations.sqlite3` | Dataset-scoped exceptions, document contexts, analysis results, proposals and append-only review events. |
| `originals/` | Browser-uploaded originals. Imported originals can remain in an external registered bundle. |
| `staging/` | Temporary ingestion files. |

Upload indexing and analysis run in-process. Jobs retain indexing and analysis states separately; interrupted work is reported after restart. Review decisions and proposals survive restarts. Conversation text remains in the browser session; it is not a persistent enterprise chat archive.

## API groups

| API | Purpose |
| --- | --- |
| `/api/health`, `/api/capabilities`, `/api/connections` | Runtime, capability and verified/configured/planned integration state. |
| `/api/snapshot`, `/api/public-context` | Reviewed/synthetic analytics and independent public context. |
| `/api/documents`, `/api/documents/{id}` | Catalog, metadata, associations and exact extracted locations. |
| `/api/documents/{id}/preview`, `/download` | Hash-checked original PDF or original-file download. |
| `/api/uploads`, `/api/jobs`, `/api/jobs/{id}` | Multipart intake and persistent extraction/analysis progress. |
| `/api/search`, `/api/ask` | Local retrieval and backward-compatible evidence-only response. |
| `/api/chat`, `/api/intelligence/status`, `/api/intelligence/review/{id}` | Cited conversation, model state and bounded contextual review. |
| `/api/documents/{id}/analysis`, `/analyze` | Stored results and explicit reanalysis/model-review request. |
| `/api/document-context/{id}` | User-entered associations and their version history. |
| `/api/exceptions`, `/api/exceptions/{id}`, `/events`, `/export` | Exception querying, lifecycle and audit export. |
| `/api/actions`, `/api/actions/{id}`, `/execute`, `/api/activity` | Local proposals, their audit history and explicit blocked execution. |
| `/api/investigations/invoice/{id}`, `/api/documents/{id}/relationships` | Source-backed record drilldowns. |

## Production dependencies

The launcher binds to loopback. Host and origin checks prevent specific cross-site/local request abuses, but they are not user authentication or data-access authorization. A shared deployment needs identity, record-level permissions, approved storage/retention, secret management, backups and monitoring.

Larger ingestion needs a durable worker queue, automatic OCR where required, connector-specific incremental sync, entity resolution and contract applicability review. SAP/MyTrack/SharePoint are visible planned connectors; public site context is curated rather than monitored. Live provider credentials have not been tested by the synthetic transport suite.

The product demonstrates complete local review workflows while preserving explicit integration and authorization boundaries. Next implementation decisions are tied to the [FDE discovery questionnaire](fde-discovery.md).

# MP Capital Intelligence

A local contract and invoice management workspace for MP Materials. It combines reviewed financial analytics, an indexed document library, source-backed investigations, deterministic controls, a cited assistant and persistent exception review. The interface uses MP branding, a restrained pastel-blue palette and a compact executive assessment.

**This public repository starts with a fictional demonstration.** Its projects, supplier, personnel, invoices, amounts and findings are invented. A separately supplied private data pack installs the reviewed company snapshot and evidence collection. Private records remain in the local runtime, outside Git.

## Launch the application

Install **Python 3.10 or newer**, then:

```bash
git clone https://github.com/vaughnalec04-ui/mp-capital-intelligence.git
cd mp-capital-intelligence
./run.sh
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The launcher creates a Python environment, installs requirements on first launch or when they change, and starts the server. Keep that terminal open; use **Ctrl+C** to stop.

The full application uses HTML, CSS and native JavaScript modules served by Python. Uploads, model calls and persistent review decisions need the running backend. There is no frontend build step, Node runtime requirement, paid hosting requirement or API key required for the local demonstration. After dependencies and the evidence pack are installed, the core demonstration can run without internet access.

The V0 is a single-user local application. It binds to loopback and has no enterprise login. Reviewer names are descriptive labels, not authenticated identities. Use the local launch for the executive demonstration; a shared deployment requires authentication and authorization.

### Open a single-file HTML presentation

For a presentation without a running server, export the same interface and its captured evidence into a self-contained HTML file:

```bash
# Fictional public example, regardless of any private runtime configuration:
.venv/bin/python scripts/export_presentation.py

# Explicitly export an installed private reviewed dataset:
.venv/bin/python scripts/export_presentation.py --data-dir data
```

Open `local-artifacts/MP_Capital_Intelligence.html` in Chrome or Safari. It includes the dashboard, invoice investigations, stored exceptions, all indexed source text and offline search. Styles, scripts and assets are embedded. No server or network is required to view it.

The file is labelled **read-only presentation copy**. Uploads, new controls/model answers and saved actions are disabled. Original PDFs are available in the full application; the presentation preserves extracted evidence and locators. A private export contains company evidence and stays outside the public repository. Regenerate it when reviewed data or operational state changes. The exporter reads a backup of the runtime and does not change it.

## Implemented workflows

| Workspace | Working behavior |
| --- | --- |
| **Capital intelligence** | Executive assessment, reviewed cost and authorization metrics, project selection, coverage and source-backed conclusions. |
| **Cost & commitments** | Invoice register, selected/all-version views, credits, exports, invoice-family investigations and period comparisons with exact cent reconciliation. |
| **Workforce intelligence** | Recorded hours, labor IDs, role mix, calendar-aware coverage and explicitly qualified staffing observations. |
| **Exception workspace** | Filter by project, severity, method and status; inspect evidence; assign, acknowledge, investigate, resolve, dismiss, archive and reopen with reasons and version checks. |
| **Evidence assistant** | Ask about the available evidence. Answers link to indexed source locations; local retrieval and reviewed finding lookup work without a model. Optional structured model synthesis uses the same citation contract. |
| **Document intake** | Drag-and-drop multiple files or ZIPs, role and project selection, contractor/contract/PO/invoice associations, version links, processing progress and extraction/control errors. |
| **Reference library** | Search/filter documents, inspect metadata and association history, open exact passages and PDF originals, download originals, inspect analysis and related records. |
| **Actions & audit trail** | Record a review flag, document request draft, line dispute, adjustment proposal, contractor response, escalation or approval request. Preserve local history and inspect status. |
| **Data & model connections** | Distinguish local capability, configured model state and planned SAP/MyTrack/SharePoint connectors. No fabricated connection or writeback success. |
| **Analytical findings / Evidence explorer / Site intelligence** | Preserve the reviewed analytical cases, collection-wide full-text search and dated public context with source and site scope. |

Presentation mode hides navigation; the overview can also be printed. Source drawers support return navigation. Financial amounts retain their meaning: a discrepancy, referenced balance, proposed adjustment and realized saving are different quantities. Overlapping findings are not added together into a savings claim.

## Document ingestion and controls

Open **Document intake**, select files and provide the appropriate context. PDF, XLSX, CSV, DOCX, TXT/Markdown and ZIP are supported. The service preserves originals, indexes extractable text, detects byte-identical files and runs applicable deterministic controls. New scanned pages requiring OCR are visibly flagged.

The control families are invoice arithmetic, contractual rates, duplicate candidates, PO thresholds, labor hours and required documentation. They operate only when the required fields and scope are available. A control can be **flagged**, **passed for eligible records**, **partially evaluated** or **not evaluated**. Unsupported layouts and missing evidence are reported; they do not become compliance passes. See [Control inputs and limits](docs/controls.md).

**Uploads add evidence and provisional exceptions. They do not recalculate or replace the reviewed financial snapshot.** Catalog associations also do not establish contractual authority. Exact duplicates preserve existing nonempty context when a repeat upload supplies blank defaults. Clearing an association is an explicit context update.

An optional, explicitly requested model review can add suspected contextual findings. These require precise evidence and cannot supply a model-authored monetary impact or verified-savings figure.

## Local actions and external boundaries

Exception review and local action records persist in SQLite. Each review event records the actor label, reason, time and record version. Conflicting edits fail instead of silently overwriting another review. Exports contain the finding, evidence, financial meaning and review history.

Document requests and disputes are drafts/records. Approval requests remain **pending authorization**. No email is sent, no financial approval is granted, and no SAP posting occurs. External execution returns an explicit unavailable response. The connector interface is present for later authorized integration.

## Model independence

The implementation uses deterministic logic plus optional, bounded **retrieve → synthesize → validate** orchestration. It does not run an autonomous action loop. Arithmetic and workflow transitions remain application logic.

Provider adapters are implemented for **OpenAI, Anthropic, Gemini, Azure OpenAI and OpenAI-compatible APIs**. Prompts, schemas, provider configuration and transport are separate from business controls. Changing provider configuration does not require rewriting the UI or the financial logic.

Model assistance is disabled by default. An unavailable model, invalid structured output or failed citation check falls back to local evidence. The UI distinguishes configuration from a verified successful call. Adapter protocols are tested with fake transports; a live deployment still needs its own credential and model compatibility check.

See [Model configuration and grounding](docs/llm.md). Company documents are sent to a model only when an operator explicitly enables a provider and invokes a model-backed operation.

## Install the private reviewed data pack

Run the launcher once, then stop it. Extract the private pack into a stable folder outside the repository. From the repository directory:

```bash
.venv/bin/python scripts/import_corpus.py \
  --analysis-dir "/absolute/path/to/private-pack/analysis" \
  --snapshot "/absolute/path/to/private-pack/snapshot.json"
./run.sh
```

Use the actual extracted paths in the pack. The importer verifies supplied source hashes, installs the reviewed snapshot and source classifications, and removes the public sample-source entries from the index. Unrelated uploads remain intact. **Keep the extracted original-source folder in place** because indexed originals are referenced there.

The root `data/` directory is ignored by Git and excluded from the Docker build context. Reviewed and demonstration operational records have separate dataset scopes. See [Data and import guide](docs/data.md) for custom storage, package layout and backups.

## Configuration

| Setting | Purpose | Default |
| --- | --- | --- |
| `MP_DATA_DIR` | Snapshot, document index, operations database and uploaded originals | Repository `data/` |
| `MP_PORT` | Local launcher port | `8000` |
| `MP_PYTHON` | Launcher Python executable | `python3` |
| `MP_LLM_PROVIDER` | Explicit model provider selection | `disabled` |
| `MP_LLM_MODEL` | Provider model ID or Azure deployment name | Unset |
| `MP_LLM_API_KEY` | Server-side model credential | Unset |
| `MP_LLM_BASE_URL` | Approved alternate endpoint / Azure API base | Provider-specific |

Export settings before launch. `.env.example` documents options; the launcher does not automatically load `.env`. An import into a custom runtime requires the same `--data-dir` used by `MP_DATA_DIR`.

### Optional local Docker run

```bash
docker build -t mp-capital-intelligence .
docker run --rm --name mp-capital-intelligence \
  -p 127.0.0.1:8000:8000 \
  -v mp-capital-data:/var/lib/mp-capital-intelligence \
  mp-capital-intelligence
```

This runs the same demo as a non-root container user and retains runtime state in a named volume. The Python launch is the simplest option for the private pack.

## Verification

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
node --test tests/*.mjs
```

Node 20+ is needed only for frontend development tests. Tests cover financial arithmetic, rate applicability, source integrity, citation grounding, model fallback, upload/deduplication, exception transitions, audit history, action boundaries and UI behavior. Provider tests use synthetic evidence and fake transports.

The GitHub **Browser audit** workflow launches Chromium against an isolated synthetic dataset. It exercises all twelve views at desktop, laptop and mobile widths, plus evidence navigation, upload-generated exceptions, review transitions, persistent local proposals, searches, exports, printing and meaningful-text readability. Screenshots and results are retained in the `synthetic-browser-audit` artifact. It never uses the private pack.

To run that gate in a development environment:

```bash
npm install --no-save --package-lock=false playwright@1.62.1
npx playwright install --with-deps chromium
node scripts/browser_audit.mjs
```

## Demonstration and production path

- [Executive demonstration guide](docs/executive-demo.md): launch, rehearsal, walkthrough and capability labels.
- [Architecture](docs/architecture.md): modules, data boundaries, APIs and extension points.
- [FDE discovery questionnaire](docs/fde-discovery.md): prioritized operational questions and the decisions each answer informs.
- [Control inputs and limits](docs/controls.md): accepted structures, prerequisites and safe interpretation.
- [Public sources and assets](docs/sources.md): dated public context and image provenance.

The working local pilot does not include live enterprise connectors, authenticated roles, automatic OCR, payment reconciliation, governed contract approval or authorized writebacks. Public intelligence is curated and dated, not continuously monitored. Those boundaries are exposed in the product rather than represented by simulated success.

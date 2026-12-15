# MP Capital Intelligence

An analytical V0 for understanding capital-project costs, workforce patterns and the evidence behind them. It brings an executive briefing, invoice register, source-linked findings and public site context into one light-blue workspace, with the MP Materials logo and official Independence facility photography.

**This public repository starts with a fictional demonstration.** Its projects, supplier, people, invoices, amounts and findings are invented. A separately supplied private data pack can replace the demo with a reviewed company snapshot and its source collection. Private records belong in the local runtime, not in Git.

## Run locally

Install **Python 3.10 or newer**, then:

```bash
git clone https://github.com/vaughnalec04-ui/mp-capital-intelligence.git
cd mp-capital-intelligence
./run.sh
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The launcher creates `.venv`, installs the Python requirements on the first run or when they change, and starts the application. Stop it with **Ctrl+C**. There is no frontend build step, Node runtime requirement or API key to configure.

The V0 is a local application without user authentication. The launcher binds to your computer's loopback address. A shared deployment needs authentication and appropriate access controls before company data is loaded.

## What is included

| View | What it helps explain |
| --- | --- |
| **Overview** | The cost picture, recorded authorization, source coverage and the findings that deserve attention. Project selection changes the analytical scope. |
| **Analytical findings** | Source conflicts, evidence gaps, analytical signals and explained charges, with the associated amount, supporting passage and limits of each conclusion. |
| **Cost & commitments** | Cost composition, timing, workflow states, invoice versions and credits. Referenced amounts are kept separate from payment status and savings. |
| **Workforce intelligence** | Recorded hours, active people, role mix, working-week coverage and holiday observations, with missing attendance and output evidence identified. |
| **Site intelligence** | Curated public filings, manufacturing plans and incentive agreements, retaining the published date, source, entity and site scope. |
| **Reference library** | Persistent invoices, agreements and reusable support, with indexed text and access to the original document. |
| **Evidence explorer** | Local full-text retrieval across the collection, with PDF page and workbook sheet/row pointers. |

The interface includes project and classification filters, invoice-version selection, finding and invoice CSV exports, a printable briefing, global search, document upload and source drilldown. The emphasis is analysis and inspection; there is no invoice approval or payment workflow.

## Add documents

1. Open **Reference library → Add documents**.
2. Select an invoice, reusable reference or supporting-evidence role, and a project scope.
3. Drop in the files or a ZIP package, then choose **Index documents**.

The ingestion service accepts PDF, XLSX, CSV, DOCX, TXT/Markdown and ZIP. It retains source files, indexes extractable text and recognizes exact duplicate contents. XLSX extraction includes hidden sheets. New scanned PDFs are flagged when OCR is required; the upload service does not perform automatic OCR.

**Uploads extend the searchable evidence library. They do not recalculate the reviewed financial snapshot or create new reviewed findings.** The snapshot, growing library and public context each have a separate basis. Evidence explorer retrieves source passages; it does not call a language model or fabricate a financial answer.

## Install the private reviewed data pack

Run the launcher once to create the Python environment, then stop the server. Extract the private pack into a stable folder outside the repository. From the repository directory, run:

```bash
.venv/bin/python scripts/import_corpus.py \
  --analysis-dir "/absolute/path/to/private-pack/analysis" \
  --snapshot "/absolute/path/to/private-pack/snapshot.json"
./run.sh
```

Use the extracted folder paths shown in the pack's instructions. The importer installs the reviewed snapshot in `data/snapshot.json`, builds the local evidence index and removes the repository's synthetic samples from that index. Other user uploads remain intact. It verifies supplied source hashes and applies the reviewed project classifications.

**Keep the extracted source folder available.** Imported originals remain there so source previews and downloads can refer back to the exact files. They are not copied into Git. The root `data/` directory is ignored by Git and excluded from the Docker build context. See [Data and import guide](docs/data.md) for custom storage locations, package layout and evidence limits.

## Optional local Docker run

```bash
docker build -t mp-capital-intelligence .
docker run --rm --name mp-capital-intelligence \
  -p 127.0.0.1:8000:8000 \
  -v mp-capital-data:/var/lib/mp-capital-intelligence \
  mp-capital-intelligence
```

This starts the same synthetic demo and preserves uploaded documents in a named Docker volume. The image runs as a non-root user. The container listens internally on `0.0.0.0`; the command exposes it only on the host's loopback address. For the private evidence pack, the local Python instructions above provide the simplest setup.

## Configuration

| Setting | Applies to | Default |
| --- | --- | --- |
| `MP_DATA_DIR` | Backend runtime storage | Repository `data/` directory |
| `MP_PORT` | `run.sh` listening port | `8000` |
| `MP_PYTHON` | `run.sh` Python executable | `python3` |

Export settings in the shell before starting. `.env.example` is a reference; the launcher does not automatically load an `.env` file. When importing to a custom data directory, pass that same location using the importer's `--data-dir` argument.

## Validation and development

Python handles the backend tests. Node 20 or newer is useful for the dependency-free frontend checks, but is not needed to run the application.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
node --test tests/*.mjs
```

The tests cover persistent indexing, source integrity, hidden-sheet extraction, source location queries, deduplication, archive handling, snapshot separation and calendar-aware chart behavior. GitHub Actions also checks JavaScript and launcher syntax.

The **Browser audit** workflow runs the application in Chromium against an isolated synthetic dataset. It checks the seven views at desktop, laptop and mobile widths; evidence navigation; uploads; search; exports; printing; and the readability of important qualifications. Screenshots and a results report are retained as the `synthetic-browser-audit` Actions artifact. Private data is never used by this workflow.

To run the same browser audit in a development environment:

```bash
npm install --no-save --package-lock=false playwright@1.62.1
npx playwright install --with-deps chromium
node scripts/browser_audit.mjs
```

This command creates its own temporary demo database and local server. The regular application still requires only Python.

The public fixture is reproducible with `python scripts/build_demo.py`. That generator uses invented constants and validates its own totals and evidence quotations; it does not read a private corpus.

## V0 boundaries

There is no live SAP or SharePoint connection, external AI model, automatic payment reconciliation, production authentication or hosted deployment in this repository. Public intelligence is a curated, dated set of observations rather than a live monitoring feed. Raw badge history, override decisions and accepted output must be supplied before corresponding attendance or productivity checks can be supported.

For implementation details, see [Architecture](docs/architecture.md). Public-source references and image credits are documented in [Sources and assets](docs/sources.md).

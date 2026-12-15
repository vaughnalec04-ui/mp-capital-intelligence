# Executive demonstration guide

## Choose the presentation format

**For immediate viewing:** open the supplied `MP_Capital_Intelligence.html` file in Chrome or Safari. It is a self-contained, read-only presentation copy with the same interface, captured analytics, invoice investigations, stored findings, indexed source text and offline search. It does not require Python or a server. A clearly visible banner identifies this mode; uploads, new control runs, assistant/model requests and saved actions are disabled. Original PDFs remain available in the full application.

To regenerate a copy after installing the full application:

```bash
.venv/bin/python scripts/export_presentation.py --data-dir data
```

The output is `local-artifacts/MP_Capital_Intelligence.html`. Omit `--data-dir` to produce a purely synthetic presentation instead. Exporting an actual runtime reads a temporary database backup and retains all indexed source sections without changing the running dataset. The generated file contains private evidence when a private runtime is selected; it is excluded from Git.

**For the complete operational demonstration:** use the running application below. This is the format that supports uploading a document, producing new findings and saving review actions.

Present the full application in Chrome, Safari or another modern browser at `http://127.0.0.1:8000`. Python serves both the interface and API; keep its terminal running. No cloud infrastructure or frontend build is required. The address works on the same computer as the server; a separate ChatGPT/cloud browser cannot be assumed to share that localhost.

Use the separately reviewed private pack for the MP discussion. A fresh public checkout displays conspicuously labelled synthetic data. Do not describe the fictional dataset as MP results. The public and reviewed datasets keep separate operational histories.

## Launch and rehearse

1. Clone the repository or update an existing clean checkout with `git pull --ff-only`.
2. Run `./run.sh` from the repository folder. The first run installs Python dependencies; complete it before entering the meeting.
3. If the private pack is not installed, stop the server and follow the import instructions in the [README](../README.md#install-the-private-reviewed-data-pack). Keep the extracted evidence folder in its stable location.
4. Restart `./run.sh` and open `http://127.0.0.1:8000`.
5. Confirm the dataset label, reviewed date, transaction cutoff and expected source coverage. Open a known invoice and one linked source to verify the originals remain available.
6. Use a desktop-sized browser window. **Present** in the top bar hides navigation and can be toggled off for the walkthrough. Browser print produces the executive briefing.

No model key is needed for the core demonstration. Leave `MP_LLM_PROVIDER=disabled` unless an approved provider has already been configured and exercised with the intended data. In disabled mode, the assistant still retrieves precise evidence and selects applicable reviewed findings; it does not claim generative reasoning.

After requirements and the evidence pack are installed, the core demonstration works offline. Public-source website links and optional model calls need network access. Stop the application with **Ctrl+C**.

## Suggested eight-minute walkthrough

| Step | What to show | What it establishes |
| --- | --- | --- |
| 1. Executive assessment | Lead with a material source conflict, a supported explanation and the largest evidence gap. Open one finding. | The conclusions retain their evidence, scope and limits. Referenced amounts are not summed into savings. |
| 2. Project and cost drilldown | Change project scope, inspect period comparison, open an invoice and choose **Investigate related records**. | Recorded changes reconcile; versions and credits remain distinct; a common identifier does not establish duplicate payment. |
| 3. Source evidence | Open a cited page, sheet/row or text passage, then return to the originating investigation. | The reviewer can verify the underlying source rather than relying on an unexplained conclusion. |
| 4. Evidence assistant | Ask a question grounded in an installed case, such as “Which evidence supports the rate difference?” | The assistant spans reusable references and invoice support, identifies its response mode and links every substantive claim to evidence. |
| 5. Exception review | Select an open case, assign an owner, record an investigation note and inspect the audit trail. | Review decisions are real persistent local records with reasons and version checks. |
| 6. Proposed action | Create an adjustment proposal or approval request from the case. | The platform captures operational intent while making the authorization and external-execution boundary explicit. |
| 7. Document intake | In the **synthetic demo only**, upload the supplied demonstration file and inspect its control results. | Ingestion, field extraction, provisional detection and source references are working software. |
| 8. Connections and next step | Open **Data & model connections** and identify which authoritative feed would unlock the next control. | The path to production is concrete, with no simulated SAP or SharePoint success. |

For a real company investigation, use factual reviewer notes. Rehearse state-changing demonstrations in a separate synthetic runtime, not by resolving a real case solely to show a button.

## Reproducible ingestion demonstration

Use a fresh synthetic runtime if you want a repeatable demonstration without altering the reviewed workspace:

```bash
MP_DATA_DIR="$PWD/local-artifacts/synthetic-demo" MP_PORT=8001 MP_LLM_PROVIDER=disabled ./run.sh
```

Open `http://127.0.0.1:8001`. The `local-artifacts/` directory is ignored by Git.

1. Open **Document intake** and select [`samples/Upload_demo_invoice.txt`](../samples/Upload_demo_invoice.txt).
2. Choose **Invoice**, project **Alder**, and a descriptive reviewer label. Optional contractor context is **Example EPC**.
3. Start processing. Expand the completed job and choose **Inspect analysis**.
4. The stated USD subtotal is **100.00**, with zero stated tax/freight/credits. The invoice total is **110.00**. The arithmetic rule creates a **10.00 signed discrepancy**, with exact line citations and a suspected determination.
5. Inspect the remaining controls. Missing rate, attendance, PO-history and required-support evidence prevents evaluation; those categories do not show a compliance pass.
6. Open the generated exception, assign it, record an investigation and export the finding. A proposal to reduce the charge by **10.00** remains a draft; it is neither posted nor counted as realized savings.

The upload does not change the synthetic overview totals. A repeat upload of identical bytes deduplicates the file and does not create a second identical exception. A changed invoice file creates a distinct document; its version relationship must be explicitly recorded.

## Capability labels to use in the meeting

| Classification | Capabilities |
| --- | --- |
| **Operational locally** | Reviewed analytics; original-file inspection; search; uploads; supported deterministic checks; provisional exceptions; cited local assistant responses; review transitions; proposals; persistent audit history; exports. |
| **Implemented, needs approved configuration** | Optional model synthesis and contextual candidate generation through OpenAI, Anthropic, Gemini, Azure or compatible adapters. Protocol tests are not a live credential/deployment certification. |
| **Illustrative data** | The public synthetic fixture and deliberately incorrect sample invoice. Their workflows execute, but the records are fictional. |
| **Planned / unavailable** | Live SAP/MyTrack/SharePoint synchronization, authenticated roles, automatic OCR for new scans, governed approval, payment reconciliation and external writebacks. |

## If something is unavailable

- **Source unavailable:** confirm the registered evidence folder is still in place. A missing original is not replaced with invented text.
- **No assistant support:** refine the question using terms from the documents or a reviewed finding. An insufficient-evidence response is a valid outcome.
- **Control not evaluated:** inspect its prerequisites and extraction warnings. Unsupported input should remain visible rather than silently treated as compliant.
- **Provider failure:** the assistant falls back to indexed evidence. The model status shows the last attempt separately from configuration.
- **Port already in use:** use `MP_PORT=8001 ./run.sh` and open the matching URL.

Follow the [FDE discovery questionnaire](fde-discovery.md) to turn the demonstration into a short operational working session: settle source authority, governing contract versions, exception owners, approval rights and financial outcome definitions before adding external actions.

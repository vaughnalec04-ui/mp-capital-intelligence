# Deterministic invoice controls

The six control families below run locally without an LLM. Upload processing evaluates supported source fields and creates cited, **suspected** exceptions for investigation. It does not change the reviewed portfolio snapshot, establish contractual liability, approve an invoice, or post to SAP.

Open a document's analysis to inspect extracted fields, control coverage and related exceptions. The API equivalents are `GET /api/documents/{id}/analysis` and `POST /api/documents/{id}/analyze`; model-assisted review is optional and off unless explicitly requested with `run_llm: true`.

## Supported evidence

| Input | What the controls can read |
| --- | --- |
| CSV and XLSX exports | Recognized column headers followed by invoice or rate rows. XLSX uses indexed cached cell values; formulas are not executed. Each invoice row needs an invoice number. Explicit line rows remain visible even when an amount is missing. |
| Indexed text, including extracted PDF/DOCX text | Explicit `Label: value` fields for one invoice. Repeated conflicting labels are excluded. Arbitrary visual invoice tables are not reconstructed by these rules. |
| Other indexed documents | Available for evidence search and inspection; financial checks remain unevaluated when a supported structure is absent. |

Use explicit fields such as `Invoice Number`, `Supplier`, `Purchase Order`, `Contract`, `Currency`, `Invoice Total`, `Subtotal`, `Tax`, `Freight` and `Credits`. Line exports may add `Line Number`, `Hours`, `Quantity`, `Rate`, `Amount`, `Role`, `Rate Type`, `Work Date` and `Approved Hours`. Dates used for rate applicability must be `YYYY-MM-DD`.

The source catalog's contractor, contract, PO and version associations support navigation. They do not supply missing financial values or prove that a contractual rate applies. Blank fields, unsupported layouts and pending OCR are evidence gaps. Supplied OCR remains a transcription that requires comparison with the original.

## Implemented checks and prerequisites

| Family | Evaluated comparison | Prerequisites and limits |
| --- | --- | --- |
| Invoice arithmetic | Supplied line amounts against stated subtotal; subtotal or complete supplied line amounts plus tax/freight minus credits against invoice total; quantity × rate against each line amount. | Requires the corresponding explicit values. Credits are treated as a reduction; credit notes retain their signed treatment. Different `Hours` and `Quantity` values make the line basis ambiguous, so the extension and hourly-rate comparison are skipped. Differences of one cent or less are tolerated. A matching subtotal does not bypass reconciliation to supplied lines. |
| Contractual rates | Applied rate against one eligible reference; hours × rate difference when hours are available. | Requires role, applied rate, explicit straight-time or overtime bucket, service date/period, and exactly one approved, effective reference with source-established contract/PO scope and matching currency. Multiple eligible references are ambiguous. Per-hour differences must exceed `0.011` to flag. |
| Duplicate invoice identity | Supplier, invoice number, PO or contract, and revision/credit identity across distinct previously analyzed sources. | Equal amounts alone are insufficient. Related revisions and credit notes require review rather than a duplicate-payment conclusion. A pass means no matching identity in the currently analyzed local comparison population; accounts payable is not connected. |
| PO limit | Source-reported cumulative charges against the same document's stated PO limit. | Requires a PO identity, limit and cumulative charges, or prior charges plus the current invoice total. A difference above one cent is flagged. An authoritative dated SAP balance is still needed to establish the actual remaining commitment. |
| Labor hours | Recorded hours against explicitly stated approved hours on the same structured line. | Both values are required. Recorded hours exceeding approval by more than `0.01` are flagged. Attendance, lunch overrides, staffing suitability and productivity are not inferred. No monetary impact is calculated by this check. |
| Required documentation | Explicit required-support declaration against explicit supplied-support declaration. | Both declarations are required. Comma-, semicolon- or pipe-separated names are compared. A missing declaration is unevaluated; a declared missing document is an evidence gap. The check does not independently certify attachment presence or contractual applicability. |

### Rate-reference authority

Upload a CSV/XLSX as a reference with columns for `Role`, `Straight Time Rate` (or another recognized contractual-rate header), `Effective From`, `Effective To`, `Approval Status`, `Currency`, and source-recorded `Contract` and/or `PO`. Include `Supplier` where supplied and `Overtime Rate` for overtime comparisons. The reference's effective dates must cover the complete invoiced service period; conflicting supplied supplier/contract/PO identities disqualify it.

An `Approved` value is a source statement, not authenticated approval. Reviewers must still verify the governing agreement and authorization. Reference originals are checked before reuse, including cached references; missing or changed originals are excluded with a limitation.

## Read coverage before interpreting a result

Each family reports counts of comparisons **evaluated** and **not evaluated**, plus reasons and source locations. Counts are comparisons, not a percentage of invoice value.

- **Passed:** the evaluated comparisons did not flag a difference and that family has no recorded skipped comparisons.
- **Partial:** some comparisons passed but others could not be evaluated.
- **Flagged:** at least one discrepancy was identified; skipped comparisons may also remain.
- **Not evaluated:** the prerequisites were not established.

The document analysis is `limited` when controls are unevaluated or extraction/reference/model limitations remain. It is `failed` when the source original cannot be verified. Neither `passed` nor `complete` certifies an invoice for payment or establishes that every original line was extracted.

Processing is bounded to 50,000 structured rows and 2,500 indexed sections per document. Automatic rate lookup considers up to 50 eligible references among the first 500 catalog entries. Reaching a boundary produces a limitation; unchecked evidence does not become a pass.

## Financial meaning and persistence

Calculations use decimal arithmetic and integer cents with half-up rounding. Invalid financial values, non-finite numbers, and contradictory signs such as `(-20)` are rejected. Calculated exception `amount_cents` is populated only when the source explicitly identifies USD. Other or unstated currencies may retain numeric expected/observed comparisons, but no USD impact or currency conversion is implied.

Signed differences, PO overruns and duplicate identities describe different populations and may overlap. **Do not add their values or present them as verified savings, paid losses or recoverable amounts.** Source evidence, entitlement, payment and recovery still require review. Model-generated candidates never acquire an amount from the model.

Unchanged reruns reuse exception fingerprints within the active dataset, preserving ownership and review history instead of creating duplicate alerts. A changed comparison can create a new exception; old investigations require explicit review and are not automatically resolved. Changes to an imported reviewed finding under the same finding ID update its source interpretation with a versioned audit event; changed unresolved evidence can reopen a closed case. Investigation resolution does not imply external financial approval.

## Reproducible fictional example

Save the following as `fictional-labelled-invoice.txt` and upload it as an invoice. For the exact comparison counts below, use a library with no previously analyzed matching invoice identity, and run deterministic analysis without model review. This example contains no real company data.

```text
Invoice Number: SYNTH-INV-001
Supplier: Fictional Engineering Co.
Purchase Order: SYNTH-PO-001
Contract: SYNTH-AGR-001
Currency: USD
Invoice Date: 2026-06-15
Period Start: 2026-06-01
Period End: 2026-06-07
Subtotal: 1000.00
Tax: 80.00
Freight: 0.00
Credits: 50.00
Invoice Total: 1040.00
PO Limit: 5000.00
Committed Before: 4000.00
Required Documents: timesheet; receipts
Provided Documents: timesheet
```

| Family | Exact result | Evaluated / not evaluated |
| --- | --- | --- |
| Arithmetic | Flagged: expected `1,030.00`; observed `1,040.00`; signed difference `1,000` cents (USD 10.00). | 1 / 0 |
| Rates | Not evaluated: no structured labor lines or applicable rate evidence. | 0 / 1 |
| Duplicate identity | Passed: no previously analyzed matching identity. | 1 / 0 |
| PO limit | Flagged: reported cumulative `5,040.00` exceeds `5,000.00`; difference `4,000` cents (USD 40.00). | 1 / 0 |
| Labor hours | Not evaluated: no comparable recorded/approved hours. | 0 / 1 |
| Documentation | Flagged: `receipts` absent from the supplied-support declaration; financial impact unset. | 1 / 0 |

The document returns `status: limited`, creates **three suspected exceptions**, and reports `snapshot_updated: false`. Evidence points to the corresponding text lines, including lines 9–13 for the arithmetic inputs and lines 16–17 for support declarations. Re-running unchanged analysis creates **zero additional exceptions**. The USD 10 and USD 40 differences are separate observations, not USD 50 of savings.

Implementation: [`app/controls.py`](../app/controls.py), [`app/operations.py`](../app/operations.py). Regression coverage: [`tests/test_controls.py`](../tests/test_controls.py), [`tests/test_operations.py`](../tests/test_operations.py). Optional model behavior is documented in [`llm.md`](llm.md).

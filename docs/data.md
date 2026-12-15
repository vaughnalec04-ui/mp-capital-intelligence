# Data and import guide

## Separate data responsibilities

| Data set | Location | Update behavior |
| --- | --- | --- |
| Public demonstration | `app/data/demo.json` and `samples/` | Generated from fictional constants; loaded when no reviewed snapshot is installed. |
| Reviewed analytics | Runtime `snapshot.json` | Installed explicitly from a separately reviewed data pack. |
| Evidence library | Runtime SQLite database and registered originals | Extended when users upload or import documents. |
| Operational workspace | Runtime `operations.sqlite3` | Dataset-scoped provisional detections, review decisions, proposals and audit history. |

Public site context is stored independently in `app/data/public_context.json`. Its company, site and reporting-period scopes do not automatically map to internal purchase orders or project labels.

An upload does not establish an invoice's validity, contractual authority, payment status, physical attendance or productivity. It makes the evidence searchable and evaluates supported deterministic controls, with provisional exceptions and explicit coverage limits. New reviewed analytics still require extraction, relationship mapping and validation followed by deliberate snapshot installation. Document associations supplied in the intake form are catalog context, not proof of contract applicability.

## Local storage

By default the runtime directory is the repository's root `data/` folder:

| Path | Contents |
| --- | --- |
| `data/snapshot.json` | Optional reviewed analytical snapshot. |
| `data/documents.sqlite3` | Metadata, aliases, source roots, extracted chunks, full-text index and upload-job state. |
| `data/operations.sqlite3` | Exceptions, document contexts/version links, analysis results, proposed actions and immutable application events, scoped by dataset. |
| `data/originals/` | Originals retained from browser/API uploads. |
| `data/staging/` | Temporary upload-processing files. |

The root `data/` path is ignored by Git. The Docker context allowlist excludes runtime data and environment files. Public application fixtures are deliberately under `app/data/`, a different path.

To use a private location outside the repository:

```bash
export MP_DATA_DIR="/absolute/path/to/private-runtime"
.venv/bin/python scripts/import_corpus.py \
  --data-dir "$MP_DATA_DIR" \
  --analysis-dir "/absolute/path/to/private-pack/analysis" \
  --snapshot "/absolute/path/to/private-pack/snapshot.json"
./run.sh
```

The backend reads `MP_DATA_DIR`. The import CLI uses `--data-dir`; set both to the same location. Keep a copy of the original evidence bundle and reviewed snapshot. For a complete runtime backup, stop the server before copying the runtime directory, and retain any separately registered source folders.

## Private bundle import

The importer's `--analysis-dir` expects:

| Entry | Requirement |
| --- | --- |
| `manifest.json` | A list of source entries, or an object with a `files` list. Each entry needs a stable `id`/`source_id` and a path under `source/`. |
| `source/` | Original evidence files, preserving the manifest's archive or relative paths. |
| `text/{source_id}.json` | Optional previously extracted PDF page records. |
| `text/{source_id}.ocr.json` | Optional supplied OCR page records. |

A separately supplied `snapshot.json` contains the reviewed analytical model and document classifications. The application expects the schema illustrated in the public demo; the importer does not turn arbitrary JSON into valid metrics.

The importer prefers paths within the current bundle over stale absolute paths from a previous computer. When a SHA-256 is present in the manifest, it must match the original. The script prints a summary and exits unsuccessfully if any source could not be imported. Review that result before presenting the collection as complete.

Source paths, hashes and snapshot structure are checked before import. A failed extraction does not activate the new reviewed snapshot or remove the demo collection. Successfully indexed evidence may remain available for a retry, but the previous analytical snapshot remains in place. Snapshot validation checks the presentation contract; a separate numerical and evidentiary review is still required.

Imported originals stay in the evidence bundle. Keep that folder in its chosen location after indexing. Browser uploads are copied into runtime `originals/` instead. Reimporting an unchanged collection recognizes matching contents and source aliases.

To install or update only a reviewed snapshot and its catalog classifications:

```bash
.venv/bin/python scripts/import_corpus.py \
  --snapshot "/absolute/path/to/reviewed-snapshot.json"
```

A snapshot without its originals can display analytical results, but source drilldown will be unavailable for documents that have not been indexed. Installing a private snapshot removes the repository's sample-source entries from the index; it does not remove unrelated user uploads.

## Extraction behavior

| Format | Indexed evidence | Material limit |
| --- | --- | --- |
| PDF | Native text with page numbers; supplied OCR can be included during corpus import. | New image-only pages are flagged for OCR rather than treated as complete searchable text. |
| XLSX | All sheets, including hidden sheets; row pointers and cell content. | Spreadsheet formulas are not executed. Formula results can depend on the source file's saved values. |
| CSV | Rows with locators and detected delimiter. | Controls recognize documented field names; unsupported business layouts remain unevaluated. |
| DOCX | Paragraphs and tables. | Extracted text does not reproduce the original layout. |
| TXT / Markdown | Text sections. | Formatting is treated as source text. |
| ZIP | Supported files, including supported nested packages. | Unsafe paths, symlinks, encrypted members and excessive expansion are rejected. |

The upload API permits up to **150 MiB combined** and 200 direct files in a request. ZIP packages have additional limits on expanded size, depth and member count. Parser limits fail explicitly rather than claiming that a truncated workbook or PDF was fully indexed. Errors and extraction warnings appear in the job result and document metadata.

Search results and extracted tables should be checked against the original when layout, signatures, scans or multi-column text affect interpretation. A source pointer is a traceable reference, not an assertion that every element of the source has been visually certified.

Unicode text exports with UTF-16 or UTF-32 byte-order marks are supported, alongside UTF-8 and the documented legacy text fallback. Damaged or unidentifiable NUL-filled text fails explicitly. Workbook extraction checks the observed cells rather than trusting a potentially incorrect saved worksheet dimension. Text-line and DOCX paragraph/table locators preserve the particular passage returned by search.

When no passage matches all query terms, evidence search can broaden to individual-term matches. The interface labels that broader result. Searchable text, OCR warnings, document authority and the validity of an analytical conclusion remain separate concepts.

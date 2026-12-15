#!/usr/bin/env python3
"""Install a separately supplied private source corpus and reviewed snapshot.

Usage:
  python scripts/import_corpus.py --analysis-dir /path/to/analysis --snapshot /path/to/snapshot.json

The source originals stay in place. Keep that directory available for previews.
The manifest must contain source IDs and paths inside analysis/source. Content
and the database belong in ignored local data/, never in a public repository.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.documents import DocumentError, DocumentStore, ID_PATTERN, is_within, load_snapshot, sha256_file  # noqa: E402


def read_records(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, dict):
        value = value.get("pages", value.get("files", []))
    if not isinstance(value, list):
        raise DocumentError(f"Expected a list of records in {path.name}.")
    return value


def read_ocr_records(text_directory: Path, identifier: str) -> list[dict]:
    """Read aggregate and per-page review OCR without repeating a page.

    Aggregate records take precedence when both sources contain usable text.
    A successful page supplement may fill an empty aggregate record. OCR stays
    explicitly supplemental; the extractor also retains the native PDF layer.
    """
    records = read_records(text_directory / f"{identifier}.ocr.json")
    for page_file in sorted(text_directory.glob(f"{identifier}_p*.ocr.json")):
        page_record = json.loads(page_file.read_text(encoding="utf-8"))
        if not isinstance(page_record, dict):
            raise DocumentError(f"Expected a page record in {page_file.name}.")
        records.append(page_record)
    by_page = {}
    for record in records:
        if record.get("error") or not str(record.get("text", "")).strip():
            continue
        try:
            page = int(record["page"])
        except (KeyError, ValueError, TypeError) as exc:
            raise DocumentError("OCR evidence is missing a valid page number.") from exc
        if page < 1:
            raise DocumentError("OCR page numbers must be positive.")
        by_page.setdefault(page, {**record, "page": page})
    return [by_page[page] for page in sorted(by_page)]


def relink_missing_original(store: DocumentStore, identifier: str, candidate: Path) -> bool:
    """Repair an original's location after a bundle move, preserving its identity.

    Only a missing registered file can be rebound. The replacement must be in a
    registered source root and match the indexed byte size and SHA-256. Existing
    paths, including changed originals, are left for explicit source review.
    """
    resolved = candidate.resolve(strict=True)
    with store.write_lock, store.connect() as conn:
        current = conn.execute("SELECT source_path,sha256,bytes FROM documents WHERE id=?",
                               (identifier,)).fetchone()
        if current is None:
            raise DocumentError("Document to relocate was not found.")
        try:
            Path(current["source_path"]).stat()
        except FileNotFoundError:
            roots = [Path(row[0]) for row in conn.execute("SELECT path FROM source_roots")]
            if not resolved.is_file() or not any(is_within(resolved, root) for root in roots):
                raise DocumentError("Relocated original is outside registered source directories.")
            if resolved.stat().st_size != current["bytes"] or sha256_file(resolved) != current["sha256"]:
                raise DocumentError("Relocated original does not match the indexed source hash.")
            conn.execute("UPDATE documents SET source_path=? WHERE id=?", (str(resolved), identifier))
            return True
        return False


def infer_role(relative: str) -> str:
    parts = [part.lower() for part in Path(relative).parts]
    if any("invoice" in part for part in parts[:-1]):
        return "invoice"
    if any(any(word in part for word in ("agreement", "contract", "rate", "rule", "reference")) for part in parts[:-1]):
        return "reference"
    return "supporting"


def infer_project(relative: str) -> str:
    parts = Path(relative).parts
    for index, part in enumerate(parts[:-1]):
        if part.lower() in {"invoice", "invoices", "projects"} and index + 2 < len(parts):
            return parts[index + 1]
    return "Shared reference"


def find_source(analysis: Path, entry: dict) -> Path:
    root = (analysis / "source").resolve(strict=True)
    # A copied evidence bundle may still contain the original machine's absolute paths.
    # Prefer paths in the current bundle, preserving the exact archive directory layout.
    candidates = []
    if entry.get("archive_path"):
        candidates.append(root / entry["archive_path"])
    if entry.get("relative_path"):
        relative = Path(entry["relative_path"])
        candidates.append(root / relative)
        candidates.extend(child / relative for child in root.iterdir() if child.is_dir())
    if entry.get("path"):
        path = Path(entry["path"])
        candidates.append(path if path.is_absolute() else root / path)
    for candidate in candidates:
        resolved = candidate.resolve()
        if not is_within(resolved, root):
            continue
        if resolved.is_file():
            return resolved
    raise DocumentError("Source is missing or outside the analysis/source directory.")


def remove_demo_index(store: DocumentStore) -> None:
    """Prevent sample sources from being mixed into an imported private collection.

    Only the repository's registered samples directory identifies demo documents.
    User uploads and an existing private collection are left intact.
    """
    sample_root = (ROOT / "samples").resolve()
    with store.write_lock, store.connect() as conn:
        ids = [row["id"] for row in conn.execute("SELECT id,source_path FROM documents")
               if is_within(Path(row["source_path"]).resolve(), sample_root)]
        for identifier in ids:
            conn.execute("DELETE FROM upload_scopes WHERE document_id=?", (identifier,))
            conn.execute("DELETE FROM chunks_fts WHERE rowid IN (SELECT id FROM chunks WHERE document_id=?)", (identifier,))
            conn.execute("DELETE FROM chunks WHERE document_id=?", (identifier,))
            conn.execute("DELETE FROM aliases WHERE document_id=?", (identifier,))
            conn.execute("DELETE FROM documents WHERE id=?", (identifier,))


def install_snapshot(source: Path, data_dir: Path) -> None:
    value = load_snapshot(source, expected_mode="actual")
    target = data_dir / "snapshot.json"
    temp = target.with_name("snapshot." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, target)


def import_corpus(analysis_dir: Path | None, data_dir: Path, snapshot: Path | None = None) -> dict:
    store = DocumentStore(data_dir)
    result = {"imported": 0, "duplicates": 0, "metadata_updated": 0, "originals_relinked": 0,
              "extractions_refreshed": 0,
              "errors": [], "snapshot_installed": False}
    # Validate before changing the existing local collection.
    entries = []
    if analysis_dir:
        analysis_dir = analysis_dir.resolve(strict=True)
        manifest = analysis_dir / "manifest.json"
        if not manifest.is_file():
            raise DocumentError("The analysis directory must contain manifest.json.")
        entries = read_records(manifest)
        store.register_source_root(analysis_dir / "source")
    classification_snapshot = snapshot or (store.data_dir / "snapshot.json")
    reviewed_by_id = {}
    if classification_snapshot.is_file():
        candidate = load_snapshot(classification_snapshot, expected_mode="actual")
        for entry in candidate.get("documents", []):
            identifier = entry.get("source_id") or entry.get("id")
            if identifier:
                reviewed_by_id[identifier] = entry
    elif snapshot:
        raise DocumentError("The reviewed snapshot file was not found.")
    # Check the whole manifest before replacing the current demo/review. A typo,
    # missing original, changed hash or bad extraction record must not silently
    # activate a full reviewed dashboard over an incomplete evidence collection.
    prepared, identifiers = [], set()
    for entry in entries:
        identifier = (entry.get("id") or entry.get("source_id")) if isinstance(entry, dict) else None
        try:
            if not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier):
                raise DocumentError("Manifest entry is missing a valid source ID.")
            if identifier in identifiers:
                raise DocumentError("The manifest repeats a source ID; each record must have a unique identifier.")
            identifiers.add(identifier)
            path = find_source(analysis_dir, entry)
            digest = sha256_file(path)
            if entry.get("sha256") and digest != entry["sha256"]:
                raise DocumentError("Source hash differs from the manifest; pre-extracted evidence may be stale.")
            current = store.get_document(identifier)
            if current and current["sha256"] != digest:
                raise DocumentError("Source ID already refers to different content; use a new source ID.")
            native = read_records(analysis_dir / "text" / f"{identifier}.json") if path.suffix.lower() == ".pdf" else None
            ocr = read_ocr_records(analysis_dir / "text", identifier) if path.suffix.lower() == ".pdf" else None
            prepared.append((entry, identifier, path, native, ocr))
        except (DocumentError, OSError, ValueError, TypeError, KeyError) as exc:
            result["errors"].append({"source_id": identifier, "error": str(exc)})
    if result["errors"]:
        result["notice"] = "Manifest validation failed. The existing source collection and analytical snapshot were retained."
        result["collection"] = store.stats()
        return result

    pending_classifications = {}
    for index, (entry, identifier, path, native, ocr) in enumerate(prepared, 1):
        try:
            relative = entry.get("relative_path") or path.name
            reviewed = reviewed_by_id.get(identifier)
            kind = ((reviewed or {}).get("category") or entry.get("kind") or infer_role(relative))
            project = ((reviewed or {}).get("project") or entry.get("project") or infer_project(relative))
            output = store.add_document(path, filename=path.name, source_id=identifier,
                                        relative_path=relative, kind=kind, project=project, copy_original=False,
                                        preextracted=native, ocr_pages=ocr)
            if output["duplicate"] and relink_missing_original(store, output["document"]["id"], path):
                result["originals_relinked"] += 1
            if output.get("extraction_refreshed"):
                result["extractions_refreshed"] += 1
            # An alias may share content with an earlier source. The canonical source's
            # reviewed labels take precedence over another duplicate's folder labels.
            canonical_reviewed = reviewed_by_id.get(output["document"]["id"]) or reviewed
            if canonical_reviewed:
                pending_classifications.setdefault(output["document"]["id"], {
                    "kind": canonical_reviewed.get("category") or kind,
                    "project": canonical_reviewed.get("project") or project,
                    "reviewed": canonical_reviewed,
                })
            result["duplicates" if output["duplicate"] else "imported"] += 1
            print(f"[{index}/{len(entries)}] {identifier}: {'deduplicated' if output['duplicate'] else 'indexed'}", flush=True)
        except Exception as exc:
            result["errors"].append({"source_id": identifier, "error": str(exc)})
            print(f"[{index}/{len(entries)}] {identifier}: ERROR {exc}", file=sys.stderr, flush=True)
    if result["errors"]:
        result["notice"] = "Some source files could not be indexed. The previous analytical snapshot and demo sources were retained; successfully indexed evidence remains available for retry."
    elif analysis_dir or snapshot:
        remove_demo_index(store)
        for identifier, classification in pending_classifications.items():
            if store.update_classification(identifier, **classification):
                result["metadata_updated"] += 1
    if snapshot and not result["errors"]:
        install_snapshot(snapshot, store.data_dir)
        result["snapshot_installed"] = True
        # --snapshot alone also updates existing labels without requiring another
        # extraction pass or reclassifying user uploads that have no reviewed record.
        for identifier, reviewed in reviewed_by_id.items():
            current = store.get_document(identifier)
            if current is None or identifier != current["id"]:
                continue
            if store.update_classification(identifier, kind=reviewed.get("category") or current["kind"],
                                           project=reviewed.get("project") or current["project"], reviewed=reviewed):
                result["metadata_updated"] += 1
    result["collection"] = store.stats()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("analysis_directory", nargs="?", type=Path)
    parser.add_argument("--analysis-dir", type=Path)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--snapshot", type=Path, help="Install this separately reviewed private JSON snapshot.")
    args = parser.parse_args(argv)
    analysis = args.analysis_dir or args.analysis_directory
    if not analysis and not args.snapshot:
        parser.error("Provide --analysis-dir and/or --snapshot.")
    try:
        result = import_corpus(analysis, args.data_dir, args.snapshot)
    except (OSError, ValueError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

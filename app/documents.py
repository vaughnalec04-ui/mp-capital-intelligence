"""Persistent, local-only document indexing with explicit extraction limits.

This module retrieves evidence. It does not audit invoices, call an AI service,
execute spreadsheet formulas, or alter the separately reviewed snapshot.
"""
from __future__ import annotations

import csv
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import threading
from datetime import date, datetime, timezone
from typing import Any, Iterator
import uuid
import zipfile

MAX_UPLOAD_BYTES = 150 * 1024 * 1024
MAX_EXPANDED_BYTES = 768 * 1024 * 1024
MAX_ARCHIVE_FILES = 2500
MAX_ARCHIVE_DEPTH = 4
MAX_RATIO = 250
MAX_DOCUMENT_CHARACTERS = 160_000_000
MAX_WORKBOOK_CELLS = 12_000_000
MAX_ROWS = 250_000
MAX_COLUMNS = 1024
MAX_PDF_PAGES = 2500
CHUNK_CHARACTERS = 10_000
SUPPORTED = {".pdf", ".xlsx", ".csv", ".txt", ".md", ".docx"}
ROLES = {"invoice", "reference", "supporting"}
KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did",
    "do", "does", "for", "from", "has", "have", "how", "i", "in", "is", "it",
    "me", "my", "of", "on", "or", "our", "please", "show", "tell", "that",
    "the", "their", "there", "these", "this", "to", "us", "was", "we", "were",
    "what", "when", "where", "which", "who", "why", "will", "with", "would",
}


class DocumentError(ValueError):
    """A document cannot be safely or completely indexed."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe_display_name(name: str) -> str:
    """An upload's name is display metadata, never a destination path."""
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:240] or "unnamed"


def is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_member(info: zipfile.ZipInfo) -> PurePosixPath:
    name = info.filename.replace("\\", "/")
    p = PurePosixPath(name)
    if (
        not name or "\x00" in info.orig_filename or p.is_absolute()
        or any(part == ".." for part in p.parts)
        or re.match(r"^[A-Za-z]:", name)
        or name.startswith("//")
    ):
        raise DocumentError("Archive contains an unsafe member path.")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
        raise DocumentError("Archive symlinks and special files are not permitted.")
    if info.flag_bits & 1:
        raise DocumentError("Encrypted archive entries cannot be indexed.")
    if info.file_size > MAX_EXPANDED_BYTES:
        raise DocumentError("Archive member exceeds the expanded-size limit.")
    if info.file_size > 2 * 1024 * 1024 and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
        raise DocumentError("Archive entry exceeds the compression-ratio limit.")
    return p


def inspect_office_package(path: Path) -> None:
    """Bound XML decompression before openpyxl/python-docx parse an OOXML ZIP."""
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ARCHIVE_FILES:
                raise DocumentError("Office document has too many package entries.")
            total = 0
            for info in infos:
                _safe_member(info)
                total += info.file_size
                if total > MAX_EXPANDED_BYTES:
                    raise DocumentError("Office document exceeds the expanded-size limit.")
    except zipfile.BadZipFile as exc:
        raise DocumentError("The Office document is not a valid OOXML package.") from exc


def _text_chunks(text: str, **base: Any) -> list[dict[str, Any]]:
    result = []
    text = text.replace("\x00", "")
    if not text.strip():
        return result
    for start in range(0, len(text), CHUNK_CHARACTERS):
        result.append({**base, "text": text[start:start + CHUNK_CHARACTERS]})
    return result


def _cell_text(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None:
        return ""
    return str(value).replace("\x00", "")


def extract_document(path: Path, filename: str, preextracted: list[dict] | None = None,
                     ocr_pages: list[dict] | None = None) -> dict[str, Any]:
    """Read every supported page/sheet; raise on limits instead of silent truncation."""
    extension = Path(filename).suffix.lower()
    chunks: list[dict] = []
    warnings: list[str] = []
    metadata: dict[str, Any] = {}
    page_count = 0
    if extension == ".pdf":
        import fitz
        try:
            pdf = fitz.open(path)
        except Exception as exc:
            raise DocumentError("The PDF could not be opened.") from exc
        with pdf:
            if pdf.needs_pass:
                raise DocumentError("Password-protected PDF requires an unlocked copy.")
            page_count = len(pdf)
            if page_count > MAX_PDF_PAGES:
                raise DocumentError(f"PDF exceeds {MAX_PDF_PAGES} pages.")
            supplied = {int(p["page"]): p for p in preextracted or [] if "page" in p}
            ocr = {int(p["page"]): p for p in ocr_pages or [] if "page" in p}
            low_pages, ocr_used, page_metadata = [], [], []
            for number, page in enumerate(pdf, 1):
                text = str(supplied.get(number, {}).get("text", page.get_text("text")))
                method = "provided_native_text" if number in supplied else "native_pdf_text"
                native_characters = len(text.strip())
                if native_characters < 80:
                    low_pages.append(number)
                page_info: dict[str, Any] = {"page": number, "native_characters": native_characters,
                                             "ocr_required": native_characters < 80}
                if number in ocr and str(ocr[number].get("text", "")).strip():
                    # Keep the native layer as well: prior OCR must not erase valid text.
                    text += "\n\n[Previously supplied OCR transcription; verify against original]\n" + str(ocr[number]["text"])
                    method = "native_plus_supplied_ocr"
                    ocr_used.append(number)
                    page_info["ocr_supplied"] = True
                    for key in ("word_confidence_mean", "character_weighted_confidence"):
                        if key in ocr[number]:
                            page_info[key] = ocr[number][key]
                    page_info["ocr_required"] = False
                    page_info["visual_verification_required"] = True
                page_metadata.append(page_info)
                chunks.extend(_text_chunks(text, page=number, locator=f"Page {number}", extraction_method=method))
            missing_ocr = [p for p in low_pages if p not in ocr_used]
            metadata.update({"pages": page_metadata, "ocr_required_pages": missing_ocr,
                             "supplied_ocr_pages": ocr_used, "low_native_text_pages": low_pages})
            if missing_ocr:
                warnings.append(f"{len(missing_ocr)} page(s) contain scant native text. OCR or visual review is required; images are not searchable.")
            if ocr_used:
                warnings.append("Imported OCR is a transcription, not verified invoice data. Check financial values against the original page.")
    elif extension == ".xlsx":
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter
        inspect_office_package(path)
        try:
            wb = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        except Exception as exc:
            raise DocumentError("The workbook could not be read.") from exc
        sheets = []
        cell_count = 0
        char_count = 0
        try:
            for sheet in wb.worksheets:
                if (sheet.max_row or 0) > MAX_ROWS or (sheet.max_column or 0) > MAX_COLUMNS:
                    raise DocumentError(f"Sheet '{sheet.title}' exceeds the row/column safety limit.")
                buffer, start_row, last_row, buffer_chars, nonempty = [], None, None, 0, 0
                observed_rows, observed_columns = 0, 0
                for row_num, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    observed_rows = row_num
                    observed_columns = max(observed_columns, len(row))
                    cell_count += len(row)
                    if row_num > MAX_ROWS or len(row) > MAX_COLUMNS or cell_count > MAX_WORKBOOK_CELLS:
                        raise DocumentError("Workbook exceeds the cell-count safety limit; no partial index was saved.")
                    populated = [(get_column_letter(i), _cell_text(value)) for i, value in enumerate(row, 1)
                                 if value is not None and str(value) != ""]
                    if not populated:
                        continue
                    nonempty += 1
                    line = f"Row {row_num}: " + " | ".join(f"{col}={value}" for col, value in populated)
                    char_count += len(line)
                    if char_count > MAX_DOCUMENT_CHARACTERS:
                        raise DocumentError("Workbook text exceeds the indexing limit; no partial index was saved.")
                    if buffer and (buffer_chars + len(line) > CHUNK_CHARACTERS or len(buffer) >= 25):
                        chunks.append({"sheet": sheet.title, "row_start": start_row, "row_end": last_row,
                                       "locator": f"{sheet.title} · rows {start_row}–{last_row}",
                                       "text": "\n".join(buffer), "extraction_method": "workbook_cached_values"})
                        buffer, start_row, buffer_chars = [], None, 0
                    start_row = start_row if start_row is not None else row_num
                    last_row = row_num
                    buffer.append(line)
                    buffer_chars += len(line)
                if buffer:
                    chunks.append({"sheet": sheet.title, "row_start": start_row, "row_end": last_row,
                                   "locator": f"{sheet.title} · rows {start_row}–{last_row}",
                                   "text": "\n".join(buffer), "extraction_method": "workbook_cached_values"})
                sheets.append({"name": sheet.title, "state": sheet.sheet_state,
                               "rows": observed_rows, "columns": observed_columns,
                               "nonempty_rows": nonempty})
        finally:
            wb.close()
        metadata["sheets"] = sheets
        metadata["cells_visited"] = cell_count
        warnings.append("All worksheets, including hidden sheets, were indexed using stored cell values. Formulas were not recalculated; uncached formula values may be absent.")
    elif extension in {".txt", ".md", ".csv"}:
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
            encoding = "utf-8"
        except UnicodeDecodeError:
            # Windows-1252 is common in financial-system exports; record the fallback.
            text = data.decode("cp1252", errors="replace")
            encoding = "cp1252"
            warnings.append("Text was decoded using Windows-1252; verify unusual characters.")
        if len(text) > MAX_DOCUMENT_CHARACTERS:
            raise DocumentError("Text file exceeds the indexing limit.")
        metadata["encoding"] = encoding
        if extension == ".csv":
            buffer, first, last, count = [], 1, 0, 0
            try:
                dialect = csv.Sniffer().sniff(text[:32768], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            for number, row in enumerate(csv.reader(io.StringIO(text), dialect), 1):
                if number > MAX_ROWS or len(row) > MAX_COLUMNS:
                    raise DocumentError("CSV exceeds the row/column safety limit.")
                line = f"Row {number}: " + " | ".join(f"C{i}={v}" for i, v in enumerate(row, 1) if v)
                if buffer and (len(buffer) >= 25 or count + len(line) > CHUNK_CHARACTERS):
                    chunks.append({"row_start": first, "row_end": last, "text": "\n".join(buffer),
                                   "locator": f"Rows {first}–{last}", "extraction_method": "csv_text"})
                    buffer, first, count = [], number, 0
                buffer.append(line)
                count += len(line)
                last = number
            if buffer:
                chunks.append({"row_start": first, "row_end": last, "text": "\n".join(buffer),
                               "locator": f"Rows {first}–{last}", "extraction_method": "csv_text"})
        else:
            buffer, first, count = [], 1, 0
            last = 0
            for number, line in enumerate(text.splitlines(), 1):
                if buffer and count + len(line) > CHUNK_CHARACTERS:
                    chunks.append({"text": "\n".join(buffer), "locator": f"Lines {first}–{number - 1}",
                                   "extraction_method": "plain_text"})
                    buffer, first, count = [], number, 0
                buffer.append(line)
                count += len(line) + 1
                last = number
            if buffer:
                chunks.append({"text": "\n".join(buffer), "locator": f"Lines {first}–{last}",
                               "extraction_method": "plain_text"})
    elif extension == ".docx":
        from docx import Document
        inspect_office_package(path)
        doc = Document(path)
        for i, paragraph in enumerate(doc.paragraphs, 1):
            chunks.extend(_text_chunks(paragraph.text, locator=f"Paragraph {i}", extraction_method="docx_text"))
        for table_number, table in enumerate(doc.tables, 1):
            for row_number, row in enumerate(table.rows, 1):
                line = " | ".join(cell.text for cell in row.cells)
                chunks.extend(_text_chunks(line, locator=f"Table {table_number} · row {row_number}",
                                           row_start=row_number, row_end=row_number, extraction_method="docx_table"))
        warnings.append("DOCX evidence uses paragraph and table locators. Pagination, text in drawings, and embedded objects are not extracted.")
    else:
        raise DocumentError(f"Unsupported document type: {extension or 'none'}.")
    if sum(len(c["text"]) for c in chunks) > MAX_DOCUMENT_CHARACTERS:
        raise DocumentError("Document exceeds the text indexing limit; no partial index was saved.")
    if not chunks:
        warnings.append("No searchable text was extracted. Review the original document.")
    status = "ocr_required" if metadata.get("ocr_required_pages") else "indexed"
    if not chunks:
        status = "no_searchable_text"
    return {"chunks": chunks, "pages": page_count, "metadata": metadata,
            "warnings": warnings, "status": status}


class DocumentStore:
    """SQLite database and original files for a single local pilot instance."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.originals = self.data_dir / "originals"
        self.staging = self.data_dir / "staging"
        self.originals.mkdir(exist_ok=True)
        self.staging.mkdir(exist_ok=True)
        self.db_path = self.data_dir / "documents.sqlite3"
        self.write_lock = threading.RLock()
        self.processing_lock = threading.Lock()
        self._initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=60)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=60000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, filename TEXT NOT NULL,
                    relative_path TEXT NOT NULL, kind TEXT NOT NULL, project TEXT NOT NULL,
                    format TEXT NOT NULL, sha256 TEXT UNIQUE NOT NULL, source_path TEXT NOT NULL,
                    bytes INTEGER NOT NULL, pages INTEGER NOT NULL, chunks INTEGER NOT NULL,
                    status TEXT NOT NULL, warnings TEXT NOT NULL, metadata TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS aliases (
                    source_id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    filename TEXT NOT NULL, relative_path TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    page INTEGER, sheet TEXT, row_start INTEGER, row_end INTEGER,
                    locator TEXT NOT NULL, text TEXT NOT NULL, extraction_method TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document_id, page);
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    text, context, tokenize='unicode61 remove_diacritics 2'
                );
                CREATE TABLE IF NOT EXISTS source_roots (path TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, payload TEXT NOT NULL
                );
            """)
        self.register_source_root(self.originals)

    def register_source_root(self, root: Path) -> None:
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise DocumentError("The source root must be a directory.")
        with self.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO source_roots(path) VALUES (?)", (str(root),))

    def _allowed_source(self, path: Path) -> Path:
        resolved = path.resolve(strict=True)
        with self.connect() as conn:
            roots = [Path(r[0]) for r in conn.execute("SELECT path FROM source_roots")]
        if not resolved.is_file() or not any(is_within(resolved, root) for root in roots):
            raise PermissionError("Document path is outside registered source directories.")
        return resolved

    def stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            return {"documents": conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
                    "sources": conn.execute("SELECT COUNT(*) FROM aliases").fetchone()[0],
                    "chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
                    "collection_mode": "indexed_evidence", "reruns_reviewed_snapshot": False}

    def _document_dict(self, row: sqlite3.Row, aliases: list[dict] | None = None) -> dict[str, Any]:
        value = dict(row)
        value.pop("source_path", None)
        value["warnings"] = json.loads(value["warnings"])
        value["metadata"] = json.loads(value["metadata"])
        reviewed = value["metadata"].get("reviewed_classification", {})
        for field in ("project_name", "applicability", "document_type", "review_status"):
            if field in reviewed:
                value[field] = reviewed[field]
        value["aliases"] = aliases or []
        value["download_url"] = f"/api/documents/{value['id']}/download"
        value["preview_url"] = f"/api/documents/{value['id']}/preview" if value["format"] == "pdf" else None
        return value

    def get_document(self, identifier: str) -> dict[str, Any] | None:
        if not ID_PATTERN.fullmatch(identifier):
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT d.* FROM documents d JOIN aliases a ON a.document_id=d.id WHERE a.source_id=?", (identifier,)).fetchone()
            if row is None:
                row = conn.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if row is None:
                return None
            aliases = [dict(r) for r in conn.execute("SELECT source_id,filename,relative_path FROM aliases WHERE document_id=? ORDER BY source_id", (row["id"],))]
            result = self._document_dict(row, aliases)
            result["requested_id"] = identifier
            return result

    def source_path(self, identifier: str) -> tuple[Path, dict]:
        doc = self.get_document(identifier)
        if doc is None:
            raise FileNotFoundError("Document not found.")
        with self.connect() as conn:
            path = conn.execute("SELECT source_path FROM documents WHERE id=?", (doc["id"],)).fetchone()[0]
        original = self._allowed_source(Path(path))
        if original.stat().st_size != doc["bytes"] or sha256_file(original) != doc["sha256"]:
            raise DocumentError("The original file changed after indexing. Re-import the current version with a new source ID before relying on its evidence.")
        return original, doc

    def list_documents(self, q: str = "", kind: str = "", project: str = "",
                       limit: int = 200, offset: int = 0) -> dict[str, Any]:
        where, params = [], []
        if kind:
            where.append("d.kind=?")
            params.append(kind)
        if project:
            where.append("d.project=?")
            params.append(project)
        if q.strip():
            # The library filter covers names, source IDs, and actual evidence text.
            # Select distinct documents without a ranked-chunk cap: a large workbook
            # must not crowd all other files out of a library filter.
            tokens = [t for t in re.findall(r"[\w]+", q[:1000]) if t.lower() not in STOPWORDS][:24]
            ids = []
            if tokens:
                terms = ['"' + t.replace('"', '""') + '"' for t in tokens]
                with self.connect() as conn:
                    query = "SELECT DISTINCT c.document_id FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid WHERE chunks_fts MATCH ?"
                    ids = [r[0] for r in conn.execute(query, (" AND ".join(terms),))]
                    if not ids and len(terms) > 1:
                        ids = [r[0] for r in conn.execute(query, (" OR ".join(terms),))]
            direct = self.get_document(q.strip())
            if direct:
                ids.append(direct["id"])
            ids = list(set(ids))
            metadata_pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            clause = "(d.filename LIKE ? ESCAPE '\\' OR d.source_id LIKE ? ESCAPE '\\' OR d.relative_path LIKE ? ESCAPE '\\'"
            params.extend([metadata_pattern] * 3)
            if ids:
                clause += " OR d.id IN (" + ",".join("?" for _ in ids) + ")"
                params.extend(ids)
            where.append(clause + ")")
        sql_where = " WHERE " + " AND ".join(where) if where else ""
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM documents d" + sql_where, params).fetchone()[0]
            rows = conn.execute("SELECT d.* FROM documents d" + sql_where + " ORDER BY d.source_id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
            result = []
            for row in rows:
                aliases = [dict(r) for r in conn.execute("SELECT source_id,filename,relative_path FROM aliases WHERE document_id=? ORDER BY source_id", (row["id"],))]
                result.append(self._document_dict(row, aliases))
        return {"documents": result, "total": total, "limit": limit, "offset": offset,
                "collection": self.stats()}

    def document_chunks(self, identifier: str, page: int | None = None, sheet: str | None = None,
                        row: int | None = None, limit: int = 500, offset: int = 0) -> dict[str, Any] | None:
        doc = self.get_document(identifier)
        if doc is None:
            return None
        where, params = ["document_id=?"], [doc["id"]]
        if page is not None:
            where.append("page=?")
            params.append(page)
        if sheet:
            where.append("sheet=?")
            params.append(sheet)
        if row is not None:
            where.append("row_start<=? AND row_end>=?")
            params.extend([row, row])
        with self.connect() as conn:
            clause = " AND ".join(where)
            count = conn.execute("SELECT COUNT(*) FROM chunks WHERE " + clause, params).fetchone()[0]
            rows = conn.execute("SELECT * FROM chunks WHERE " + clause + " ORDER BY id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
        return {"document": doc, "chunks": [dict(r) for r in rows], "requested_page": page,
                "requested_sheet": sheet, "requested_row": row, "total_chunks": count,
                "limit": limit, "offset": offset, "has_more": offset + len(rows) < count,
                "evidence_available": count > 0,
                "notice": None if count else "No searchable text is indexed at this locator. Open the original to inspect the page or sheet; a scanned page may require OCR."}

    def add_document(self, path: Path, filename: str | None = None, *, kind: str = "supporting",
                     project: str = "", source_id: str | None = None, relative_path: str | None = None,
                     copy_original: bool = True, preextracted: list[dict] | None = None,
                     ocr_pages: list[dict] | None = None) -> dict[str, Any]:
        if not KIND_PATTERN.fullmatch(kind):
            raise DocumentError("Invalid document category.")
        if source_id and not ID_PATTERN.fullmatch(source_id):
            raise DocumentError("Source ID must contain only letters, digits, periods, underscores, or hyphens.")
        filename = safe_display_name(filename or path.name)
        if Path(filename).suffix.lower() not in SUPPORTED:
            raise DocumentError("Unsupported document type.")
        if path.stat().st_size > MAX_UPLOAD_BYTES:
            raise DocumentError("Document exceeds the 150 MB limit.")
        digest = sha256_file(path)
        requested_id = source_id or "D" + digest[:24]
        relative_path = relative_path or filename
        with self.write_lock:
            duplicate_id = None
            with self.connect() as conn:
                conflict = conn.execute("SELECT d.sha256 FROM aliases a JOIN documents d ON d.id=a.document_id WHERE a.source_id=?", (requested_id,)).fetchone()
                if conflict and conflict[0] != digest:
                    raise DocumentError("Source ID already refers to different content; use a new source ID.")
                existing = conn.execute("SELECT id FROM documents WHERE sha256=?", (digest,)).fetchone()
                if existing:
                    conn.execute("INSERT OR IGNORE INTO aliases(source_id,document_id,filename,relative_path) VALUES (?,?,?,?)", (requested_id, existing[0], filename, relative_path))
                    duplicate_id = existing[0]
            if duplicate_id:
                return {"document": self.get_document(duplicate_id), "duplicate": True, "source_id": requested_id}
            extraction = extract_document(path, filename, preextracted, ocr_pages)
            if copy_original:
                destination = self.originals / (digest + Path(filename).suffix.lower())
                if not destination.exists():
                    temp_destination = destination.with_name(destination.name + ".tmp-" + uuid.uuid4().hex)
                    shutil.copyfile(path, temp_destination)
                    os.replace(temp_destination, destination)
                stored_path = self._allowed_source(destination)
            else:
                stored_path = self._allowed_source(path)
            with self.connect() as conn:
                conn.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    requested_id, requested_id, filename, relative_path, kind, project[:200],
                    Path(filename).suffix.lower().lstrip("."), digest, str(stored_path), path.stat().st_size,
                    extraction["pages"], len(extraction["chunks"]), extraction["status"],
                    json.dumps(extraction["warnings"]), json.dumps(extraction["metadata"]), utc_now()))
                conn.execute("INSERT INTO aliases VALUES (?,?,?,?)", (requested_id, requested_id, filename, relative_path))
                context = " ".join([requested_id, filename, relative_path, project, kind])
                for chunk in extraction["chunks"]:
                    cursor = conn.execute("INSERT INTO chunks(document_id,page,sheet,row_start,row_end,locator,text,extraction_method) VALUES (?,?,?,?,?,?,?,?)", (
                        requested_id, chunk.get("page"), chunk.get("sheet"), chunk.get("row_start"), chunk.get("row_end"),
                        chunk["locator"], chunk["text"], chunk.get("extraction_method", "provided_text")))
                    conn.execute("INSERT INTO chunks_fts(rowid,text,context) VALUES (?,?,?)", (cursor.lastrowid, chunk["text"], context + " " + str(chunk.get("sheet", ""))))
        return {"document": self.get_document(requested_id), "duplicate": False, "source_id": requested_id}

    def update_classification(self, identifier: str, *, kind: str, project: str,
                              reviewed: dict | None = None) -> bool:
        """Update catalog labels from reviewed metadata without touching source content.

        Explicit unresolved project values are preserved. Folder inference must never
        override a supplied review decision. Upload form roles are validated separately.
        """
        if not KIND_PATTERN.fullmatch(kind) or len(project) > 200:
            raise DocumentError("Invalid catalog classification.")
        document = self.get_document(identifier)
        if document is None:
            raise DocumentError("Document to classify was not found.")
        metadata = dict(document["metadata"])
        if reviewed is not None:
            metadata["reviewed_classification"] = {
                key: reviewed[key] for key in ("project_name", "applicability", "document_type", "review_status")
                if key in reviewed
            }
            metadata["classification_source"] = "reviewed_snapshot"
        if kind == document["kind"] and project == document["project"] and metadata == document["metadata"]:
            return False
        with self.write_lock, self.connect() as conn:
            conn.execute("UPDATE documents SET kind=?,project=?,metadata=? WHERE id=?",
                         (kind, project, json.dumps(metadata), document["id"]))
            if kind != document["kind"] or project != document["project"]:
                context = " ".join([document["source_id"], document["filename"], document["relative_path"], project, kind])
                conn.execute("""UPDATE chunks_fts SET context=? || ' ' || COALESCE(
                    (SELECT sheet FROM chunks WHERE chunks.id=chunks_fts.rowid), '')
                    WHERE rowid IN (SELECT id FROM chunks WHERE document_id=?)""", (context, document["id"]))
        return True

    def search(self, q: str, *, kind: str = "", project: str = "", limit: int = 30) -> dict[str, Any]:
        # Exact source aliases must remain useful after content deduplication.
        direct = self.get_document(q.strip())
        if direct and (not kind or direct["kind"] == kind) and (not project or direct["project"] == project):
            detail = self.document_chunks(direct["id"], limit=limit + 1)
            results = []
            for chunk in detail["chunks"][:limit]:
                item = dict(chunk)
                item["chunk_id"] = item.pop("id")
                item.update({"source_id": q.strip(), "filename": direct["filename"],
                             "project": direct["project"], "kind": direct["kind"], "format": direct["format"],
                             "score": 0.0, "snippet": item["text"][:600],
                             "download_url": direct["download_url"],
                             "preview_url": direct["preview_url"] + (f"#page={item['page']}" if item["page"] else "") if direct["preview_url"] else None})
                results.append(item)
            return {"results": results, "total": detail["total_chunks"], "returned": len(results), "query": q,
                    "match_mode": "source_id", "truncated": detail["total_chunks"] > limit}
        tokens = [t for t in re.findall(r"[\w]+", q[:1000], flags=re.UNICODE) if t.lower() not in STOPWORDS][:24]
        if not tokens:
            return {"results": [], "total": 0, "query": q, "match_mode": "empty", "truncated": False}
        extra, params = "", []
        if kind:
            extra += " AND d.kind=?"
            params.append(kind)
        if project:
            extra += " AND d.project=?"
            params.append(project)
        quoted = ['"' + t.replace('"', '""') + '"' for t in tokens]
        sql = """SELECT c.*,d.source_id,d.filename,d.project,d.kind,d.format,
                 bm25(chunks_fts,1.0,0.5) AS rank,
                 snippet(chunks_fts,0,'','',' … ',40) AS excerpt
                 FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid
                 JOIN documents d ON d.id=c.document_id
                 WHERE chunks_fts MATCH ?""" + extra + " ORDER BY rank,c.id LIMIT ?"
        with self.connect() as conn:
            mode = "all_terms"
            expression = " AND ".join(quoted)
            rows = conn.execute(sql, [expression, *params, limit + 1]).fetchall()
            if not rows and len(tokens) > 1:
                mode = "any_term"
                expression = " OR ".join(quoted)
                rows = conn.execute(sql, [expression, *params, limit + 1]).fetchall()
            total = conn.execute("SELECT COUNT(*) FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid JOIN documents d ON d.id=c.document_id WHERE chunks_fts MATCH ?" + extra,
                                 [expression, *params]).fetchone()[0]
        results = []
        for row in rows[:limit]:
            item = dict(row)
            item["chunk_id"] = item.pop("id")
            item["score"] = -item.pop("rank")
            item["snippet"] = item.pop("excerpt")
            item["preview_url"] = f"/api/documents/{item['document_id']}/preview" + (f"#page={item['page']}" if item["page"] else "") if item["format"] == "pdf" else None
            item["download_url"] = f"/api/documents/{item['document_id']}/download"
            results.append(item)
        return {"results": results, "total": total, "returned": len(results), "query": q,
                "match_mode": mode, "truncated": len(rows) > limit}

    def create_job(self) -> str:
        identifier = uuid.uuid4().hex
        now = utc_now()
        payload = {"job_id": identifier, "status": "queued", "progress": {"completed": 0, "total": 0},
                   "documents": [], "duplicates": [], "errors": [], "warnings": [],
                   "created_at": now, "updated_at": now, "snapshot_updated": False}
        with self.connect() as conn:
            conn.execute("INSERT INTO jobs VALUES (?,?,?,?,?)", (identifier, "queued", now, now, json.dumps(payload)))
        return identifier

    def update_job(self, identifier: str, **changes: Any) -> dict[str, Any]:
        with self.write_lock, self.connect() as conn:
            row = conn.execute("SELECT payload FROM jobs WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise KeyError(identifier)
            payload = json.loads(row[0])
            payload.update(changes)
            payload["updated_at"] = utc_now()
            conn.execute("UPDATE jobs SET status=?,updated_at=?,payload=? WHERE id=?", (payload["status"], payload["updated_at"], json.dumps(payload), identifier))
            return payload

    def get_job(self, identifier: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM jobs WHERE id=?", (identifier,)).fetchone()
            return json.loads(row[0]) if row else None

    def mark_interrupted_jobs(self) -> None:
        with self.connect() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM jobs WHERE status IN ('queued','running')")]
        for identifier in ids:
            self.update_job(identifier, status="interrupted", errors=[{"filename": "", "error": "Processing was interrupted by a restart. Re-upload the package; already indexed content will deduplicate."}])

    def _unpack(self, path: Path, display_path: str, target: Path, budget: dict,
                depth: int = 0) -> tuple[list[tuple[Path, str]], list[dict]]:
        if depth >= MAX_ARCHIVE_DEPTH:
            raise DocumentError("Nested archive depth exceeds the safety limit.")
        candidates, skipped = [], []
        try:
            archive = zipfile.ZipFile(path)
        except zipfile.BadZipFile as exc:
            raise DocumentError("The ZIP archive is invalid.") from exc
        with archive:
            for info in archive.infolist():
                member = _safe_member(info)
                if info.is_dir():
                    continue
                budget["files"] += 1
                budget["expanded"] += info.file_size
                if budget["files"] > MAX_ARCHIVE_FILES or budget["expanded"] > MAX_EXPANDED_BYTES:
                    raise DocumentError("Archive exceeds the expanded-size or file-count limit.")
                if "__MACOSX" in member.parts or member.name.startswith("._") or member.name == ".DS_Store":
                    continue
                child_name = display_path + "/" + str(member)
                extension = member.suffix.lower()
                if extension not in SUPPORTED | {".zip"}:
                    skipped.append({"filename": child_name, "reason": "Unsupported file type; not indexed."})
                    continue
                # Use an opaque path: even a validated member name is never used for writes.
                destination = target / (uuid.uuid4().hex + extension)
                written = 0
                with archive.open(info) as source, destination.open("xb") as output:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        written += len(block)
                        if written > info.file_size or written > MAX_EXPANDED_BYTES:
                            raise DocumentError("Archive member exceeds its declared size.")
                        output.write(block)
                if written != info.file_size:
                    raise DocumentError("Archive member size is inconsistent.")
                if extension == ".zip":
                    nested, omissions = self._unpack(destination, child_name, target, budget, depth + 1)
                    candidates.extend(nested)
                    skipped.extend(omissions)
                else:
                    candidates.append((destination, child_name))
        return candidates, skipped

    def process_upload_job(self, identifier: str, uploads: list[tuple[Path, str]],
                           role: str, project: str) -> None:
        """Background worker; all output status persists across UI reloads."""
        with self.processing_lock:
            documents, duplicates, errors, warnings = [], [], [], []
            candidates: list[tuple[Path, str]] = []
            stage = self.staging / identifier
            stage.mkdir(parents=True, exist_ok=True)
            self.update_job(identifier, status="running")
            budget = {"files": 0, "expanded": 0}
            try:
                for path, name in uploads:
                    try:
                        if Path(name).suffix.lower() == ".zip":
                            found, skipped = self._unpack(path, name, stage, budget)
                            candidates.extend(found)
                            warnings.extend(skipped)
                        elif Path(name).suffix.lower() in SUPPORTED:
                            candidates.append((path, name))
                        else:
                            errors.append({"filename": name, "error": "Unsupported file type."})
                    except (DocumentError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
                        errors.append({"filename": name, "error": str(exc)})
                self.update_job(identifier, progress={"completed": 0, "total": len(candidates)}, errors=errors, warnings=warnings)
                for completed, (path, name) in enumerate(candidates, 1):
                    try:
                        result = self.add_document(path, safe_display_name(name), kind=role, project=project,
                                                   relative_path=name, copy_original=True)
                        doc = result["document"]
                        item = {"id": doc["id"], "source_id": result["source_id"], "filename": doc["filename"],
                                "status": doc["status"], "pages": doc["pages"], "chunks": doc["chunks"], "warnings": doc["warnings"]}
                        (duplicates if result["duplicate"] else documents).append(item)
                    except Exception as exc:
                        errors.append({"filename": name, "error": str(exc) if isinstance(exc, DocumentError) else f"Could not extract this file ({type(exc).__name__})."})
                    self.update_job(identifier, progress={"completed": completed, "total": len(candidates)},
                                    documents=documents, duplicates=duplicates, errors=errors, warnings=warnings)
                status = "completed_with_errors" if errors and (documents or duplicates) else "failed" if errors else "completed"
                if not candidates and not errors:
                    warnings.append({"filename": "", "reason": "No supported documents were found in the package."})
                self.update_job(identifier, status=status, documents=documents, duplicates=duplicates, errors=errors, warnings=warnings)
            except Exception as exc:
                errors.append({"filename": "", "error": f"Processing stopped ({type(exc).__name__}); re-upload to resume through content deduplication."})
                self.update_job(identifier, status="failed", errors=errors, documents=documents, duplicates=duplicates)
            finally:
                shutil.rmtree(stage, ignore_errors=True)


def evidence_answer(store: DocumentStore, question: str, limit: int = 8) -> dict[str, Any]:
    found = store.search(question, limit=limit)
    citations = found["results"]
    if citations:
        answer = (f"Found {len(citations)} matching evidence passage(s). Open the cited source and locator to review the original. "
                  "These are retrieved excerpts; no new financial or contractual conclusion has been generated.")
        if found["match_mode"] == "any_term":
            answer += " No passage matched every search term, so these results match individual terms."
    else:
        answer = "No matching indexed evidence was found. Try an invoice number, purchase order, rate name, or a short phrase. Scanned pages marked OCR required may not be searchable."
    return {"mode": "evidence_search", "label": "Evidence search", "question": question,
            "answer": answer, "citations": citations, "match_mode": found["match_mode"],
            "limitations": ["Local text retrieval; no language model or external AI service is connected.",
                            "New uploads extend the evidence library. They do not recalculate the historical reviewed snapshot.",
                            "Search matches do not establish contractual authority, payment status, or overbilling."]}

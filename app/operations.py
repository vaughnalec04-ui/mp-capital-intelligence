"""Persistent local investigations, proposed actions and analysis orchestration.

All records are isolated by the installed analytical dataset.  This is a local
pilot ledger, not an identity provider, AP approval engine or SAP writeback.
Event records are append-only through the database and application interfaces.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable, Iterator
import uuid

from .controls import CONTROL_VERSION, evaluate_controls, extract_invoice_evidence
from .documents import DocumentError


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encoded(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class OperationError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


STATUSES = {"open", "acknowledged", "investigating", "resolved", "dismissed", "archived"}
TRANSITIONS = {
    "acknowledge": ({"open"}, "acknowledged"),
    "investigate": ({"open", "acknowledged"}, "investigating"),
    "resolve": ({"open", "acknowledged", "investigating"}, "resolved"),
    "dismiss": ({"open", "acknowledged", "investigating"}, "dismissed"),
    "archive": ({"resolved", "dismissed"}, "archived"),
    "reopen": ({"resolved", "dismissed", "archived"}, "open"),
    "assign": (STATUSES - {"archived"}, None),
}

ACTION_TYPES = [
    {"id": "flag_invoice", "label": "Flag an invoice for review", "requires_amount": False,
     "requires_exception": False, "status": "recorded_locally", "external": False},
    {"id": "request_documents", "label": "Draft a supporting-document request", "requires_amount": False,
     "requires_exception": False, "status": "draft", "external": False},
    {"id": "dispute_line", "label": "Draft an invoice-line dispute", "requires_amount": False,
     "requires_exception": False, "status": "draft", "external": False},
    {"id": "propose_adjustment", "label": "Propose an invoice adjustment", "requires_amount": True,
     "requires_exception": False, "status": "draft", "external": False},
    {"id": "contractor_response", "label": "Record a contractor response", "requires_amount": False,
     "requires_exception": False, "status": "recorded_locally", "external": False},
    {"id": "escalate", "label": "Record a contractual escalation", "requires_amount": False,
     "requires_exception": False, "status": "recorded_locally", "external": False},
    {"id": "request_approval", "label": "Prepare an invoice approval request", "requires_amount": False,
     "requires_exception": False, "status": "pending_authorization", "external": False},
]
ACTION_LOOKUP = {item["id"]: item for item in ACTION_TYPES}
CONTEXT_FIELDS = {"contractor", "contract", "po", "invoice", "source_system", "version_label", "supersedes"}
SOURCE_SYSTEMS = {"local_upload", "sharepoint_export", "sap_export", "mytrack_export"}


def _text(value: Any, field: str, *, required: bool = False, limit: int = 2000) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise OperationError(f"{field} must be text.")
    result = value.strip()
    if required and not result:
        raise OperationError(f"{field} is required.")
    if len(result) > limit or "\x00" in result:
        raise OperationError(f"{field} is too long or contains invalid characters.")
    return result


class OperationsStore:
    def __init__(self, data_dir: str | Path):
        self.directory = Path(data_dir)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "operations.sqlite3"
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS operational_exceptions (
                    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    payload TEXT NOT NULL, status TEXT NOT NULL, owner TEXT,
                    version INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    UNIQUE(dataset_id,fingerprint));
                CREATE INDEX IF NOT EXISTS exceptions_dataset ON operational_exceptions(dataset_id,status);
                CREATE TABLE IF NOT EXISTS operation_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, action TEXT NOT NULL,
                    actor TEXT NOT NULL, reason TEXT NOT NULL, owner TEXT,
                    from_status TEXT, to_status TEXT, version INTEGER,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}');
                CREATE INDEX IF NOT EXISTS events_entity ON operation_events(dataset_id,entity_type,entity_id,id);
                CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON operation_events
                    BEGIN SELECT RAISE(ABORT,'Operational audit events are append-only.'); END;
                CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON operation_events
                    BEGIN SELECT RAISE(ABORT,'Operational audit events are append-only.'); END;
                CREATE TABLE IF NOT EXISTS operational_actions (
                    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL, payload TEXT NOT NULL,
                    created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS document_analyses (
                    dataset_id TEXT NOT NULL, document_id TEXT NOT NULL, payload TEXT NOT NULL,
                    analyzed_at TEXT NOT NULL, PRIMARY KEY(dataset_id,document_id));
                CREATE TABLE IF NOT EXISTS document_contexts (
                    dataset_id TEXT NOT NULL, document_id TEXT NOT NULL, payload TEXT NOT NULL,
                    version INTEGER NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY(dataset_id,document_id));
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _event(conn: sqlite3.Connection, dataset_id: str, entity_type: str, entity_id: str,
               action: str, actor: str, reason: str, *, owner: str | None = None,
               from_status: str | None = None, to_status: str | None = None,
               version: int | None = None, payload: dict | None = None) -> None:
        conn.execute("""INSERT INTO operation_events
            (dataset_id,entity_type,entity_id,action,actor,reason,owner,from_status,to_status,version,created_at,payload)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (dataset_id, entity_type, entity_id, action, actor, reason, owner,
                      from_status, to_status, version, now(), encoded(payload or {})))

    @staticmethod
    def _exception(row: sqlite3.Row) -> dict:
        value = json.loads(row["payload"])
        value.update({key: row[key] for key in ("id", "dataset_id", "status", "owner", "version", "created_at", "updated_at")})
        return value

    def events(self, dataset_id: str, entity_type: str | None = None, entity_id: str | None = None,
               limit: int = 200) -> list[dict]:
        where, params = ["dataset_id=?"], [dataset_id]
        if entity_type:
            where.append("entity_type=?")
            params.append(entity_type)
        if entity_id:
            where.append("entity_id=?")
            params.append(entity_id)
        order = "ASC" if entity_id else "DESC"
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM operation_events WHERE " + " AND ".join(where) +
                                f" ORDER BY id {order} LIMIT ?", [*params, limit]).fetchall()
        return [{**dict(row), "payload": json.loads(row["payload"])} for row in rows]

    def get_exception(self, dataset_id: str, identifier: str, *, with_events: bool = True) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM operational_exceptions WHERE dataset_id=? AND id=?", (dataset_id, identifier)).fetchone()
        if row is None:
            return None
        value = self._exception(row)
        if with_events:
            value["events"] = self.events(dataset_id, "exception", identifier, 1000)
        return value

    def create_exception(self, dataset_id: str, payload: dict, *, status: str = "open",
                         actor: str = "Deterministic controls", reason: str = "Created from source-backed checks.",
                         refresh_reviewed: bool = False) -> tuple[dict, bool]:
        fingerprint = payload["fingerprint"]
        identifier = "EX-" + hashlib.sha256(f"{dataset_id}:{fingerprint}".encode()).hexdigest()[:20]
        stamp = now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM operational_exceptions WHERE dataset_id=? AND fingerprint=?", (dataset_id, fingerprint)).fetchone()
            if existing:
                if refresh_reviewed and existing["payload"] != encoded(payload):
                    old = json.loads(existing["payload"])
                    new_status = status if existing["status"] in {"resolved", "dismissed", "archived"} or status == "resolved" else existing["status"]
                    version = existing["version"] + 1
                    conn.execute("UPDATE operational_exceptions SET payload=?,status=?,version=?,updated_at=? WHERE id=?",
                                 (encoded(payload), new_status, version, stamp, existing["id"]))
                    self._event(conn, dataset_id, "exception", existing["id"], "reviewed_source_refreshed", "Reviewed snapshot",
                                "The reviewed source finding changed. The current source replaces its prior interpretation; unresolved changed evidence reopens a closed case. No external approval or payment is implied.",
                                owner=existing["owner"], from_status=existing["status"], to_status=new_status, version=version,
                                payload={"before": old, "after": payload})
                    row = conn.execute("SELECT * FROM operational_exceptions WHERE id=?", (existing["id"],)).fetchone()
                    return self._exception(row), False
                return self._exception(existing), False
            conn.execute("INSERT INTO operational_exceptions VALUES (?,?,?,?,?,?,?,?,?)",
                         (identifier, dataset_id, fingerprint, encoded(payload), status, None, 1, stamp, stamp))
            self._event(conn, dataset_id, "exception", identifier, "created", actor, reason,
                        to_status=status, version=1, payload={"method": payload.get("method"), "source_finding_id": payload.get("source_finding_id")})
        return self.get_exception(dataset_id, identifier), True

    def list_exceptions(self, dataset_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM operational_exceptions WHERE dataset_id=? ORDER BY created_at DESC,id", (dataset_id,)).fetchall()
        return [self._exception(row) for row in rows]

    def transition(self, dataset_id: str, identifier: str, *, action: str, actor: str, reason: str,
                   owner: str | None, expected_version: int) -> dict:
        actor = _text(actor, "Actor", required=True, limit=120)
        reason = _text(reason, "Reason", required=True, limit=4000)
        if action not in TRANSITIONS:
            raise OperationError("Unknown exception action.")
        if isinstance(expected_version, bool) or not isinstance(expected_version, int) or expected_version < 1:
            raise OperationError("The current expected_version is required.")
        new_owner = _text(owner, "Owner", required=action == "assign", limit=120) or None
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM operational_exceptions WHERE dataset_id=? AND id=?", (dataset_id, identifier)).fetchone()
            if row is None:
                raise OperationError("Exception not found in the active dataset.", 404)
            if row["version"] != expected_version:
                raise OperationError("This exception changed after it was opened. Reload it before recording another action.", 409)
            allowed, target = TRANSITIONS[action]
            if row["status"] not in allowed:
                raise OperationError(f"Cannot {action} an exception in {row['status']} status.", 409)
            status = target or row["status"]
            version = row["version"] + 1
            owner_value = new_owner if action == "assign" else row["owner"]
            conn.execute("UPDATE operational_exceptions SET status=?,owner=?,version=?,updated_at=? WHERE id=?",
                         (status, owner_value, version, now(), identifier))
            self._event(conn, dataset_id, "exception", identifier, action, actor, reason, owner=owner_value,
                        from_status=row["status"], to_status=status, version=version)
        return self.get_exception(dataset_id, identifier)

    def save_analysis(self, dataset_id: str, document_id: str, analysis: dict) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO document_analyses VALUES (?,?,?,?) ON CONFLICT(dataset_id,document_id) "
                         "DO UPDATE SET payload=excluded.payload,analyzed_at=excluded.analyzed_at",
                         (dataset_id, document_id, encoded(analysis), analysis["analyzed_at"]))
            self._event(conn, dataset_id, "analysis", document_id, "analyzed", "Deterministic controls",
                        analysis.get("notice", "Document analysis completed."),
                        payload={"status": analysis["status"], "exception_ids": analysis.get("exception_ids", []),
                                 "methodology": analysis.get("methodology")})

    def get_analysis(self, dataset_id: str, document_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM document_analyses WHERE dataset_id=? AND document_id=?", (dataset_id, document_id)).fetchone()
        return json.loads(row["payload"]) if row else None

    def analyses(self, dataset_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT payload FROM document_analyses WHERE dataset_id=?", (dataset_id,)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def context(self, dataset_id: str, document_id: str) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM document_contexts WHERE dataset_id=? AND document_id=?", (dataset_id, document_id)).fetchone()
        result = {key: "" for key in CONTEXT_FIELDS}
        result.update({"document_id": document_id, "source_system": "local_upload", "version": 0})
        if row:
            result.update(json.loads(row["payload"]))
            result.update({"version": row["version"], "updated_at": row["updated_at"]})
        return result

    def save_context(self, dataset_id: str, document_id: str, payload: dict, actor: str) -> dict:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM document_contexts WHERE dataset_id=? AND document_id=?", (dataset_id, document_id)).fetchone()
            existing = json.loads(row["payload"]) if row else {}
            if existing == payload:
                return self.context(dataset_id, document_id)
            version = row["version"] + 1 if row else 1
            conn.execute("INSERT INTO document_contexts VALUES (?,?,?,?,?) ON CONFLICT(dataset_id,document_id) "
                         "DO UPDATE SET payload=excluded.payload,version=excluded.version,updated_at=excluded.updated_at",
                         (dataset_id, document_id, encoded(payload), version, now()))
            self._event(conn, dataset_id, "document_context", document_id, "associations_recorded", actor,
                        "User-supplied document associations recorded locally; reviewed classifications and financial values are unchanged.",
                        version=version, payload={"before": existing, "after": payload})
        return self.context(dataset_id, document_id)

    def create_action(self, dataset_id: str, payload: dict) -> dict:
        identifier, stamp = "ACT-" + uuid.uuid4().hex[:20], now()
        action = {**payload, "id": identifier, "dataset_id": dataset_id, "created_at": stamp,
                  "external_status": "not_sent", "executed": False,
                  "notice": "Local record only. No message, dispute, adjustment, financial approval or external writeback has been sent or executed."}
        with self.connect() as conn:
            conn.execute("INSERT INTO operational_actions VALUES (?,?,?,?)", (identifier, dataset_id, encoded(action), stamp))
            self._event(conn, dataset_id, "action", identifier, payload["type"], payload["actor"], payload["reason"],
                        owner=payload.get("owner"), to_status=payload["status"], version=1,
                        payload={"exception_id": payload.get("exception_id"), "invoice_id": payload.get("invoice_id"),
                                 "document_id": payload.get("document_id"), "external_status": "not_sent"})
        return self.get_action(dataset_id, identifier)

    def get_action(self, dataset_id: str, identifier: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM operational_actions WHERE dataset_id=? AND id=?", (dataset_id, identifier)).fetchone()
            related = conn.execute("SELECT id FROM operational_exceptions WHERE dataset_id=? AND fingerprint=?",
                                   (dataset_id, f"user-flag:{identifier}")).fetchone()
        if not row:
            return None
        result = json.loads(row["payload"])
        if related:
            result["created_exception_id"] = related["id"]
        result["events"] = self.events(dataset_id, "action", identifier)
        return result

    def actions(self, dataset_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT payload FROM operational_actions WHERE dataset_id=? ORDER BY created_at DESC,id", (dataset_id,)).fetchall()
            related = {r["fingerprint"].removeprefix("user-flag:"): r["id"]
                       for r in conn.execute("SELECT id,fingerprint FROM operational_exceptions WHERE dataset_id=? AND fingerprint LIKE 'user-flag:%'", (dataset_id,))}
        result = [json.loads(row["payload"]) for row in rows]
        for action in result:
            if action["id"] in related:
                action["created_exception_id"] = related[action["id"]]
        return result


class OperationsService:
    def __init__(self, document_store: Any, snapshot_loader: Callable[[], dict], intelligence: Any = None):
        self.documents = document_store
        self.store = OperationsStore(document_store.data_dir)
        self.snapshot_loader = snapshot_loader
        self.intelligence = intelligence
        self.lock = threading.RLock()
        self._seeded_signatures: dict[str, str] = {}
        self._reference_cache: dict[str, tuple[str, list[dict], list[str]]] = {}

    def snapshot(self) -> tuple[str, dict]:
        snapshot = self.snapshot_loader()
        meta = snapshot.get("meta", {})
        dataset_id = f"{meta.get('mode', 'unknown')}:{meta.get('id', 'unidentified')}"
        signature = hashlib.sha256(encoded({"dataset_id": dataset_id, "meta": meta,
                                           "findings": snapshot.get("findings", []),
                                           "sources": [(d.get("id"), d.get("source_id"), d.get("name"), d.get("filename"))
                                                       for d in snapshot.get("documents", [])]}).encode()).hexdigest()
        with self.lock:
            if self._seeded_signatures.get(dataset_id) != signature:
                self._seed_findings(dataset_id, snapshot)
                self._seeded_signatures[dataset_id] = signature
        return dataset_id, snapshot

    def _seed_findings(self, dataset_id: str, snapshot: dict) -> None:
        names = {str(d.get("source_id") or d.get("id")): d.get("name") or d.get("filename", "")
                 for d in snapshot.get("documents", [])}
        for finding in snapshot.get("findings", []):
            classification = finding.get("classification", "observation")
            evidence = [{**e, "filename": e.get("filename") or names.get(str(e.get("source_id")), "")}
                        for e in finding.get("evidence", [])]
            amount = finding.get("amount_cents")
            if isinstance(amount, bool) or amount is not None and not isinstance(amount, int):
                amount = None
            explained = classification == "validated"
            payload = {"fingerprint": "reviewed:" + str(finding["id"]), "source_finding_id": finding["id"],
                       "title": finding.get("title", "Reviewed observation"),
                       "description": finding.get("explanation") or finding.get("summary", ""),
                       "summary": finding.get("summary", ""), "severity": finding.get("priority", "medium"),
                       "project": finding.get("project") or "portfolio",
                       "project_ids": finding.get("applicable_project_ids") or [],
                       "category": finding.get("category", "Reviewed evidence"),
                       "method": "reviewed_snapshot", "methodology": "Imported reviewed historical finding. Source interpretation and financial calculations were established in the separate review; this import does not rerun that review.",
                       "determination": "explained" if explained else "observation" if classification == "observation" else "suspected",
                       "classification": classification, "amount_cents": amount, "currency": snapshot.get("meta", {}).get("currency"),
                       "amount_label": finding.get("amount_label") or "Referenced population; not established savings",
                       "expected": None, "observed": finding.get("summary", ""), "evidence": evidence,
                       "next_steps": [finding.get("next_action") or "Inspect the cited evidence and record the review conclusion."],
                       "limitations": finding.get("limits", []), "scope_note": finding.get("scope_note", ""),
                       "invoice_number": None, "document_id": None,
                       "dataset_mode": snapshot.get("meta", {}).get("mode", "unknown")}
            self.store.create_exception(dataset_id, payload, status="resolved" if explained else "open",
                                        actor="Reviewed snapshot", reason="Imported as an explained observation." if explained else "Imported for source-backed investigation.",
                                        refresh_reviewed=True)

    def list_exceptions(self, *, project: str = "", status: str = "", severity: str = "", method: str = "") -> dict:
        dataset_id, _ = self.snapshot()
        values = self.store.list_exceptions(dataset_id)
        if project and project != "portfolio":
            values = [v for v in values if project in v.get("project_ids", []) or project.casefold() == v.get("project", "").casefold()]
        if status:
            values = [v for v in values if v["status"] == status]
        if severity:
            values = [v for v in values if v["severity"] == severity]
        if method:
            values = [v for v in values if v["method"] == method]
        active = {"open", "acknowledged", "investigating"}
        summary = {key: sum(v["status"] == key for v in values) for key in sorted(STATUSES)}
        summary.update({"total": len(values), "high_open": sum(v["severity"] == "high" and v["status"] in active for v in values),
                        "unassigned": sum(not v["owner"] and v["status"] in active for v in values),
                        "amounts_are_not_additive": True})
        values.sort(key=lambda v: ({"high": 0, "medium": 1, "low": 2}.get(v["severity"], 3),
                                   v["status"] not in active, v["id"]))
        return {"dataset_id": dataset_id, "exceptions": values, "summary": summary,
                "notice": "Local investigation statuses do not approve invoices, establish violations, or change the reviewed financial totals."}

    def get_exception(self, identifier: str) -> dict:
        dataset_id, _ = self.snapshot()
        result = self.store.get_exception(dataset_id, identifier)
        if result is None:
            raise OperationError("Exception not found in the active dataset.", 404)
        result["allowed_actions"] = [action for action, (allowed, _) in TRANSITIONS.items() if result["status"] in allowed]
        return result

    def transition(self, identifier: str, **changes: Any) -> dict:
        dataset_id, _ = self.snapshot()
        self.store.transition(dataset_id, identifier, **changes)
        return self.get_exception(identifier)

    def _document(self, identifier: str) -> dict:
        document = self.documents.get_document(identifier)
        if document is None:
            raise OperationError("Document not found.", 404)
        return document

    def get_document_context(self, identifier: str) -> dict:
        dataset_id, _ = self.snapshot()
        document = self._document(identifier)
        result = self._context_for_document(dataset_id, document)
        result["history"] = self.store.events(dataset_id, "document_context", document["id"], 1000)
        return result

    def _context_for_document(self, dataset_id: str, document: dict) -> dict:
        result = self.store.context(dataset_id, document["id"])
        origin = "reviewed_import" if document.get("metadata", {}).get("classification_source") == "reviewed_snapshot" else "local_upload"
        result["ingestion_source"] = origin
        if result["version"] == 0:
            result["source_system"] = origin
        result["association_basis"] = "User-supplied associations are catalog context, not a financial or contractual approval."
        return result

    def get_document_contexts(self, identifiers: list[str] | list[dict]) -> dict[str, dict]:
        """Listing enrichment reuses one dataset read and accepts existing catalog rows."""
        dataset_id, _ = self.snapshot()
        result = {}
        for identifier in identifiers[:500]:
            document = identifier if isinstance(identifier, dict) else self.documents.get_document(identifier)
            if document:
                result[document["id"]] = self._context_for_document(dataset_id, document)
        return result

    def set_document_context(self, identifier: str, context: dict, actor: str = "Local reviewer") -> dict:
        if not isinstance(context, dict) or set(context) - CONTEXT_FIELDS:
            raise OperationError("Unknown document-association fields.")
        actor = _text(actor, "Actor", required=True, limit=120)
        dataset_id, _ = self.snapshot()
        document = self._document(identifier)
        current = self.store.context(dataset_id, document["id"])
        payload = {key: current.get(key, "") for key in CONTEXT_FIELDS}
        for key, value in context.items():
            payload[key] = _text(value, key.replace("_", " "), limit=300)
        payload["source_system"] = payload.get("source_system") or "local_upload"
        if payload["source_system"] not in SOURCE_SYSTEMS:
            raise OperationError("Unknown source system. Connected systems are not simulated.")
        with self.lock:
            if payload.get("supersedes"):
                prior = self._document(payload["supersedes"])
                payload["supersedes"] = prior["id"]
                visited = {document["id"]}
                cursor = prior["id"]
                while cursor:
                    if cursor in visited:
                        raise OperationError("Document version relationships cannot contain a cycle or refer to the same content.")
                    visited.add(cursor)
                    cursor = self.store.context(dataset_id, cursor).get("supersedes")
            self.store.save_context(dataset_id, document["id"], payload, actor)
        return self.get_document_context(document["id"])

    def _all_chunks(self, identifier: str) -> tuple[dict, list[dict], list[str]]:
        first = self.documents.document_chunks(identifier, limit=1000)
        if first is None:
            raise OperationError("Document not found.", 404)
        chunks, limitations = list(first["chunks"]), []
        total = first["total_chunks"]
        # A control run is bounded, and reports the boundary; indexing itself is unaffected.
        max_chunks = 2500
        while len(chunks) < min(total, max_chunks):
            page = self.documents.document_chunks(identifier, limit=min(1000, max_chunks - len(chunks)), offset=len(chunks))
            if not page["chunks"]:
                break
            chunks.extend(page["chunks"])
        if len(chunks) < total:
            limitations.append(f"Control analysis covered {len(chunks):,} of {total:,} indexed sections. Unread sections were not evaluated.")
        return first["document"], chunks, limitations

    def _rate_references(self, dataset_id: str) -> tuple[list[dict], list[str]]:
        listing = self.documents.list_documents(limit=500)
        eligible = [d for d in listing["documents"] if d.get("format") in {"csv", "xlsx"} and
                    any(kind in {"reference", "agreement", "policy", "rate_schedule", "rates"} for kind in d.get("kinds", [d.get("kind")]))]
        limits = []
        if len(eligible) > 50 or listing["total"] > 500:
            limits.append("Automatic structured-rate lookup is bounded to 50 eligible reference exports in the first 500 catalog entries.")
        references = []
        for doc in eligible[:50]:
            try:
                self.documents.source_path(doc["id"])
            except (DocumentError, OSError, PermissionError):
                self._reference_cache.pop(f"{dataset_id}:{doc['id']}", None)
                limits.append(f"Rate reference {doc.get('source_id') or doc['id']} could not be verified against its registered original and was excluded.")
                continue
            context = self.store.context(dataset_id, doc["id"])
            signature = hashlib.sha256(encoded({"sha256": doc.get("sha256"), "metadata": doc.get("metadata"), "context": context}).encode()).hexdigest()
            cache_key = f"{dataset_id}:{doc['id']}"
            cached = self._reference_cache.get(cache_key)
            if cached and cached[0] == signature:
                references.extend(cached[1])
                limits.extend(cached[2])
                continue
            _, chunks, chunk_limits = self._all_chunks(doc["id"])
            extracted = extract_invoice_evidence(doc, chunks, context)
            source_limits = chunk_limits + [limit for limit in extracted["limitations"] if not limit.startswith("No supported invoice structure")]
            self._reference_cache[cache_key] = (signature, extracted["references"], source_limits)
            references.extend(extracted["references"])
            limits.extend(source_limits)
        return references, limits

    def get_analysis(self, identifier: str) -> dict:
        dataset_id, _ = self.snapshot()
        document = self._document(identifier)
        result = self.store.get_analysis(dataset_id, document["id"])
        if result is None:
            return {"document_id": document["id"], "source_id": document.get("source_id"),
                    "filename": document.get("filename"), "status": "not_analyzed", "fields": [], "invoices": [],
                    "controls": [], "exceptions": [], "limitations": ["The source is indexed but has not been evaluated by the new-document controls."],
                    "methodology": CONTROL_VERSION, "analyzed_at": None, "snapshot_updated": False}
        result["exceptions"] = [exception for key in result.get("exception_ids", [])
                                if (exception := self.store.get_exception(dataset_id, key, with_events=False))]
        return result

    def _candidate_evidence_valid(self, evidence: list[dict], project: str) -> bool:
        """Defence at the persistence boundary, independent of any model adapter."""
        if not evidence or len(evidence) > 20:
            return False
        normalize = lambda text: re.sub(r"\s+", " ", str(text or "")).strip()
        for citation in evidence:
            if not isinstance(citation, dict) or not citation.get("source_id") or not citation.get("locator"):
                return False
            quote = normalize(citation.get("quote"))
            if len(quote) < 8:
                return False
            detail = self.documents.document_chunks(citation["source_id"], limit=1000)
            if not detail:
                return False
            source = detail["document"]
            projects = set(source.get("projects", []))
            if project and project != "portfolio" and projects and not projects.intersection({project, "portfolio", ""}):
                return False
            # The intelligence service uses the stored exact chunk locator. A
            # narrower-looking but unregistered locator is not manufactured here.
            if not any(chunk.get("locator") == citation["locator"] and quote in normalize(chunk.get("text"))
                       for chunk in detail["chunks"]):
                return False
        return True

    def process_document(self, identifier: str, *, run_llm: bool = False, actor: str = "Local reviewer") -> dict:
        dataset_id, snapshot = self.snapshot()
        document = self._document(identifier)
        document_id = document["id"]
        with self.lock:
            try:
                self.documents.source_path(document_id)  # Recheck immutable original bytes before a new analysis.
                document, chunks, limits = self._all_chunks(document_id)
                context = self.store.context(dataset_id, document_id)
                extraction = extract_invoice_evidence(document, chunks, context)
                for invoice in extraction["invoices"]:
                    invoice["project"] = invoice.get("project") or document.get("project") or "portfolio"
                prior = [invoice for analysis in self.store.analyses(dataset_id) if analysis["document_id"] != document_id
                         for invoice in analysis.get("invoices", [])]
                references, ref_limits = self._rate_references(dataset_id)
                result = evaluate_controls(extraction, prior_invoices=prior, rate_references=references)
                ids, created = [], 0
                for candidate in result.pop("candidates"):
                    candidate["project_ids"] = [candidate["project"]] if candidate["project"] != "portfolio" else []
                    candidate["limitations"] = extraction["limitations"] + ["Payment, approval and recoverability are not established by this control."]
                    value, is_new = self.store.create_exception(dataset_id, candidate)
                    ids.append(value["id"])
                    created += is_new
                llm_result = {"mode": "not_requested", "findings": [], "limitations": []}
                if run_llm:
                    if self.intelligence is None:
                        llm_result = {"mode": "unavailable", "findings": [], "limitations": ["No LLM integration service is configured."]}
                    else:
                        try:
                            llm_result = self.intelligence.review_document(document_id, project=document.get("project") or "")
                            if not isinstance(llm_result, dict) or not isinstance(llm_result.get("findings", []), list):
                                raise ValueError("Malformed model-review result")
                        except Exception as exc:
                            llm_result = {"mode": "unavailable", "findings": [],
                                          "limitations": [f"Model-assisted review was unavailable ({type(exc).__name__}); deterministic controls completed independently."]}
                    for candidate in llm_result.get("findings", []):
                        if (not isinstance(candidate, dict) or not isinstance(candidate.get("title"), str)
                                or not isinstance(candidate.get("description"), str)
                                or not isinstance(candidate.get("evidence"), list)
                                or not self._candidate_evidence_valid(candidate["evidence"], document.get("project") or "")):
                            llm_result.setdefault("limitations", []).append("A model candidate failed source validation and was not recorded as an exception.")
                            continue
                        # Model-generated financial impact is never promoted to a financial fact.
                        payload = {"title": candidate["title"], "description": candidate["description"],
                                   "severity": candidate.get("severity") if candidate.get("severity") in {"high", "medium", "low"} else "medium", "project": document.get("project") or "portfolio",
                                   "project_ids": [document["project"]] if document.get("project") and document["project"] != "portfolio" else [],
                                   "category": candidate.get("category") or "Contextual document review",
                                   "method": "llm_assisted", "methodology": "Bounded model-assisted document review with validated source quotations. Human interpretation is required.",
                                   "determination": "suspected", "amount_cents": None, "amount_label": "Financial impact is not established",
                                   "currency": None,
                                   "expected": candidate.get("expected"), "observed": candidate.get("observed"),
                                   "evidence": candidate["evidence"], "next_steps": candidate.get("next_steps", []),
                                   "document_id": document_id, "invoice_number": None,
                                   "limitations": list(llm_result.get("limitations", [])) + ["Model-generated interpretation is a review lead, not an established financial fact."]}
                        payload["fingerprint"] = "llm:" + hashlib.sha256(encoded({"document_id": document_id, "title": payload["title"], "evidence": payload["evidence"]}).encode()).hexdigest()
                        value, is_new = self.store.create_exception(dataset_id, payload, actor="Model-assisted review",
                                                                  reason="Source-cited interpretation recorded for human investigation.")
                        ids.append(value["id"])
                        created += is_new
                evaluated = sum(c["evaluated"] for c in result["controls"])
                not_evaluated = sum(c["not_evaluated"] for c in result["controls"])
                all_limits = list(dict.fromkeys(extraction["limitations"] + limits + ref_limits + llm_result.get("limitations", [])))
                analysis = {"document_id": document_id, "source_id": document.get("source_id"), "filename": document["filename"],
                            "dataset_id": dataset_id, "status": "limited" if not_evaluated or not evaluated or all_limits else "complete",
                            "fields": extraction["fields"], "invoices": extraction["invoices"], "controls": result["controls"],
                            "structured_rows": extraction["structured_rows"], "exception_ids": list(dict.fromkeys(ids)),
                            "exceptions_created": created, "limitations": all_limits,
                            "methodology": CONTROL_VERSION, "llm": {k: v for k, v in llm_result.items() if k != "findings"},
                            "analyzed_at": now(), "snapshot_updated": False, "notice": result["notice"]}
            except (DocumentError, FileNotFoundError, PermissionError, OSError) as exc:
                analysis = {"document_id": document_id, "source_id": document.get("source_id"), "filename": document["filename"],
                            "dataset_id": dataset_id, "status": "failed", "fields": [], "invoices": [], "controls": [],
                            "exception_ids": [], "exceptions_created": 0, "limitations": ["Original integrity or source availability could not be verified; no new financial conclusion was produced."],
                            "error": str(exc) if isinstance(exc, DocumentError) else type(exc).__name__,
                            "methodology": CONTROL_VERSION, "analyzed_at": now(), "snapshot_updated": False,
                            "notice": "Analysis failed without changing the reviewed snapshot or existing investigations."}
            self.store.save_analysis(dataset_id, document_id, analysis)
        return self.get_analysis(document_id)

    def process_job(self, job_id: str) -> dict:
        job = self.documents.get_job(job_id)
        if job is None:
            raise OperationError("Upload job not found.", 404)
        document_ids = list(dict.fromkeys(item["id"] for item in job.get("documents", []) + job.get("duplicates", [])))
        if not document_ids:
            summary = {"status": "not_run", "documents": [], "exceptions_created": 0, "errors": [], "snapshot_updated": False}
            self.documents.update_job(job_id, analysis=summary)
            return summary
        summary = {"status": "running", "documents": [], "exceptions_created": 0, "errors": [], "snapshot_updated": False}
        self.documents.update_job(job_id, analysis=summary)
        for identifier in document_ids:
            try:
                result = self.process_document(identifier)
                summary["documents"].append({"document_id": identifier, "status": result["status"], "exceptions_created": result["exceptions_created"]})
                summary["exceptions_created"] += result["exceptions_created"]
                if result["status"] == "failed":
                    summary["errors"].append({"document_id": identifier, "error": result.get("error", "Analysis failed.")})
            except Exception as exc:
                # Retain successful indexing and other results. No stack or private content is exposed.
                summary["errors"].append({"document_id": identifier, "error": f"Control analysis failed ({type(exc).__name__})."})
            self.documents.update_job(job_id, analysis=summary)
        succeeded = any(doc["status"] != "failed" for doc in summary["documents"])
        summary["status"] = "completed_with_errors" if summary["errors"] and succeeded else "failed" if summary["errors"] else "completed"
        self.documents.update_job(job_id, analysis=summary)
        return summary

    def create_action(self, body: dict) -> dict:
        dataset_id, snapshot = self.snapshot()
        kind = body.get("type")
        definition = ACTION_LOOKUP.get(kind)
        if definition is None:
            raise OperationError("Unknown or unsupported action. External execution is not available.")
        actor = _text(body.get("actor"), "Actor", required=True, limit=120)
        reason = _text(body.get("reason"), "Reason", required=True, limit=4000)
        owner = _text(body.get("owner"), "Owner", limit=120) or None
        details = _text(body.get("details"), "Details", limit=12000)
        exception_id = _text(body.get("exception_id"), "Exception ID", limit=100) or None
        invoice_id = _text(body.get("invoice_id"), "Invoice ID", limit=200) or None
        document_id = _text(body.get("document_id"), "Document ID", limit=200) or None
        if sum(bool(identifier) for identifier in (exception_id, invoice_id, document_id)) != 1:
            raise OperationError("Choose exactly one primary target: an exception, invoice or source document. Related evidence is retained automatically.")
        evidence, project, project_ids = [], "portfolio", []
        if exception_id:
            exception = self.get_exception(exception_id)
            evidence.extend(exception.get("evidence", []))
            project = exception.get("project", project)
            project_ids = exception.get("project_ids", [])
        if invoice_id:
            invoice = next((i for i in snapshot.get("invoices", []) if (i.get("id") or i.get("source_id")) == invoice_id), None)
            if invoice is None:
                raise OperationError("Invoice not found in the active reviewed dataset. Use a source document for a newly uploaded invoice.", 404)
            evidence.extend(invoice.get("evidence", []))
            project = invoice.get("project", project)
            project_ids = [project] if project != "portfolio" else []
        if document_id:
            doc = self._document(document_id)
            document_id = doc["id"]
            project = doc.get("project") or project
            project_ids = [project] if project != "portfolio" else project_ids
        amount = body.get("amount_cents")
        if amount is not None and (isinstance(amount, bool) or not isinstance(amount, int) or abs(amount) > 100_000_000_000_000):
            raise OperationError("amount_cents must be a bounded integer number of cents.")
        if definition["requires_amount"] and amount is None:
            raise OperationError("A proposed adjustment requires an explicit amount in cents.")
        if kind == "contractor_response" and not details:
            raise OperationError("Record the contractor's response in Details; it is attributed as a locally entered account.")
        payload = {"type": kind, "label": definition["label"], "status": definition["status"],
                   "actor": actor, "reason": reason, "owner": owner, "details": details,
                   "exception_id": exception_id, "invoice_id": invoice_id, "document_id": document_id,
                   "amount_cents": amount, "amount_label": "Proposed adjustment; not posted, paid or verified savings" if kind == "propose_adjustment" else "User-stated amount; no external financial effect",
                   "evidence": evidence, "project": project, "project_ids": project_ids, "currency": snapshot.get("meta", {}).get("currency"),
                   "authorization": "Requires an authorized external system and designated approver before any financial execution."}
        result = self.store.create_action(dataset_id, payload)
        if kind == "flag_invoice":
            candidate = {"fingerprint": f"user-flag:{result['id']}", "title": "Invoice flagged for review",
                         "description": reason, "severity": "medium", "project": project,
                         "project_ids": [project] if project != "portfolio" else [], "category": "Manual review request",
                         "method": "manual", "methodology": "Locally recorded reviewer flag; no automated discrepancy is asserted.",
                         "determination": "suspected", "amount_cents": None, "amount_label": "Financial impact is not established",
                         "expected": None, "observed": details or reason, "evidence": evidence,
                         "next_steps": ["Inspect the invoice and record the investigation outcome."],
                         "document_id": document_id, "invoice_number": invoice_id, "limitations": ["This flag is a reviewer request, not a finding of financial error."]}
            created, _ = self.store.create_exception(dataset_id, candidate, actor=actor, reason=reason)
            result["created_exception_id"] = created["id"]
        return result

    def list_actions(self, project: str = "") -> dict:
        dataset_id, _ = self.snapshot()
        actions = self.store.actions(dataset_id)
        if project and project != "portfolio":
            actions = [action for action in actions if self._in_project(action, project)]
        return {"dataset_id": dataset_id, "actions": actions, "types": ACTION_TYPES,
                "notice": "Actions are local records or proposed drafts. External delivery, SAP writeback and invoice approval are unavailable."}

    def get_action(self, identifier: str) -> dict:
        dataset_id, _ = self.snapshot()
        result = self.store.get_action(dataset_id, identifier)
        if result is None:
            raise OperationError("Action not found in the active dataset.", 404)
        return result

    @staticmethod
    def _in_project(record: dict, project: str) -> bool:
        return project in record.get("project_ids", []) or record.get("project", "").casefold() == project.casefold()

    def activity(self, limit: int = 200, project: str = "") -> dict:
        dataset_id, _ = self.snapshot()
        events = self.store.events(dataset_id, limit=10000 if project and project != "portfolio" else limit)
        if project and project != "portfolio":
            allowed_exceptions = {record["id"] for record in self.store.list_exceptions(dataset_id) if self._in_project(record, project)}
            allowed_actions = {record["id"] for record in self.store.actions(dataset_id) if self._in_project(record, project)}
            allowed_documents = {doc["id"] for doc in self.documents.list_documents(project=project, limit=500)["documents"]}
            allowed = {"exception": allowed_exceptions, "action": allowed_actions,
                       "document_context": allowed_documents, "analysis": allowed_documents}
            events = [event for event in events if event["entity_id"] in allowed.get(event["entity_type"], set())][:limit]
        return {"dataset_id": dataset_id, "events": events,
                "identity_basis": "Actor names are locally supplied; enterprise identity and authorization are not connected."}

    def export_exception(self, identifier: str) -> dict:
        result = self.get_exception(identifier)
        dataset_id, snapshot = self.snapshot()
        return {"exported_at": now(), "dataset_id": dataset_id,
                "reviewed_as_of": snapshot.get("meta", {}).get("as_of"), "finding": result,
                "statement": "Documented local investigation. Review status does not establish an external financial approval, payment, recoverability or verified savings."}

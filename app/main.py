"""FastAPI entry point for a localhost document-evidence pilot.

Run with: uvicorn app.main:app --host 127.0.0.1 --port 8000
No authentication system is included; do not expose this server publicly.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import shutil
import uuid
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .documents import (DocumentError, DocumentStore, MAX_UPLOAD_BYTES, ROLES,
                        SUPPORTED, evidence_answer, is_within, load_snapshot, safe_display_name)
from .connectors import connection_catalog
from .relationships import document_relationships, invoice_investigation
from .intelligence_routes import register_intelligence_routes
from .operational_routes import register_operational_routes

ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)


class EvidenceQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def _read_json(path: Path) -> dict:
    def reject_constant(_: str) -> None:
        raise ValueError("Non-finite JSON numbers are not supported.")
    try:
        value = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "The configured data file could not be loaded.") from exc
    if not isinstance(value, dict):
        raise HTTPException(503, "The configured data file must contain a JSON object.")
    return value


def _bootstrap_samples(store: DocumentStore, sample_dir: Path, demo_path: Path) -> None:
    manifest = sample_dir / "manifest.json"
    if store.stats()["documents"] or (store.data_dir / "snapshot.json").exists() or not manifest.is_file():
        return
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
        if isinstance(entries, dict):
            entries = entries.get("files", [])
        demo_metadata = {}
        if demo_path.is_file():
            snapshot = json.loads(demo_path.read_text(encoding="utf-8"))
            demo_metadata = {d.get("source_id") or d.get("id"): d for d in snapshot.get("documents", [])}
        store.register_source_root(sample_dir)
        for entry in entries:
            relative = entry.get("relative_path") or entry.get("path")
            if not relative:
                continue
            source = (sample_dir / relative).resolve(strict=True)
            if not is_within(source, sample_dir.resolve()):
                raise DocumentError("Sample manifest contains an unsafe path.")
            reviewed = demo_metadata.get(entry["id"], {})
            kind = reviewed.get("category") or entry.get("kind", "supporting")
            project = reviewed.get("project") or entry.get("project", "portfolio")
            store.add_document(source, filename=entry.get("filename") or source.name,
                               source_id=entry["id"], kind=kind, project=project,
                               relative_path=relative, copy_original=False)
            if reviewed:
                store.update_classification(entry["id"], kind=kind, project=project, reviewed=reviewed)
    except Exception as exc:
        # The rest of the pilot remains usable if an optional fixture is unavailable.
        store.bootstrap_error = f"Sample index could not be initialized ({type(exc).__name__})."


def create_app(data_dir: str | Path | None = None, *, static_dir: str | Path | None = None,
               demo_path: str | Path | None = None, public_context_path: str | Path | None = None,
               sample_dir: str | Path | None = None, bootstrap_samples: bool = True) -> FastAPI:
    directory = Path(data_dir or os.environ.get("MP_DATA_DIR") or ROOT / "data").resolve()
    store = DocumentStore(directory)
    demo = Path(demo_path) if demo_path is not None else ROOT / "app" / "data" / "demo.json"
    public_context = Path(public_context_path) if public_context_path is not None else ROOT / "app" / "data" / "public_context.json"
    static = Path(static_dir) if static_dir is not None else ROOT / "app" / "static"
    samples = Path(sample_dir) if sample_dir is not None else ROOT / "samples"

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store.mark_interrupted_jobs()
        if bootstrap_samples:
            _bootstrap_samples(store, samples, demo)
        yield

    app = FastAPI(title="Capital Intelligence Local Pilot", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)
    app.state.store = store

    @app.middleware("http")
    async def local_mutations(request: Request, call_next):
        # Loopback binding alone does not stop browser DNS-rebinding requests.
        # testserver is the reserved in-process TestClient host, not a public host.
        try:
            hostname = urlsplit("http://" + request.headers.get("host", "")).hostname
        except ValueError:
            hostname = None
        if hostname not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            return JSONResponse({"detail": "This local pilot accepts requests only for localhost."}, status_code=400)
        # No CORS exceptions: an unrelated website cannot submit files to localhost.
        # This is a request-origin check, not authentication or a deployment boundary.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                try:
                    parts = urlsplit(origin)
                except ValueError:
                    return JSONResponse({"detail": "Invalid request origin."}, status_code=403)
                if parts.scheme not in {"http", "https"} or parts.netloc != request.headers.get("host", ""):
                    return JSONResponse({"detail": "Cross-origin requests are not permitted."}, status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Cross-site requests are not permitted."}, status_code=403)
            if request.url.path == "/api/uploads":
                length = request.headers.get("content-length")
                try:
                    if length is not None and int(length) < 0:
                        return JSONResponse({"detail": "Invalid content length."}, status_code=400)
                    if length is not None and int(length) > MAX_UPLOAD_BYTES + 2 * 1024 * 1024:
                        return JSONResponse({"detail": "Upload exceeds the 150 MB package limit."}, status_code=413)
                except ValueError:
                    return JSONResponse({"detail": "Invalid content length."}, status_code=400)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health():
        model = intelligence.status()
        return {"status": "ok", "mode": "local_pilot", "ai_connected": model.get("connection_state") == "last_call_succeeded",
                "model_status": model.get("connection_state"),
                "sap_connected": False, "library": store.stats(), "operations_enabled": True,
                "external_writebacks": False,
                "bootstrap_warning": getattr(store, "bootstrap_error", None)}

    @app.get("/api/snapshot")
    def snapshot():
        installed = directory / "snapshot.json"
        reviewed = installed.is_file()
        target = installed if reviewed else demo
        if not target.is_file():
            raise HTTPException(503, "No reviewed snapshot or demonstration fixture is installed.")
        try:
            value = load_snapshot(target, expected_mode="actual" if reviewed else "demo")
        except DocumentError as exc:
            raise HTTPException(503, str(exc)) from exc
        value["_meta"] = {**value.get("_meta", {}),
                          "mode": "historical_reviewed_snapshot" if reviewed else "synthetic_demo",
                          "dataset": "reviewed" if reviewed else "demo", "imports_are_separate": True,
                          "uploads_recalculate_snapshot": False,
                          "library": store.stats(),
                          "notice": "This is a separately reviewed historical snapshot. Uploads add searchable evidence and provisional control results; they do not change these reviewed totals."
                          if reviewed else "Synthetic demonstration data. Uploads add evidence and provisional control results without changing demonstration metrics."}
        return value

    @app.get("/api/public-context")
    def context():
        if not public_context.is_file():
            return {"sites": [], "facts": [], "sources": [], "assets": [],
                    "notice": "No public project context has been configured."}
        value = _read_json(public_context)
        if any(not isinstance(value.get(key), list) for key in ("sites", "facts", "sources")):
            raise HTTPException(503, "Public project context must contain sites, facts and sources lists.")
        return value

    @app.get("/api/documents")
    def documents(q: str = Query("", max_length=1000), kind: str = Query("", max_length=30),
                  project: str = Query("", max_length=200), limit: int = Query(200, ge=1, le=500),
                  offset: int = Query(0, ge=0)):
        result = store.list_documents(q, kind, project, limit, offset)
        contexts = operations.get_document_contexts(result["documents"])
        for item in result["documents"]:
            item["context"] = contexts.get(item["id"], {})
        return result

    @app.get("/api/documents/{identifier}")
    def document(identifier: str, page: int | None = Query(None, ge=1),
                 sheet: str | None = Query(None, max_length=200), row: int | None = Query(None, ge=1),
                 limit: int = Query(500, ge=1, le=1000), offset: int = Query(0, ge=0),
                 locator: str | None = Query(None, max_length=1000)):
        result = store.document_chunks(identifier, page=page, sheet=sheet, row=row, limit=limit, offset=offset, locator=locator)
        if result is None:
            raise HTTPException(404, "Document not found.")
        context = operations.get_document_context(identifier)
        result["document"]["context"] = {key: value for key, value in context.items() if key != "history"}
        result["document"]["context_history"] = context.get("history", [])
        return result

    @app.get("/api/documents/{identifier}/relationships")
    def relationships(identifier: str):
        doc = store.get_document(identifier)
        if doc is None:
            raise HTTPException(404, "Document not found.")
        result = document_relationships(snapshot(), identifier)
        # Canonical and alias IDs may both appear in the reviewed snapshot.
        for alias in doc.get("aliases", []):
            related = document_relationships(snapshot(), alias["source_id"])
            for key in ("invoices", "findings"):
                known = {str(item.get("id") or item.get("source_id")) for item in result[key]}
                result[key].extend(item for item in related[key]
                                   if str(item.get("id") or item.get("source_id")) not in known)
        result["document_context"] = operations.get_document_context(identifier)
        return result

    @app.get("/api/investigations/invoice/{identifier}")
    def investigation(identifier: str):
        result = invoice_investigation(snapshot(), identifier)
        if result is None:
            raise HTTPException(404, "Invoice is not part of the reviewed snapshot. Inspect its provisional document analysis instead.")
        return result

    def original(identifier: str, inline: bool = False):
        try:
            path, doc = store.source_path(identifier)
        except FileNotFoundError as exc:
            raise HTTPException(404, "The original document is not available at its registered source location.") from exc
        except (PermissionError, OSError) as exc:
            raise HTTPException(403, "The original document path is not permitted.") from exc
        except DocumentError as exc:
            raise HTTPException(409, str(exc)) from exc
        if inline and doc["format"] != "pdf":
            raise HTTPException(415, "Inline preview is available for PDF documents. Use extracted text or download the original.")
        return FileResponse(path, filename=doc["filename"], media_type="application/pdf" if inline else "application/octet-stream",
                            content_disposition_type="inline" if inline else "attachment")

    @app.get("/api/documents/{identifier}/download")
    def download(identifier: str):
        return original(identifier)

    @app.get("/api/documents/{identifier}/preview")
    def preview(identifier: str):
        return original(identifier, inline=True)

    @app.get("/api/search")
    def search(q: str = Query(..., min_length=1, max_length=1000), kind: str = Query("", max_length=30),
               project: str = Query("", max_length=200), limit: int = Query(30, ge=1, le=100)):
        return store.search(q, kind=kind, project=project, limit=limit)

    @app.post("/api/ask")
    def ask(body: EvidenceQuestion):
        if not body.question.strip():
            raise HTTPException(422, "Enter a question or search phrase.")
        return evidence_answer(store, body.question.strip())

    @app.post("/api/uploads", status_code=202)
    async def upload(background_tasks: BackgroundTasks, files: list[UploadFile] = File(...),
                     role: str = Form("supporting"), project: str = Form(""),
                     contractor: str = Form(""), contract: str = Form(""), po: str = Form(""),
                     invoice: str = Form(""), source_system: str = Form("local_upload"),
                     version_label: str = Form(""), supersedes: str = Form(""),
                     actor: str = Form("Local reviewer")):
        if role not in ROLES:
            raise HTTPException(422, "Role must be invoice, reference, or supporting.")
        if len(project) > 200:
            raise HTTPException(422, "Project name must not exceed 200 characters.")
        if source_system not in {"local_upload", "sharepoint_export", "sap_export", "mytrack_export"}:
            raise HTTPException(422, "Choose a supported source-system label. An export is not a live connection.")
        context = {"contractor": contractor.strip(), "contract": contract.strip(), "po": po.strip(),
                   "invoice": invoice.strip(), "source_system": source_system,
                   "version_label": version_label.strip(), "supersedes": supersedes.strip()}
        if any(len(value) > 200 for value in context.values()) or not actor.strip() or len(actor) > 120:
            raise HTTPException(422, "Document associations must not exceed 200 characters; reviewer labels must not exceed 120.")
        if supersedes and store.get_document(supersedes.strip()) is None:
            raise HTTPException(422, "The superseded document must already exist in this library.")
        if not files or len(files) > 200:
            raise HTTPException(422, "Choose between 1 and 200 files, or a ZIP package.")
        identifier = store.create_job()
        store.update_job(identifier, analysis={"status": "queued", "snapshot_updated": False},
                         context=context, actor=actor.strip())
        stage = store.staging / identifier
        stage.mkdir(parents=True, exist_ok=True)
        saved, total = [], 0
        try:
            for file in files:
                name = safe_display_name(file.filename or "unnamed")
                extension = Path(name).suffix.lower()
                if extension not in SUPPORTED | {".zip"}:
                    raise HTTPException(415, f"Unsupported file type: {extension or 'none'}.")
                target = stage / (uuid.uuid4().hex + extension)
                with target.open("xb") as output:
                    while block := await file.read(1024 * 1024):
                        total += len(block)
                        if total > MAX_UPLOAD_BYTES:
                            raise HTTPException(413, "The combined upload exceeds the 150 MB package limit.")
                        output.write(block)
                saved.append((target, name))
        except Exception as exc:
            shutil.rmtree(stage, ignore_errors=True)
            store.update_job(identifier, status="failed", errors=[{"filename": "", "error": "Upload was rejected before indexing."}])
            raise exc
        finally:
            for file in files:
                await file.close()
        background_tasks.add_task(process_and_analyze, identifier, saved, role, project.strip(), context, actor.strip())
        return {"job_id": identifier, "status": "queued", "job_url": f"/api/jobs/{identifier}",
                "snapshot_updated": False, "notice": "Files will be indexed and evaluated by applicable deterministic controls. Reviewed financial totals remain unchanged."}

    def process_and_analyze(identifier, saved, role, project, context, actor):
        store.process_upload_job(identifier, saved, role, project)
        current = store.get_job(identifier) or {}
        if current.get("status") == "failed":
            store.update_job(identifier, analysis={"status": "not_run", "snapshot_updated": False,
                                                   "notice": "Indexing failed; control evaluation was not run."})
            return
        try:
            store.update_job(identifier, analysis={"status": "running", "snapshot_updated": False})
            for item in current.get("documents", []):
                operations.set_document_context(item["id"], context, actor=actor)
            # An ordinary repeat upload must not erase a previously recorded
            # association, version link or export provenance with blank defaults.
            # Explicit nonempty associations may extend an existing record;
            # clearing a field uses the document-context endpoint deliberately.
            duplicate_context = {key: value for key, value in context.items()
                                 if value and not (key == "source_system" and value == "local_upload")}
            if duplicate_context:
                for item in current.get("duplicates", []):
                    operations.set_document_context(item["id"], duplicate_context, actor=actor)
            operations.process_job(identifier)
        except Exception as exc:
            logger.warning("Document control job failed: job=%s error_type=%s", identifier, type(exc).__name__)
            store.update_job(identifier, analysis={"status": "failed", "snapshot_updated": False,
                                                   "errors": ["Control processing failed; indexed documents remain available for inspection and retry."]})

    @app.get("/api/jobs")
    def jobs(limit: int = Query(20, ge=1, le=100)):
        with store.connect() as conn:
            rows = conn.execute("SELECT id FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return {"jobs": [job(row["id"]) for row in rows]}

    @app.get("/api/jobs/{identifier}")
    def job(identifier: str):
        result = store.get_job(identifier)
        if result is None:
            raise HTTPException(404, "Import job not found.")
        result["indexing_status"] = result["status"]
        if result["status"] in {"completed", "completed_with_errors"} and result.get("analysis", {}).get("status") in {"queued", "running"}:
            result["status"] = "analyzing"
        return result

    intelligence = register_intelligence_routes(app, store, snapshot)
    operations = register_operational_routes(app, store, snapshot, intelligence=intelligence)

    @app.get("/api/connections")
    def connections():
        return connection_catalog(intelligence.status())

    @app.get("/api/capabilities")
    def capabilities():
        return {"mode": "local_pilot", "reviewer_identity": "descriptive_unverified",
                "operational": ["reviewed_analytics", "document_upload", "evidence_search", "cited_assistant_fallback",
                                "deterministic_document_controls", "exception_lifecycle", "local_action_proposals", "audit_exports"],
                "configuration_required": ["llm_grounded_synthesis", "llm_assisted_findings"],
                "planned": ["sap_sync", "mytrack_sync", "sharepoint_sync", "authorized_external_writebacks", "enterprise_authentication"],
                "financial_approval_enabled": False, "external_writebacks_enabled": False,
                "snapshot_recalculation_on_upload": False, "llm": intelligence.status()}

    # StaticFiles never receives a data directory; all document access uses checked IDs.
    if static.is_dir():
        app.mount("/static", StaticFiles(directory=static), name="static-assets")
        app.mount("/", StaticFiles(directory=static, html=True), name="application")
    return app


app = create_app()

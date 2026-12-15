"""HTTP boundary for local investigation workflows and document controls."""
from __future__ import annotations

import html
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from .operations import OperationError, OperationsService


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExceptionEvent(StrictBody):
    action: Literal["acknowledge", "investigate", "assign", "resolve", "dismiss", "archive", "reopen"]
    actor: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=4000)
    owner: str | None = Field(default=None, max_length=120)
    expected_version: StrictInt = Field(ge=1)


class ProposedAction(StrictBody):
    type: Literal["flag_invoice", "request_documents", "dispute_line", "propose_adjustment",
                  "contractor_response", "escalate", "request_approval"]
    actor: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=4000)
    owner: str | None = Field(default=None, max_length=120)
    exception_id: str | None = Field(default=None, max_length=100)
    invoice_id: str | None = Field(default=None, max_length=200)
    document_id: str | None = Field(default=None, max_length=200)
    amount_cents: StrictInt | None = None
    details: str = Field(default="", max_length=12000)


class AnalyzeDocument(StrictBody):
    run_llm: StrictBool = False
    actor: str = Field(default="Local reviewer", min_length=1, max_length=120)


class DocumentContext(StrictBody):
    actor: str = Field(default="Local reviewer", min_length=1, max_length=120)
    contractor: str = Field(default="", max_length=300)
    contract: str = Field(default="", max_length=300)
    po: str = Field(default="", max_length=300)
    invoice: str = Field(default="", max_length=300)
    source_system: Literal["local_upload", "sharepoint_export", "sap_export", "mytrack_export"] = "local_upload"
    version_label: str = Field(default="", max_length=300)
    supersedes: str = Field(default="", max_length=300)


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except OperationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def _markdown_export(record: dict) -> str:
    finding = record["finding"]
    safe = lambda value: html.escape(str(value or ""), quote=False).replace("\r", "")
    parts = [f"# {safe(finding['title'])}", "", f"Exception: {finding['id']}",
             f"Dataset: {safe(record['dataset_id'])}", f"Exported: {record['exported_at']}",
             f"Status: {finding['status']} | Owner: {safe(finding.get('owner') or 'Unassigned')}", "",
             "## Review description", "", safe(finding["description"]), "",
             "## Method and financial meaning", "", safe(finding["methodology"]), "",
             f"Determination: {safe(finding['determination'])}",
             f"Amount meaning: {safe(finding.get('amount_label'))}"]
    if finding.get("amount_cents") is not None:
        parts.append(f"Referenced amount (cents): {finding['amount_cents']}")
    if finding.get("expected") is not None:
        parts.extend([f"Expected: {safe(finding['expected'])}", f"Observed: {safe(finding.get('observed'))}"])
    parts.extend(["", "## Source evidence", ""])
    for evidence in finding.get("evidence", []):
        parts.extend([f"### {safe(evidence.get('filename') or evidence.get('source_id'))}", "",
                      f"Source: {safe(evidence.get('source_id'))} | {safe(evidence.get('locator'))}", "",
                      safe(evidence.get("quote")), ""])
    parts.extend(["## Review history", ""])
    for event in finding.get("events", []):
        parts.extend([f"- {event['created_at']} · {safe(event['actor'])} · {safe(event['action'])}: {safe(event['reason'])}"])
    parts.extend(["", "## Boundaries", "", safe(record["statement"])])
    parts.extend([f"- {safe(limit)}" for limit in finding.get("limitations", [])])
    return "\n".join(parts) + "\n"


def register_operational_routes(app: FastAPI, document_store: Any, snapshot_loader,
                                intelligence: Any = None) -> OperationsService:
    service = OperationsService(document_store, snapshot_loader, intelligence)
    app.state.operations = service

    @app.get("/api/exceptions")
    def exceptions(project: str = Query("", max_length=200), status: str = Query("", max_length=30),
                   severity: str = Query("", max_length=20), method: str = Query("", max_length=30)):
        return _call(service.list_exceptions, project=project, status=status, severity=severity, method=method)

    @app.get("/api/exceptions/{identifier}")
    def exception(identifier: str):
        return _call(service.get_exception, identifier)

    @app.post("/api/exceptions/{identifier}/events")
    def review_event(identifier: str, body: ExceptionEvent):
        return _call(service.transition, identifier, **body.model_dump())

    @app.get("/api/exceptions/{identifier}/export")
    def export(identifier: str, format: Literal["json", "markdown"] = "json"):
        record = _call(service.export_exception, identifier)
        if format == "markdown":
            return PlainTextResponse(_markdown_export(record), media_type="text/markdown",
                                     headers={"Content-Disposition": f'attachment; filename="{record["finding"]["id"]}.md"'})
        return record

    @app.get("/api/actions")
    def actions(project: str = Query("", max_length=200)):
        return _call(service.list_actions, project)

    @app.post("/api/actions", status_code=201)
    def propose_action(body: ProposedAction):
        return _call(service.create_action, body.model_dump())

    @app.get("/api/actions/{identifier}")
    def action(identifier: str):
        return _call(service.get_action, identifier)

    @app.post("/api/actions/{identifier}/execute")
    def execute(identifier: str):
        _call(service.get_action, identifier)
        raise HTTPException(409, "External execution is disabled. An authenticated connector, designated approver and writeback authorization are required; nothing was sent or posted.")

    @app.get("/api/activity")
    def activity(limit: int = Query(200, ge=1, le=1000), project: str = Query("", max_length=200)):
        return _call(service.activity, limit, project)

    @app.get("/api/documents/{identifier}/analysis")
    def analysis(identifier: str):
        return _call(service.get_analysis, identifier)

    @app.post("/api/documents/{identifier}/analyze")
    def analyze(identifier: str, body: AnalyzeDocument | None = None):
        settings = body or AnalyzeDocument()
        return _call(service.process_document, identifier, **settings.model_dump())

    @app.get("/api/document-context/{identifier}")
    def context(identifier: str):
        return _call(service.get_document_context, identifier)

    @app.post("/api/document-context/{identifier}")
    def record_context(identifier: str, body: DocumentContext):
        payload = body.model_dump(exclude_unset=True)
        actor = payload.pop("actor", "Local reviewer")
        return _call(service.set_document_context, identifier, payload, actor)

    return service

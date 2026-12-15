"""Bounded retrieval, optional structured synthesis, and verified source pointers.

Financial controls remain elsewhere. A model cannot execute an action, alter a
reviewed snapshot, assign a payment state or author a financial impact here.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from typing import Any, Callable
import uuid

from pydantic import ValidationError

from .documents import DocumentStore, STOPWORDS, utc_now
from .llm import LLMConfig, ModelFailure, StructuredProvider
from .llm.contracts import ChatOutput, ReviewOutput, portable_schema
from .llm.prompts import CHAT_SYSTEM, REVIEW_SYSTEM, PROMPT_VERSION

LOGGER = logging.getLogger("mp.intelligence")
COMMON_TERMS = STOPWORDS | {"document", "documents", "invoice", "invoices", "project", "projects",
                          "findings", "finding", "record", "records", "evidence", "question", "about",
                          "explain", "please", "give", "available", "review", "reviewed"}
NUMBERS = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?(?:\s*%)?")
UNSUPPORTED_VERDICTS = re.compile(
    r"\b(?:verified savings|confirmed fraud|proven fraud|confirmed overbilling|verified recovery|"
    r"payment was made|has been paid|was paid|successfully approved|successfully posted|successfully sent)\b", re.I)
SHARED_PROJECTS = {"", "portfolio", "shared", "all"}


def _normal(text: str) -> str:
    return " ".join(str(text).split())


def _tokens(text: str) -> set[str]:
    return {token.lower().removesuffix("s") for token in re.findall(r"[\w]+", text)
            if token.lower() not in COMMON_TERMS and len(token) > 2}


def _numbers(text: str) -> set[str]:
    values = set()
    for match in NUMBERS.findall(text):
        token = match.replace(",", "").replace("%", "").strip()
        try:
            values.add(str(Decimal(token).normalize()))
        except InvalidOperation:
            continue
    return values


def _scopes(doc: dict) -> set[str]:
    return {doc.get("project", ""), *(scope.get("project", "") for scope in doc.get("upload_scopes", []))}


def _fits_scope(doc: dict, project: str) -> bool:
    return not project or bool(_scopes(doc) & ({project} | SHARED_PROJECTS))


def _window(text: str, query: str, limit: int = 3200) -> str:
    if len(text) <= limit:
        return text
    # Keep a literal window around the strongest search term, not a synthetic excerpt.
    terms = sorted(_tokens(query), key=lambda token: (-bool(re.search(r"\d", token)), -len(token)))
    start = 0
    for term in terms:
        match = re.search(re.escape(term), text, re.I)
        if match:
            start = max(0, match.start() - limit // 4)
            break
    return text[start:start + limit]


def _locator_query(locator: str) -> dict[str, Any]:
    value = str(locator).strip()
    page = re.match(r"^(?:p\.?|pp\.?|pages?)\s*(\d+)", value, re.I)
    if page:
        return {"page": int(page.group(1))}
    if "!" in value:
        sheet, cell = value.split("!", 1)
        row = re.search(r"\$?[A-Za-z]{1,3}\$?(\d+)", cell)
        if not row:
            row = re.search(r"\brows?\s*(\d+)", cell, re.I)
        if row:
            return {"sheet": sheet.strip("'\" "), "row": int(row.group(1))}
    if re.match(r"^(Paragraph|Table)\s+\d+", value, re.I):
        return {"locator": value}
    row = re.search(r"\b(?:rows?|lines?)\s*(\d+)", value, re.I)
    if row:
        query: dict[str, Any] = {"row": int(row.group(1))}
        if "·" in value:
            query["sheet"] = value.split("·")[0].strip()
        return query
    return {"locator": value} if value else {}


class IntelligenceService:
    def __init__(self, store: DocumentStore, snapshot_loader: Callable[[], dict], *,
                 config: LLMConfig | None = None, provider: StructuredProvider | None = None):
        self.store = store
        self.snapshot_loader = snapshot_loader
        self.config = config or (provider.config if provider else LLMConfig.from_env())
        self.provider = provider or StructuredProvider(self.config)
        self.model_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.last_call_at: str | None = None
        self.last_error: dict | None = None
        self.last_call_succeeded = False
        with self.store.connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS intelligence_runs (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, task TEXT NOT NULL,
                mode TEXT NOT NULL, provider TEXT NOT NULL, prompt_version TEXT NOT NULL,
                passage_count INTEGER NOT NULL, output_count INTEGER NOT NULL,
                elapsed_ms INTEGER NOT NULL, error_code TEXT, usage TEXT NOT NULL
            )""")

    def status(self) -> dict:
        if not self.config.enabled:
            state = "disabled"
        elif not self.config.configured:
            state = "not_configured"
        elif not self.last_call_at:
            state = "configured_not_tested"
        else:
            state = "last_call_succeeded" if self.last_call_succeeded else "last_call_failed"
        return {"provider": self.config.provider, "model": self.config.model or None,
                "enabled": self.config.enabled, "configured": self.config.configured,
                "connection_state": state, "last_call_at": self.last_call_at,
                "last_error": self.last_error, "configuration_issues": list(self.config.configuration_issues),
                "capabilities": ["cited_evidence", "reviewed_finding_lookup", "bounded_structured_synthesis",
                                 "suspected_issue_candidates"],
                "orchestration": "bounded_retrieve_synthesize_validate",
                "autonomous_actions": False, "financial_controls_require_llm": False,
                "notice": ("Model assistance is configured; a successful live call has not yet been verified."
                           if state == "configured_not_tested" else
                           "Model assistance is optional. Local source retrieval and reviewed findings remain available.")}

    def _snapshot(self) -> dict:
        try:
            value = self.snapshot_loader()
            return value if isinstance(value, dict) else {}
        except Exception:
            # The document assistant still works when an unrelated snapshot is unavailable.
            # Its response must then be source retrieval, never a fictional replacement snapshot.
            LOGGER.warning("intelligence_snapshot_unavailable")
            return {}

    def _related_findings(self, snapshot: dict, question: str, project: str) -> list[dict]:
        query = _tokens(question)
        if not query:
            return []
        aliases = {"duplicate": {"revision", "repeated", "copie"}, "lunch": {"override"},
                   "productivity": {"output"}, "overtime": {"premium", "hour"}}
        expanded = query | set().union(*(aliases.get(term, set()) for term in query))
        matches = []
        for finding in snapshot.get("findings", []):
            if project and project not in finding.get("applicable_project_ids", []):
                continue
            title = _tokens(finding.get("title", "") + " " + finding.get("category", ""))
            body = _tokens(finding.get("summary", "") + " " + finding.get("explanation", ""))
            score = 3 * len(expanded & title) + len(expanded & body)
            if finding.get("id") and finding["id"].lower() in question.lower():
                score += 20
            if score >= 2:
                matches.append((score, finding))
        return [finding for _, finding in sorted(matches, key=lambda pair: -pair[0])[:2]]

    def _passage(self, doc: dict, chunk: dict, question: str, *, source_id: str | None = None) -> dict:
        return {"source_id": source_id or doc["source_id"], "document_id": doc["id"],
                "filename": doc["filename"], "locator": chunk["locator"],
                "text": _window(chunk["text"], question),
                "chunk_id": chunk.get("chunk_id", chunk.get("id")),
                "page": chunk.get("page"), "sheet": chunk.get("sheet"),
                "row_start": chunk.get("row_start"), "row_end": chunk.get("row_end"),
                "extraction_method": chunk.get("extraction_method", "indexed_text"),
                "project": doc.get("project"), "document_kind": doc.get("kind"),
                "source_warnings": doc.get("warnings", []),
                "preview_url": doc.get("preview_url"), "download_url": doc.get("download_url")}

    def _at_reference(self, reference: dict, question: str) -> dict | None:
        identifier = reference.get("source_id", "")
        detail = self.store.document_chunks(identifier, limit=1, **_locator_query(reference.get("locator", "")))
        if not detail or not detail.get("chunks"):
            return None
        return self._passage(detail["document"], detail["chunks"][0], question, source_id=identifier)

    def _pack(self, passages: list[dict]) -> list[dict]:
        seen, result, characters = set(), [], 0
        for passage in passages:
            key = (passage["document_id"], passage["chunk_id"])
            if key in seen or not passage["text"].strip():
                continue
            remaining = self.config.max_context_characters - characters
            if remaining < 200 or len(result) >= self.config.max_passages:
                break
            record = {**passage, "text": passage["text"][:remaining], "evidence_id": f"E{len(result) + 1}"}
            result.append(record)
            seen.add(key)
            characters += len(record["text"])
        return result

    def _search_passages(self, question: str, project: str) -> tuple[list[dict], bool]:
        collected, used_any_term = [], False
        scopes = [project, "portfolio", "shared"] if project else [""]
        for scope in scopes:
            found = self.store.search(question, project=scope, limit=self.config.max_passages)
            used_any_term |= found.get("match_mode") == "any_term"
            for row in found["results"]:
                doc = self.store.get_document(row["source_id"])
                if doc and _fits_scope(doc, project):
                    collected.append(self._passage(doc, row, question))
        return collected, used_any_term

    def retrieve(self, question: str, project: str = "", *, snapshot: dict | None = None) -> dict:
        project = "" if project in {"portfolio", "all"} else project
        snapshot = self._snapshot() if snapshot is None else snapshot
        findings = self._related_findings(snapshot, question, project)
        passages, references = [], {}
        for finding in findings:
            keys = []
            for evidence in finding.get("evidence", [])[:4]:
                passage = self._at_reference(evidence, question)
                if passage:
                    keys.append((passage["document_id"], passage["chunk_id"]))
                    passages.append(passage)
            if keys:
                references[finding["id"]] = keys
        search_passages, any_term = self._search_passages(question, project)
        passages.extend(search_passages)
        return {"passages": self._pack(passages), "findings": findings,
                "finding_references": references, "any_term": any_term, "project": project}

    def _citation(self, passage: dict, quote: str, identifier: str) -> dict:
        return {"id": identifier, "source_id": passage["source_id"], "document_id": passage["document_id"],
                "filename": passage["filename"], "locator": passage["locator"], "quote": quote,
                "page": passage.get("page"), "sheet": passage.get("sheet"),
                "row_start": passage.get("row_start"), "row_end": passage.get("row_end"),
                "extraction_method": passage.get("extraction_method"),
                "preview_url": passage.get("preview_url"), "download_url": passage.get("download_url")}

    def _validate_uses(self, uses, evidence: dict[str, dict], *, text: str) -> list[tuple[dict, str]]:
        checked = []
        for use in uses:
            passage = evidence.get(use.evidence_id)
            quote = _normal(use.quote)
            if not passage or len(quote) < 12 or quote not in _normal(passage["text"]):
                raise ModelFailure("citation_validation")
            checked.append((passage, quote))
        # New arithmetic and unsupported numbers belong in deterministic controls.
        supported_numbers = set().union(*(_numbers(quote) for _, quote in checked))
        if not _numbers(text).issubset(supported_numbers) or UNSUPPORTED_VERDICTS.search(text):
            raise ModelFailure("citation_validation")
        return checked

    def _record(self, request_id: str, task: str, mode: str, passages: int, outputs: int,
                started: float, error_code: str | None, usage: dict | None = None):
        elapsed = round((time.monotonic() - started) * 1000)
        metadata = {"request_id": request_id, "task": task, "mode": mode, "provider": self.config.provider,
                    "passages": passages, "outputs": outputs, "elapsed_ms": elapsed, "error_code": error_code}
        LOGGER.info("intelligence_run %s", json.dumps(metadata, separators=(",", ":")))
        try:
            with self.store.connect() as conn:
                conn.execute("INSERT INTO intelligence_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (request_id, utc_now(), task, mode, self.config.provider, PROMPT_VERSION,
                              passages, outputs, elapsed, error_code, json.dumps(usage or {})))
        except sqlite3.Error:
            LOGGER.warning("intelligence_run_metadata_not_persisted")

    def _generate(self, system: str, payload: dict, model_type, task: str):
        if not self.config.enabled:
            raise ModelFailure("disabled")
        if not self.config.configured:
            raise ModelFailure("not_configured")
        if not self.model_lock.acquire(blocking=False):
            raise ModelFailure("busy")
        try:
            with self.state_lock:
                self.last_call_at = utc_now()
            result = self.provider.complete(system=system, user=json.dumps(payload, ensure_ascii=False),
                                            schema=portable_schema(model_type), name=task)
            try:
                validated = model_type.model_validate(result.data)
            except ValidationError as exc:
                raise ModelFailure("invalid_response") from exc
            return validated, result.usage
        finally:
            self.model_lock.release()

    def _model_outcome(self, error: ModelFailure | None):
        if not self.config.configured:
            return
        with self.state_lock:
            self.last_call_succeeded = error is None
            self.last_error = {"code": error.code, "message": str(error)} if error else None

    def _fallback(self, retrieved: dict) -> tuple[str, str, list, list, list]:
        passages = retrieved["passages"]
        if not passages:
            return ("insufficient_evidence", "I could not find indexed evidence that answers this question. Try a source ID, invoice number, purchase order or a more specific phrase.", [], [],
                    ["Unindexed scanned pages, absent records and records outside the selected scope may be relevant."])
        by_key = {(p["document_id"], p["chunk_id"]): p for p in passages}
        citations, claims, limitations = [], [], []
        citation_keys = {}
        for finding in retrieved["findings"]:
            keys = retrieved["finding_references"].get(finding["id"], [])
            ids = []
            for key in keys:
                passage = by_key.get(key)
                if not passage:
                    continue
                if key not in citation_keys:
                    identifier = f"C{len(citations) + 1}"
                    citations.append(self._citation(passage, _normal(passage["text"])[:1000], identifier))
                    citation_keys[key] = identifier
                ids.append(citation_keys[key])
            if ids:
                claims.append({"text": finding.get("summary", finding.get("title", "")),
                               "citation_ids": list(dict.fromkeys(ids)), "kind": "reviewed_finding",
                               "finding_id": finding["id"], "amount_meaning": finding.get("amount_label")})
                limitations.extend(finding.get("limits", [])[:3])
        if claims:
            limitations.insert(0, "These are existing reviewed findings linked to their underlying sources; new uploads have not recalculated them.")
            limitations.append("A derived finding cites supporting inputs; its aggregate may not appear verbatim in one source passage. Ranges and lists open the first cited location.")
            answer = "The reviewed analysis contains the following relevant findings. Their evidence and limits are shown below."
            return "reviewed_answer", answer, claims, citations, limitations
        for passage in passages[:5]:
            quote = _normal(passage["text"])[:1000]
            identifier = f"C{len(citations) + 1}"
            citations.append(self._citation(passage, quote, identifier))
            claims.append({"text": quote, "citation_ids": [identifier], "kind": "source_excerpt"})
        answer = "These are the most relevant indexed source excerpts. They are evidence for your review, not a newly generated financial or contractual conclusion."
        if retrieved["any_term"]:
            limitations.append("No passage matched every search term; some results match individual terms.")
        return "evidence_only", answer, claims, citations, limitations

    def ask(self, question: str, project: str = "", history: list[dict] | None = None) -> dict:
        question = question.strip()
        if not question or len(question) > 2000:
            raise ValueError("Enter a question between 1 and 2,000 characters.")
        if len(project) > 200:
            raise ValueError("Project scope is too long.")
        request_id, started = uuid.uuid4().hex, time.monotonic()
        retrieved = self.retrieve(question, project)
        passages = retrieved["passages"]
        mode, answer, claims, citations, limitations = self._fallback(retrieved)
        error, usage = None, {}
        if passages and self.config.configured:
            history = [{"role": item["role"], "content": str(item.get("content", ""))[:1500]}
                       for item in (history or [])[-6:] if item.get("role") in {"user", "assistant"}]
            payload = {"question": question, "project_scope": project or "portfolio",
                       "conversation_context_not_evidence": history,
                       "evidence": [{key: p[key] for key in ("evidence_id", "source_id", "filename", "locator", "text", "project", "document_kind", "source_warnings")}
                                    for p in passages]}
            try:
                output, usage = self._generate(CHAT_SYSTEM, payload, ChatOutput, "grounded_answer")
                if not output.claims:
                    if not output.insufficient:
                        raise ModelFailure("invalid_response")
                    limitations.insert(0, "The model could not support a substantive answer from the retrieved evidence; relevant source material is shown instead.")
                else:
                    model_claims, model_citations, citation_keys = [], [], {}
                    allowed = {p["evidence_id"]: p for p in passages}
                    for claim in output.claims:
                        uses = self._validate_uses(claim.evidence, allowed, text=claim.text)
                        ids = []
                        for passage, quote in uses:
                            key = (passage["evidence_id"], quote)
                            if key not in citation_keys:
                                identifier = f"C{len(model_citations) + 1}"
                                model_citations.append(self._citation(passage, quote, identifier))
                                citation_keys[key] = identifier
                            ids.append(citation_keys[key])
                        model_claims.append({"text": claim.text, "citation_ids": list(dict.fromkeys(ids)), "kind": "model_interpretation"})
                    mode, answer, claims, citations = "model_synthesis", "The following interpretation is grounded in the cited excerpts and requires reviewer judgment.", model_claims, model_citations
                    limitations = ["Citation identity and quote fidelity were checked. This does not establish the correctness of every interpretation or contractual applicability."]
                    if output.insufficient:
                        limitations.append("The retrieved evidence answers only part of the question.")
                    # Free-form model caveats have no citation contract. Do not surface
                    # them as a back door for unsupported substantive claims.
                self._model_outcome(None)
            except ModelFailure as exc:
                error = exc
                limitations.insert(0, str(exc))
                self._model_outcome(exc)
        elif not self.config.configured:
            error = ModelFailure("disabled" if not self.config.enabled else "not_configured")
            limitations.insert(0, str(error))
        limitations.extend([
            "The assistant cannot approve an invoice, confirm payment, calculate verified savings or write to enterprise systems.",
            "Search covers indexed evidence in the selected analytical scope and shared references; missing source records can change the conclusion.",
        ])
        result = {"request_id": request_id, "mode": mode, "answer": answer, "claims": claims,
                  "citations": citations, "limitations": list(dict.fromkeys(limitations))[:10],
                  "provider": self.config.provider, "model": self.config.model or None,
                  "generated_at": utc_now(), "fallback_reason": error.code if error else None,
                  "project": retrieved["project"] or "portfolio", "prompt_version": PROMPT_VERSION}
        self._record(request_id, "chat", mode, len(passages), len(claims), started, error.code if error else None, usage)
        return result

    def review_document(self, identifier: str, project: str = "") -> dict:
        doc = self.store.get_document(identifier)
        if not doc:
            raise KeyError("Document not found.")
        project = "" if project in {"portfolio", "all"} else project
        if not _fits_scope(doc, project):
            raise ValueError("The target document is outside the selected analytical scope.")
        request_id, started = uuid.uuid4().hex, time.monotonic()
        detail = self.store.document_chunks(identifier, limit=max(2, self.config.max_passages // 2))
        passages = [self._passage(doc, chunk, "invoice amount purchase order scope amendment rate approval") for chunk in detail["chunks"]]
        target_text = "\n".join(p["text"] for p in passages)
        related_terms = re.findall(r"(?:purchase\s+order|\bPO\b|invoice\s*(?:number|no\.?|#))\s*[:#-]?\s*([A-Z0-9][A-Z0-9-]{4,30})", target_text, re.I)
        queries = list(dict.fromkeys(related_terms))[:2] + ["amendment rate approval supporting scope"]
        for query in queries:
            found, _ = self._search_passages(query, project)
            passages.extend(found)
        passages = self._pack(passages)
        limitations = ["Candidates are AI-assisted hypotheses for review, not confirmed violations or verified financial exposure.",
                       "Only the bounded indexed excerpts were reviewed; the rest of the file and other source records may change the interpretation."]
        result = {"request_id": request_id, "document_id": doc["id"], "source_id": identifier,
                  "mode": "unavailable", "findings": [], "limitations": limitations,
                  "provider": self.config.provider, "generated_at": utc_now(), "prompt_version": PROMPT_VERSION}
        error, usage = None, {}
        if not detail["chunks"]:
            result["mode"] = "insufficient_evidence"
            limitations.insert(0, "No searchable target text is available. Inspect the original or provide reviewed OCR.")
        else:
            payload = {"target_document": {"source_id": identifier, "filename": doc["filename"]},
                       "evidence": [{key: p[key] for key in ("evidence_id", "source_id", "filename", "locator", "text", "project", "document_kind", "source_warnings")}
                                    for p in passages]}
            try:
                output, usage = self._generate(REVIEW_SYSTEM, payload, ReviewOutput, "candidate_review")
                allowed = {p["evidence_id"]: p for p in passages}
                findings = []
                for finding in output.findings:
                    text = " ".join([finding.title, finding.description, finding.expected or "", finding.observed or "", *finding.next_steps])
                    uses = self._validate_uses(finding.evidence, allowed, text=text)
                    if not any(passage["document_id"] == doc["id"] for passage, _ in uses):
                        raise ModelFailure("citation_validation")
                    evidence = [self._citation(passage, quote, f"C{index + 1}") for index, (passage, quote) in enumerate(uses)]
                    digest = hashlib.sha256(json.dumps({"document": doc["id"], "category": finding.category,
                                                        "quotes": sorted((e["source_id"], e["locator"], e["quote"]) for e in evidence)},
                                                       sort_keys=True).encode()).hexdigest()[:24]
                    findings.append({"candidate_key": digest, "title": finding.title,
                                     "description": finding.description, "category": finding.category,
                                     "severity": finding.severity, "expected": finding.expected,
                                     "observed": finding.observed, "evidence": evidence,
                                     "next_steps": [step[:800] for step in finding.next_steps],
                                     "methodology": "llm_assisted", "certainty": "suspected",
                                     "financial_impact": None, "amount": None, "amount_cents": None,
                                     "provider": self.config.provider, "model": self.config.model,
                                     "prompt_version": PROMPT_VERSION})
                result["mode"] = "llm_assisted"
                result["findings"] = findings
                self._model_outcome(None)
            except ModelFailure as exc:
                error = exc
                limitations.insert(0, str(exc))
                self._model_outcome(exc)
        result["fallback_reason"] = error.code if error else None
        self._record(request_id, "document_review", result["mode"], len(passages), len(result["findings"]), started,
                     error.code if error else None, usage)
        return result

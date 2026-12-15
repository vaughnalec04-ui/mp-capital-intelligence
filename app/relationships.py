"""Source-backed relationship views; shared identifiers never establish duplicate payment."""
from __future__ import annotations

from typing import Any
import re


def _ids(record: dict) -> set[str]:
    return {str(record[k]) for k in ("id", "source_id") if record.get(k)}


def _rows(record: dict) -> tuple[int, int] | None:
    if isinstance(record.get("row_start"), int):
        return record["row_start"], record.get("row_end") or record["row_start"]
    match = re.search(r"\brows?\s+(\d+)(?:\s*[-–]\s*(\d+))?", str(record.get("locator", "")), re.I)
    return (int(match[1]), int(match[2] or match[1])) if match else None


def _supports_member(evidence: dict, members: list[dict], invoices: list[dict]) -> bool:
    source_id = str(evidence.get("source_id", ""))
    candidates = [record for record in members if source_id in _ids(record)]
    if not candidates:
        return False
    # A shared export is not sufficient to tie every finding to every invoice.
    # Match exact row ranges where records share a source document.
    source_records = [record for record in invoices if str(record.get("source_id")) == source_id]
    if len(source_records) <= 1 or source_id in {str(record.get("id")) for record in candidates}:
        return True
    evidence_rows = _rows(evidence)
    if evidence_rows is None:
        return False
    for record in candidates:
        locators = [record, *record.get("evidence", [])]
        for locator in locators:
            record_rows = _rows(locator)
            if record_rows and max(evidence_rows[0], record_rows[0]) <= min(evidence_rows[1], record_rows[1]):
                if not evidence.get("sheet") or not locator.get("sheet") or evidence["sheet"] == locator["sheet"]:
                    return True
    return False


def invoice_investigation(snapshot: dict, identifier: str) -> dict[str, Any] | None:
    invoices = snapshot.get("invoices", [])
    target = next((i for i in invoices if str(i.get("id")) == identifier), None)
    if target is None:
        matches = [i for i in invoices if str(i.get("source_id")) == identifier]
        target = matches[0] if len(matches) == 1 else None
    if target is None:
        return None
    number = str(target.get("invoice_number", "")).strip().casefold()
    members = [i for i in invoices if (number and str(i.get("invoice_number", "")).strip().casefold() == number)
               or i is target]
    members.sort(key=lambda i: (str(i.get("date") or ""), bool(i.get("selected")), str(i.get("source_id") or "")))
    source_ids = set().union(*[_ids(i) for i in members])
    findings = [f for f in snapshot.get("findings", [])
                if any(_supports_member(e, members, invoices) for e in f.get("evidence", []))]
    linked_ids = {str(e["source_id"]) for f in findings for e in f.get("evidence", []) if e.get("source_id")}
    documents = {str(d.get("id") or d.get("source_id")): d for d in snapshot.get("documents", [])}
    related = []
    for sid in sorted(linked_ids - source_ids):
        doc = documents.get(sid, {})
        locators = list(dict.fromkeys(e.get("locator", "") for f in findings for e in f.get("evidence", [])
                                     if str(e.get("source_id")) == sid))
        related.append({"source_id": sid, "filename": doc.get("name") or doc.get("filename") or sid,
                        "relationship": "Cited in a reviewed finding concerning this invoice family",
                        "locators": locators})
    return {"invoice": target, "members": members, "findings": findings, "related_documents": related,
            "relationship_basis": "Exact recorded invoice number. Different scopes, credits and revisions remain separate records.",
            "limits": ["Version selection is provisional until reconciled to AP.",
                       "Shared invoice numbers or receipts do not establish duplicate payment.",
                       "Findings on shared exports require an overlapping row reference before they are linked to an invoice.",
                       "Invoice-reported PO balances are dated source statements, not the current authoritative SAP balance."],
            "snapshot_id": snapshot.get("meta", {}).get("id"), "external_payment_status": "not_connected"}


def document_relationships(snapshot: dict, identifier: str) -> dict[str, Any]:
    documents = snapshot.get("documents", [])
    doc = next((d for d in documents if identifier in _ids(d)), None)
    source_ids = _ids(doc) if doc else {identifier}
    invoices = [i for i in snapshot.get("invoices", []) if bool(_ids(i) & source_ids)]
    findings = [f for f in snapshot.get("findings", [])
                if any(str(e.get("source_id", "")) in source_ids for e in f.get("evidence", []))]
    return {"source_id": identifier, "invoices": invoices, "findings": findings,
            "basis": "Explicit source references in the reviewed snapshot; uploaded associations are separately labeled."}

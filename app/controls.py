"""Bounded, deterministic checks on explicitly structured invoice evidence.

This module never calls a model or writes financial systems.  It deliberately
does not infer missing totals, contractual approval, attendance, or payment.
Inputs are indexed text with stable source locations.  Results are provisional
review observations, and monetary arithmetic uses Decimal and integer cents.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import re
from typing import Any

CONTROL_VERSION = "invoice-controls-v1"
MAX_ANALYSIS_ROWS = 50_000
MAX_AMOUNT = Decimal("1000000000000")


def number(value: Any) -> Decimal | None:
    """Parse a complete financial number; reject NaN, infinity and prose."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() and abs(value) <= MAX_AMOUNT else None
    raw = str(value).strip().replace("\u2212", "-")
    negative = raw.startswith("(") and raw.endswith(")")
    if negative:
        raw = raw[1:-1].strip()
    raw = re.sub(r"^(?:USD\s*|\$\s*)", "", raw, flags=re.I)
    if negative and raw.startswith(("-", "+")):
        return None
    if not re.fullmatch(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,8})?", raw):
        return None
    try:
        result = Decimal(raw.replace(",", ""))
        if negative:
            result = -result
        return result if result.is_finite() and abs(result) <= MAX_AMOUNT else None
    except InvalidOperation:
        return None


def cents(value: Any) -> int | None:
    parsed = number(value)
    return None if parsed is None else int((parsed * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money(value: int | None) -> str:
    return "Not supplied" if value is None else f"{Decimal(value) / 100:,.2f}"


def normalized(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def iso_date(value: Any) -> str | None:
    raw = str(value or "").strip()
    try:
        return date.fromisoformat(raw).isoformat()
    except (ValueError, TypeError):
        return None


def source_evidence(document: dict, chunk: dict, quote: str | None = None,
                    locator: str | None = None) -> dict:
    text = str(chunk.get("text") or "")
    passage = str(quote or text[:1500])
    # Caller may narrow the locator, but never manufacture the quoted content.
    if passage not in text:
        passage = text[:1500]
    return {"source_id": document.get("source_id") or document["id"],
            "document_id": document["id"], "filename": document.get("filename", ""),
            "locator": locator or chunk.get("locator", "Indexed passage"),
            "quote": passage[:2500], "kind": "source"}


ALIASES = {
    "invoice_number": {"invoicenumber", "invoiceno", "invoice", "creditnotenumber", "creditnoteno"},
    "invoice_id": {"invoiceid"},
    "supplier": {"supplier", "vendor", "contractor", "suppliername", "vendorname"},
    "po": {"po", "ponumber", "purchaseorder", "purchaseordernumber", "purchaseorderno"},
    "contract": {"contract", "contractid", "contractnumber", "agreement", "agreementid"},
    "project": {"projectid"},
    "project_name": {"project", "projectname"},
    "currency": {"currency", "currencycode"},
    "revision": {"revision", "version", "revisionnumber"},
    "invoice_date": {"invoicedate", "issuedate"},
    "period_start": {"periodstart", "servicestart", "serviceperiodstart"},
    "period_end": {"periodend", "serviceend", "serviceperiodend"},
    "work_date": {"workdate", "servicedate", "timesheetdate"},
    "invoice_total": {"invoicetotal", "currentinvoiceamount", "amountdue", "totaldue", "totalamountdue"},
    "subtotal": {"subtotal", "invoicesubtotal"},
    "tax": {"tax", "taxamount", "salestax"},
    "freight": {"freight", "shipping", "shippingamount"},
    "credits": {"credits", "creditamount"},
    "line_number": {"linenumber", "line", "lineid"},
    "record_id": {"recordid"},
    "description": {"description", "linedescription", "itemdescription"},
    "amount": {"amount", "lineamount", "extendedamount", "extendedcost"},
    "hours": {"hours", "laborhours", "billablehours"},
    "quantity": {"quantity", "qty"},
    "rate": {"rate", "unitrate", "unitprice", "appliedrate"},
    "role": {"role", "skill", "classification", "laborclassification"},
    "worker_id": {"workerid", "laborid", "employeeid", "personnelid"},
    "approved_hours": {"approvedhours", "documentedapprovedhours"},
    "po_limit": {"polimit", "povalue", "poauthorizedvalue", "approvedpolimit"},
    "po_cumulative": {"pocumulative", "pocumulativecost", "cumulativepocharges"},
    "committed_before": {"committedbefore", "pocommittedbefore", "priorpocharges"},
    "required_documents": {"requireddocuments", "requireddocumentation", "requiredsupport"},
    "provided_documents": {"provideddocuments", "supportprovided", "attachmentsprovided"},
    "effective_from": {"effectivefrom", "effectivestart", "validfrom"},
    "effective_to": {"effectiveto", "effectiveend", "validto"},
    "reference_rate": {"straighttimerate", "contractualrate", "approvedrate", "referencerate"},
    "rate_type": {"ratetype", "ratebucket"},
    "overtime_rate": {"overtimerate"},
    "approval_status": {"approvalstatus", "status"},
    "credit_note": {"creditnote", "iscredit", "credit"},
}
HEADER_LOOKUP = {alias: key for key, aliases in ALIASES.items() for alias in aliases}


def _canonical_headers(cells: dict[str, str]) -> dict[str, str]:
    result = {}
    for column, text in cells.items():
        field = HEADER_LOOKUP.get(normalized(text))
        if field:
            # Ambiguous repeated headers must not silently choose a column.
            if field in result.values():
                return {}
            result[column] = field
    return result


def _indexed_table_rows(document: dict, chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """Read the existing CSV/XLSX text representation, retaining exact row quotes."""
    rows, headers_by_sheet, limitations = [], {}, []
    for chunk in chunks:
        if chunk.get("extraction_method") not in {"csv_text", "workbook_cached_values"}:
            continue
        sheet = chunk.get("sheet") or ""
        for line in str(chunk.get("text", "")).splitlines():
            match = re.match(r"^Row (\d+): (.*)$", line)
            if not match:
                continue
            row_number = int(match.group(1))
            # A cell containing the index separator cannot be reliably recovered.
            pieces = match.group(2).split(" | ")
            cells = {}
            damaged = False
            for piece in pieces:
                cell = re.match(r"^([A-Z]+\d*|C\d+)=(.*)$", piece)
                if not cell:
                    damaged = True
                    break
                if cell.group(1) in cells:
                    damaged = True
                    break
                cells[cell.group(1)] = cell.group(2)
            if damaged:
                limitations.append("An indexed table row contains an ambiguous separator; its values were not evaluated.")
                continue
            headers = _canonical_headers(cells)
            if headers and ("invoice_number" in headers.values() or
                            {"role", "reference_rate"} <= set(headers.values())):
                headers_by_sheet[sheet] = headers
                continue
            headers = headers_by_sheet.get(sheet)
            if not headers:
                continue
            values = {field: cells.get(column, "").strip() for column, field in headers.items()}
            if not any(values.values()):
                continue
            locator = f"{sheet} · rows {row_number}–{row_number}" if sheet else f"Row {row_number}"
            ev = source_evidence(document, chunk, line, locator)
            rows.append({"values": values, "evidence": ev, "row": row_number})
            if len(rows) >= MAX_ANALYSIS_ROWS:
                limitations.append(f"Structured control limit reached at {MAX_ANALYSIS_ROWS:,} rows; coverage is partial.")
                return rows, limitations
    return rows, limitations


def _labelled_fields(document: dict, chunks: list[dict]) -> tuple[dict, list[str]]:
    found: dict[str, list[dict]] = defaultdict(list)
    for chunk in chunks:
        if chunk.get("extraction_method") in {"csv_text", "workbook_cached_values"}:
            continue
        lines = str(chunk.get("text", "")).splitlines()
        for index, line in enumerate(lines):
            match = re.fullmatch(r"\s*([A-Za-z][A-Za-z .#/_-]{1,45})\s*:\s*(.*?)\s*", line)
            if not match:
                continue
            field = HEADER_LOOKUP.get(normalized(match.group(1)))
            if not field:
                continue
            value = match.group(2)
            quote = line
            if not value and index + 1 < len(lines):
                value = lines[index + 1].strip()
                quote += "\n" + lines[index + 1]
            if not value or len(value) > 1200:
                continue
            ev = source_evidence(document, chunk, quote)
            if chunk.get("extraction_method") == "plain_text":
                start = int(chunk.get("row_start") or 1) + index
                ev["locator"] = f"Lines {start}–{start + quote.count(chr(10))}"
            found[field].append({"value": value, "evidence": ev})
    result, limitations = {}, []
    for field, candidates in found.items():
        distinct = {c["value"] for c in candidates}
        if len(distinct) == 1:
            result[field] = candidates[0]
        else:
            limitations.append(f"Conflicting labelled {field.replace('_', ' ')} values require review; no controlling value was selected.")
    return result, limitations


def _truth(value: Any) -> bool:
    return str(value or "").strip().casefold() in {"true", "yes", "1", "credit", "credit note"}


def extract_invoice_evidence(document: dict, chunks: list[dict], context: dict | None = None) -> dict:
    """Extract only known, explicitly labelled or column-mapped structures."""
    context = context or {}
    table_rows, limitations = _indexed_table_rows(document, chunks)
    labelled, more_limits = _labelled_fields(document, chunks)
    limitations.extend(more_limits)
    references = []
    invoice_groups: dict[tuple, dict] = {}
    for row in table_rows:
        values, ev = row["values"], row["evidence"]
        if values.get("role") and values.get("reference_rate") and not values.get("invoice_number"):
            # User associations help catalog navigation; they are not evidence
            # that a rate schedule governs a particular contract or purchase order.
            references.append({**values, "evidence": ev, "scope_basis": "source_fields"})
            continue
        invoice_number = values.get("invoice_number")
        if not invoice_number:
            continue
        key = (values.get("supplier", ""), invoice_number, values.get("revision", ""),
               values.get("po", ""), values.get("project") or values.get("project_name", ""))
        invoice = invoice_groups.setdefault(key, {"fields": {}, "line_items": [], "evidence": [],
                                                  "source_id": ev["source_id"], "document_id": document["id"],
                                                  "filename": document.get("filename", ""), "structure": "indexed_table"})
        for field in ("invoice_number", "supplier", "po", "contract", "project", "project_name", "currency", "revision", "invoice_date",
                      "period_start", "period_end", "invoice_total", "subtotal", "tax", "freight", "credits",
                      "po_limit", "po_cumulative", "committed_before", "required_documents", "provided_documents", "credit_note"):
            if values.get(field):
                old = invoice["fields"].get(field)
                if old and old["value"] != values[field]:
                    invoice.setdefault("conflicting_fields", []).append(field)
                else:
                    invoice["fields"][field] = {"value": values[field], "evidence": ev}
        if any(values.get(f) for f in ("line_number", "description", "hours", "quantity")):
            invoice["line_items"].append({**values, "evidence": ev})
        if len(invoice["evidence"]) < 12:
            invoice["evidence"].append(ev)
    if not invoice_groups and labelled.get("invoice_number"):
        invoice_groups[("labelled",)] = {"fields": labelled, "line_items": [],
                                        "evidence": [v["evidence"] for v in labelled.values()][:12],
                                        "source_id": document.get("source_id") or document["id"],
                                        "document_id": document["id"], "filename": document.get("filename", ""),
                                        "structure": "labelled_fields"}
    invoices = list(invoice_groups.values())
    for invoice in invoices:
        for field in set(invoice.pop("conflicting_fields", [])):
            invoice["fields"].pop(field, None)
            limitations.append(f"Conflicting {field.replace('_', ' ')} values within an invoice were excluded from calculation.")
        raw = {k: v["value"] for k, v in invoice["fields"].items()}
        invoice.update({k: raw.get(k, "") for k in ("invoice_number", "supplier", "po", "contract", "project", "currency", "revision",
                                                   "invoice_date", "period_start", "period_end")})
        invoice["project"] = invoice["project"] or raw.get("project_name", "")
        invoice["credit_note"] = _truth(raw.get("credit_note")) or "credit" in invoice["revision"].casefold()
        invoice["amount_cents"] = cents(raw.get("invoice_total"))
        invoice["identity"] = hashlib.sha256(repr((invoice["supplier"], invoice["invoice_number"],
                                                  invoice["revision"], invoice["po"], invoice["project"])).encode()).hexdigest()[:20]
    fields = [{"name": k, "label": k.replace("_", " ").capitalize(), "value": v["value"], "evidence": v["evidence"]}
              for k, v in (invoices[0]["fields"] if len(invoices) == 1 else labelled).items()]
    if len(invoices) > 1:
        limitations.append("This source contains multiple invoice records; each invoice is evaluated separately.")
    if not invoices:
        limitations.append("No supported invoice structure was identified. Indexed source text remains searchable; financial checks were not inferred.")
    if document.get("metadata", {}).get("ocr_required_pages"):
        limitations.append("Some pages still require OCR or visual review; automated control coverage is incomplete.")
    if document.get("metadata", {}).get("supplied_ocr_pages"):
        limitations.append("Supplied OCR is a transcription. Any extracted financial values require comparison with the original.")
    return {"fields": fields, "invoices": invoices, "references": references,
            "limitations": list(dict.fromkeys(limitations)), "structured_rows": len(table_rows)}


CONTROL_TITLES = {
    "invoice_arithmetic": "Invoice total and line arithmetic",
    "contractual_rates": "Applicable contractual rate reference",
    "duplicate_invoice": "Invoice identity and version comparison",
    "po_overrun": "Document-reported purchase order limit",
    "labor_hours": "Recorded labor hours and stated approval",
    "required_documentation": "Explicitly required supporting documents",
}


def _field(invoice: dict, name: str) -> Any:
    return invoice.get("fields", {}).get(name, {}).get("value")


def _field_evidence(invoice: dict, *names: str) -> list[dict]:
    return [invoice["fields"][name]["evidence"] for name in names if name in invoice.get("fields", {})]


def _candidate(rule: str, invoice: dict, title: str, description: str, evidence: list[dict], *,
               expected: str | None = None, observed: str | None = None, amount_cents: int | None = None,
               severity: str = "medium", subject: str = "invoice", determination: str = "suspected",
               amount_label: str = "Calculated difference; payment, entitlement and recovery are not established") -> dict:
    currency = str(invoice.get("currency") or "").strip().upper()
    if amount_cents is not None and currency != "USD":
        # The current portfolio is denominated in USD. A numeric difference in
        # an unstated/other currency cannot silently become dollar exposure.
        amount_cents = None
        amount_label = "Numeric difference shown in expected/observed values; USD financial impact is not established"
    fingerprint = hashlib.sha256(repr((CONTROL_VERSION, rule, invoice.get("document_id"), invoice.get("identity"),
                                      subject, expected, observed)).encode()).hexdigest()
    unique = {repr((e.get("source_id"), e.get("locator"), e.get("quote"))): e for e in evidence}
    return {"fingerprint": fingerprint, "rule_id": rule, "title": title, "description": description,
            "severity": severity, "project": invoice.get("project") or "portfolio",
            "method": "deterministic", "methodology": f"{CONTROL_VERSION}: {CONTROL_TITLES[rule]}. Uses explicit source values; no model call.",
            "determination": determination, "amount_cents": amount_cents, "currency": currency or None,
            "amount_label": amount_label if amount_cents is not None or "Numeric difference" in amount_label else "Financial impact is not established",
            "expected": expected, "observed": observed, "evidence": list(unique.values()),
            "invoice_number": invoice.get("invoice_number"), "document_id": invoice.get("document_id"),
            "next_steps": ["Inspect the cited originals and confirm that the compared records have the same scope and applicable period.",
                           "Record the explanation or obtain the missing authoritative evidence before treating this as a contractual violation."],
            "category": CONTROL_TITLES[rule]}


def evaluate_controls(extraction: dict, *, prior_invoices: list[dict] | None = None,
                      rate_references: list[dict] | None = None) -> dict:
    """Return evaluated/not-evaluated controls and reproducible review candidates."""
    prior_invoices = prior_invoices or []
    rate_references = rate_references or []
    candidates, checks = [], {rule: {"id": rule, "title": title, "status": "not_evaluated", "evaluated": 0,
                                   "flagged": 0, "not_evaluated": 0, "detail": [], "evidence": []}
                            for rule, title in CONTROL_TITLES.items()}

    def checked(rule: str, detail: str, evidence: list[dict], candidate: dict | None = None):
        control = checks[rule]
        control["evaluated"] += 1
        control["detail"].append(detail)
        control["evidence"].extend(evidence[:2])
        if candidate:
            candidates.append(candidate)
            control["flagged"] += 1
        control["status"] = "flagged" if control["flagged"] else "passed"

    def skipped(rule: str, reason: str):
        checks[rule]["not_evaluated"] += 1
        checks[rule]["detail"].append(reason)

    for invoice in extraction["invoices"]:
        label = invoice["invoice_number"]
        fields = invoice["fields"]
        lines = invoice["line_items"]
        total = invoice.get("amount_cents")
        amounts = [cents(line.get("amount")) for line in lines]
        subtotal = cents(_field(invoice, "subtotal"))
        extras = {k: cents(_field(invoice, k)) for k in ("tax", "freight", "credits")}
        if subtotal is not None and lines:
            if all(amount is not None for amount in amounts):
                line_total = sum(amounts)
                difference = subtotal - line_total
                ev = _field_evidence(invoice, "subtotal") + [line["evidence"] for line in lines]
                candidate = _candidate("invoice_arithmetic", invoice, "Stated subtotal differs from the supplied line amounts",
                                       f"Invoice {label} states subtotal {money(subtotal)}; its supplied structured line amounts sum to {money(line_total)}. "
                                       "Confirm that the extract contains all lines and any separately stated adjustment.", ev,
                                       expected=money(line_total), observed=money(subtotal), amount_cents=difference,
                                       subject="subtotal") if abs(difference) > 1 else None
                checked("invoice_arithmetic", f"{label}: supplied line amounts compared with the stated subtotal.", ev, candidate)
            else:
                skipped("invoice_arithmetic", f"{label}: some structured line amounts are absent or invalid; subtotal-to-lines reconciliation was not completed.")
        if total is not None and (subtotal is not None or (lines and all(a is not None for a in amounts))):
            base = subtotal if subtotal is not None else sum(amounts)
            if any(_field(invoice, key) is not None and value is None for key, value in extras.items()):
                skipped("invoice_arithmetic", f"{label}: a declared adjustment could not be parsed.")
            else:
                # Credits are a stated reduction. Negative credit notes keep their signed total/lines.
                expected_total = base + (extras["tax"] or 0) + (extras["freight"] or 0) - abs(extras["credits"] or 0)
                ev = _field_evidence(invoice, "invoice_total", "subtotal", "tax", "freight", "credits")
                if subtotal is None:
                    ev += [line["evidence"] for line in lines]
                diff = total - expected_total
                candidate = _candidate("invoice_arithmetic", invoice, "Invoice total differs from its stated components",
                                       f"Invoice {label} states {money(total)}; the supplied components sum to {money(expected_total)}. "
                                       "A separately disclosed adjustment or missing component may explain the difference.", ev,
                                       expected=money(expected_total), observed=money(total), amount_cents=diff,
                                       severity="high" if abs(diff) >= 100000 else "medium", subject="total") if abs(diff) > 1 else None
                checked("invoice_arithmetic", f"{label}: signed components compared to the stated total, with a one-cent rounding tolerance.", ev, candidate)
        else:
            skipped("invoice_arithmetic", f"{label}: a stated invoice total and complete structured components are required for cross-footing.")
        for index, line in enumerate(lines, 1):
            if line.get("hours") and line.get("quantity") and number(line["hours"]) != number(line["quantity"]):
                skipped("invoice_arithmetic", f"{label}, line {index}: hours and quantity disagree; the billed quantity basis is ambiguous.")
                continue
            quantity = number(line.get("hours") or line.get("quantity"))
            rate, amount = number(line.get("rate")), cents(line.get("amount"))
            if quantity is None or rate is None or amount is None:
                skipped("invoice_arithmetic", f"{label}, line {index}: an explicit quantity, rate and amount are required for line extension.")
                continue
            expected_amount = cents(quantity * rate)
            if expected_amount is None:
                skipped("invoice_arithmetic", f"{label}, line {index}: quantity × rate exceeds the bounded calculation range.")
                continue
            if invoice["credit_note"]:
                expected_amount = -abs(expected_amount)
            diff = amount - expected_amount
            ev = [line["evidence"]]
            candidate = _candidate("invoice_arithmetic", invoice, "Line extension differs from quantity × stated rate",
                                   f"Invoice {label}, line {line.get('line_number') or index}: quantity × rate is {money(expected_amount)} "
                                   f"and the stated line amount is {money(amount)}. Verify discounts, premiums and allocation scope.", ev,
                                   expected=money(expected_amount), observed=money(amount), amount_cents=diff,
                                   subject=f"line-{index}") if abs(diff) > 1 else None
            checked("invoice_arithmetic", f"{label}, line {index}: explicit quantity × rate compared to signed amount.", ev, candidate)

        for index, line in enumerate(lines, 1):
            role, applied = line.get("role"), number(line.get("rate"))
            start = iso_date(line.get("work_date") or invoice.get("period_start"))
            end = iso_date(line.get("work_date") or invoice.get("period_end"))
            if not role or applied is None or not start or not end or start > end:
                skipped("contractual_rates", f"{label}, line {index}: structured role, rate and an unambiguous service period are required.")
                continue
            if line.get("hours") and line.get("quantity") and number(line["hours"]) != number(line["quantity"]):
                skipped("contractual_rates", f"{label}, line {index}: hours and quantity disagree; no hourly-rate exposure was inferred.")
                continue
            rate_type = normalized(line.get("rate_type"))
            if rate_type not in {"ot", "overtime", "straighttime", "regular", "st"}:
                skipped("contractual_rates", f"{label}, line {index}: the rate bucket is not explicitly identified; straight time is not assumed.")
                continue
            eligible = []
            for ref in rate_references:
                status = ref.get("approval_status", "").casefold()
                if not re.search(r"\bapproved\b", status) or re.search(r"\b(not|draft|pending|sent|unsigned|unapproved)\b", status):
                    continue
                if normalized(ref.get("role")) != normalized(role):
                    continue
                lower, upper = iso_date(ref.get("effective_from")), iso_date(ref.get("effective_to"))
                if not lower or not upper or not (lower <= start <= end <= upper):
                    continue
                scope_matches = False
                conflict = False
                for key in ("contract", "po", "supplier"):
                    actual_scope = line.get(key) or invoice.get(key)
                    ref_scope = ref.get(key)
                    if actual_scope and ref_scope:
                        if normalized(actual_scope) != normalized(ref_scope):
                            conflict = True
                        elif key in {"contract", "po"}:
                            scope_matches = True
                if conflict or not scope_matches:
                    continue
                ref_currency = str(ref.get("currency") or "").upper()
                invoice_currency = str(invoice.get("currency") or "").upper()
                if not ref_currency or not invoice_currency or ref_currency != invoice_currency:
                    continue
                reference_value = ref.get("overtime_rate") if rate_type in {"ot", "overtime"} else ref.get("reference_rate") if rate_type in {"straighttime", "regular", "st"} else None
                expected_rate = number(reference_value)
                if expected_rate is not None and expected_rate >= 0:
                    eligible.append((ref, expected_rate))
            if len(eligible) != 1:
                skipped("contractual_rates", f"{label}, line {index}: no unique approved, effective, contract/PO-scoped rate reference was established.")
                continue
            ref, expected_rate = eligible[0]
            quantity = number(line.get("hours"))
            difference = cents((applied - expected_rate) * quantity) if quantity is not None else None
            ev = [line["evidence"], ref["evidence"]]
            candidate = _candidate("contractual_rates", invoice, "Applied rate differs from the applicable reference",
                                   f"Invoice {label}, {role}: applied rate {applied} differs from the uniquely matched source rate {expected_rate}. "
                                   "Source-recorded approval and scope still require contractual review.", ev,
                                   expected=str(expected_rate), observed=str(applied), amount_cents=difference,
                                   subject=f"rate-{index}") if abs(applied - expected_rate) > Decimal("0.011") else None
            checked("contractual_rates", f"{label}, line {index}: unique role, contract/PO and service-date match; 0.011 per-hour tolerance.", ev, candidate)
        if not lines:
            skipped("contractual_rates", f"{label}: structured role/rate/service dates and an approved scoped reference are required.")

        identity_complete = bool(invoice.get("supplier") and invoice.get("invoice_number") and (invoice.get("po") or invoice.get("contract")))
        if not identity_complete:
            skipped("duplicate_invoice", f"{label}: supplier, invoice number and PO/contract identity are required; equal amounts alone are insufficient.")
        else:
            compared = []
            for other in prior_invoices:
                if other.get("document_id") == invoice["document_id"]:
                    continue
                if normalized(other.get("supplier")) != normalized(invoice["supplier"]) or normalized(other.get("invoice_number")) != normalized(label):
                    continue
                scope = "po" if invoice.get("po") else "contract"
                if not other.get(scope) or normalized(other[scope]) != normalized(invoice[scope]):
                    continue
                compared.append(other)
                if normalized(other.get("revision") or "original") != normalized(invoice.get("revision") or "original") or bool(other.get("credit_note")) != invoice["credit_note"]:
                    skipped("duplicate_invoice", f"{label}: a related revision or credit exists; version/credit relationships require review, not a duplicate-payment conclusion.")
                    continue
                ev = invoice["evidence"][:2] + other.get("evidence", [])[:2]
                candidate = _candidate("duplicate_invoice", invoice, "A matching invoice identity exists in another source",
                                       f"Supplier, invoice number and {scope.upper()} match a separately indexed source with the same stated revision. "
                                       "This is a suspected duplicate submission; no payment duplication is established.", ev,
                                       expected="One selected invoice version per supported obligation",
                                       observed=f"Matching identity in {other.get('filename') or other.get('source_id')}",
                                       subject=f"duplicate-{other.get('document_id') or other.get('source_id')}")
                checked("duplicate_invoice", f"{label}: exact normalized supplier/invoice/{scope}/revision match in a distinct source.", ev, candidate)
            if not compared:
                checked("duplicate_invoice", f"{label}: no matching identity in {len(prior_invoices)} previously analyzed structured invoice records; AP is not connected.", invoice["evidence"][:1])

        limit = cents(_field(invoice, "po_limit"))
        cumulative = cents(_field(invoice, "po_cumulative"))
        prior = cents(_field(invoice, "committed_before"))
        if cumulative is None and prior is not None and total is not None:
            cumulative = prior + total
        if invoice.get("po") and limit is not None and cumulative is not None:
            diff = cumulative - limit
            ev = _field_evidence(invoice, "po", "po_limit", "po_cumulative", "committed_before", "invoice_total")
            candidate = _candidate("po_overrun", invoice, "Document-reported cumulative charges exceed the stated PO limit",
                                   f"The supplied values for PO {invoice['po']} give cumulative charges of {money(cumulative)} "
                                   f"against a stated limit of {money(limit)}. A dated authoritative SAP balance is still required.", ev,
                                   expected=f"At or below {money(limit)}", observed=money(cumulative), amount_cents=diff,
                                   severity="high", amount_label="Difference against the document-reported PO limit; not an established loss") if diff > 1 else None
            checked("po_overrun", f"{label}: same-document PO identity, explicit cumulative/prior charges and limit compared.", ev, candidate)
        else:
            skipped("po_overrun", f"{label}: same-scope PO limit and cumulative/prior charges are not both supplied.")

        for index, line in enumerate(lines, 1):
            observed_hours, approved = number(line.get("hours")), number(line.get("approved_hours"))
            if observed_hours is None or approved is None:
                skipped("labor_hours", f"{label}, line {index}: comparable recorded and explicitly approved hours were not both supplied.")
                continue
            ev = [line["evidence"]]
            candidate = _candidate("labor_hours", invoice, "Recorded hours exceed the explicitly stated approved hours",
                                   f"Invoice {label}, line {index} records {observed_hours} hours against {approved} stated approved hours. "
                                   "Confirm the approval record and time-entry scope before concluding a violation.", ev,
                                   expected=str(approved), observed=str(observed_hours), subject=f"hours-{index}") if observed_hours - approved > Decimal("0.01") else None
            checked("labor_hours", f"{label}, line {index}: recorded and explicitly stated approved hours compared.", ev, candidate)
        if not lines:
            skipped("labor_hours", f"{label}: comparable recorded/approved hours are absent; attendance, lunch overrides and productivity are not inferred.")

        required, supplied = _field(invoice, "required_documents"), _field(invoice, "provided_documents")
        if required is not None and supplied is not None:
            split = lambda value: {normalized(p) for p in re.split(r"[,;|]", value) if normalized(p) not in {"", "none", "notprovided", "missing"}}
            missing = split(required) - split(supplied)
            ev = _field_evidence(invoice, "required_documents", "provided_documents")
            candidate = _candidate("required_documentation", invoice, "Explicitly required supporting documents are reported missing",
                                   f"Invoice {label} lists required support that is absent from its supplied-document declaration: {', '.join(sorted(missing))}. "
                                   "This is a source-declared evidence gap, not proof that the support does not exist elsewhere.", ev,
                                   expected=required, observed=supplied) if missing else None
            checked("required_documentation", f"{label}: explicit required/provided document declarations compared; attachment presence was not independently certified.", ev, candidate)
        else:
            skipped("required_documentation", f"{label}: both an applicable required-support declaration and supplied-document declaration are needed.")

    for control in checks.values():
        if not extraction["invoices"]:
            control["detail"] = ["No supported structured invoice was extracted; this control was not evaluated."]
            control["not_evaluated"] = 1
        control["detail"] = " ".join(dict.fromkeys(control["detail"]))[:6000]
        if control["status"] == "passed" and control["not_evaluated"]:
            control["status"] = "partial"
        unique = {repr((e.get("source_id"), e.get("locator"), e.get("quote"))): e for e in control["evidence"]}
        control["evidence"] = list(unique.values())[:8]
        control["coverage"] = f"{control['evaluated']} evaluated; {control['not_evaluated']} not evaluated"
    return {"controls": list(checks.values()), "candidates": candidates,
            "methodology": CONTROL_VERSION,
            "notice": "Deterministic checks on supported explicit fields. Results are provisional observations; reviewed portfolio totals, approvals and payments are unchanged."}

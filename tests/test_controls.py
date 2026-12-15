"""Deterministic review controls on public, wholly fictional input files."""
from __future__ import annotations

import csv
from decimal import Decimal
import io
from pathlib import Path
import tempfile
import unittest

from app.controls import cents, evaluate_controls, extract_invoice_evidence, number
from app.documents import extract_document


def csv_text(rows: list[dict]) -> str:
    output = io.StringIO()
    fields = list(dict.fromkeys(key for row in rows for key in row))
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def extract(self, text: str, filename="invoice.txt", identifier="SYNTH-INVOICE"):
        path = self.root / filename
        path.write_text(text)
        result = extract_document(path, filename)
        document = {"id": identifier, "source_id": identifier, "filename": filename,
                    "format": path.suffix[1:], "metadata": result["metadata"]}
        return extract_invoice_evidence(document, result["chunks"])

    @staticmethod
    def check(result: dict, key: str) -> dict:
        return next(c for c in result["controls"] if c["id"] == key)

    def invoice(self, **changes):
        row = {"invoice_number": "SYNTH-INV-101", "supplier": "Fictional Research EPC", "po": "SYNTH-PO-10",
               "contract": "SYNTH-AGR-1", "project_id": "synthetic", "project": "Synthetic project", "currency": "USD",
               "revision": "original", "period_start": "2026-05-01", "period_end": "2026-05-31",
               "line_number": "1", "record_id": "SYNTH-L1", "role": "Synthetic mechanic",
               "description": "Fictional services", "hours": "20", "rate_type": "straight_time", "rate": "125.00", "amount": "2500.00", "invoice_total": "2500.00"}
        row.update(changes)
        return row

    def test_money_parsing_preserves_cents_and_rejects_nonfinancial_values(self):
        self.assertEqual(cents("$1,234.565"), 123457)
        self.assertEqual(cents("(USD 12.30)"), -1230)
        self.assertEqual(cents(Decimal("0.1") + Decimal("0.2")), 30)
        for value in (True, "NaN", "Infinity", "1e9", "1,23", "12 USD payable", "1 234", "--4", "(-20)", "($-20)", "(+20)"):
            with self.subTest(value=value):
                self.assertIsNone(number(value))

    def test_labelled_crossfoot_is_exact_and_has_source_locations(self):
        text = "Invoice number: SYNTH-INV-1\nSupplier: Fictional Research EPC\nPO: SYNTH-PO-1\nSubtotal: 0.10\nTax: 0.20\nInvoice total: 0.30\n"
        extraction = self.extract(text)
        result = evaluate_controls(extraction)
        self.assertEqual(self.check(result, "invoice_arithmetic")["status"], "passed")
        self.assertEqual(result["candidates"], [])
        fields = {v["name"]: v for v in extraction["fields"]}
        self.assertEqual(fields["invoice_total"]["evidence"]["locator"], "Lines 6–6")
        self.assertEqual(fields["invoice_total"]["evidence"]["quote"], "Invoice total: 0.30")

    def test_crossfoot_difference_is_a_signed_observation_not_savings(self):
        extraction = self.extract("Invoice number: SYNTH-INV-2\nCurrency: USD\nSubtotal: 100.00\nTax: 10.00\nCredits: 5.00\nInvoice total: 110.00\n")
        result = evaluate_controls(extraction)
        candidate = result["candidates"][0]
        self.assertEqual(candidate["amount_cents"], 500)
        self.assertEqual(candidate["expected"], "105.00")
        self.assertEqual(candidate["determination"], "suspected")
        self.assertIn("not established", candidate["amount_label"])
        self.assertTrue(candidate["evidence"])

    def test_table_headers_with_record_ids_and_project_names_remain_parseable(self):
        extraction = self.extract(csv_text([self.invoice()]), "invoice.csv")
        self.assertEqual(len(extraction["invoices"]), 1)
        invoice = extraction["invoices"][0]
        self.assertEqual(invoice["project"], "synthetic")
        self.assertEqual(len(invoice["line_items"]), 1)
        result = evaluate_controls(extraction)
        self.assertEqual(self.check(result, "invoice_arithmetic")["status"], "passed")
        self.assertEqual(self.check(result, "invoice_arithmetic")["evaluated"], 2)

    def test_signed_credit_note_is_not_false_arithmetic_error(self):
        row = self.invoice(invoice_total="-2500.00", amount="-2500.00", revision="credit", credit_note="true")
        extraction = self.extract(csv_text([row]), "credit.csv")
        result = evaluate_controls(extraction)
        self.assertEqual(self.check(result, "invoice_arithmetic")["status"], "passed")
        self.assertFalse(result["candidates"])

    def test_rate_check_requires_unique_effective_approved_same_contract_reference(self):
        extraction = self.extract(csv_text([self.invoice()]), "invoice.csv")
        reference = {"role": "Synthetic mechanic", "contract": "SYNTH-AGR-1", "supplier": "Fictional Research EPC",
                     "effective_from": "2026-01-01", "effective_to": "2026-06-30", "straight_time_rate": "100.00", "approval_status": "Approved", "currency": "USD"}
        refs = self.extract(csv_text([reference]), "rates.csv", "SYNTH-RATES")["references"]
        result = evaluate_controls(extraction, rate_references=refs)
        candidate = next(c for c in result["candidates"] if c["rule_id"] == "contractual_rates")
        self.assertEqual(candidate["amount_cents"], 50000)
        self.assertEqual(len(candidate["evidence"]), 2)
        for changes in ({"approval_status": "Draft — not approved"}, {"contract": "WRONG-CONTRACT"},
                        {"effective_from": "2026-06-01"}, {"effective_to": "2026-05-10"}, {"supplier": "Another supplier"}, {"currency": "EUR"}, {"currency": ""}):
            with self.subTest(changes=changes):
                invalid = self.extract(csv_text([{**reference, **changes}]), "rates.csv", "SYNTH-RATES")["references"]
                checked = evaluate_controls(extraction, rate_references=invalid)
                self.assertEqual(self.check(checked, "contractual_rates")["status"], "not_evaluated")
        ambiguous = evaluate_controls(extraction, rate_references=refs + refs)
        self.assertEqual(self.check(ambiguous, "contractual_rates")["status"], "not_evaluated")

    def test_revision_and_credit_relationships_are_not_duplicate_payment_claims(self):
        first = self.extract(csv_text([self.invoice()]), "first.csv", "SYNTH-FIRST")["invoices"]
        revised = self.extract(csv_text([self.invoice(revision="R1")]), "revision.csv", "SYNTH-REVISION")
        result = evaluate_controls(revised, prior_invoices=first)
        self.assertEqual(self.check(result, "duplicate_invoice")["status"], "not_evaluated")
        self.assertFalse(any(c["rule_id"] == "duplicate_invoice" for c in result["candidates"]))
        identical_identity = self.extract(csv_text([self.invoice(description="A separately supplied copy")]), "second.csv", "SYNTH-SECOND")
        duplicate = evaluate_controls(identical_identity, prior_invoices=first)
        candidate = next(c for c in duplicate["candidates"] if c["rule_id"] == "duplicate_invoice")
        self.assertIsNone(candidate["amount_cents"])
        self.assertIn("no payment duplication", candidate["description"])
        unrelated = self.extract(csv_text([self.invoice(supplier="Unrelated fictional supplier")]), "other.csv", "SYNTH-OTHER")
        self.assertFalse(evaluate_controls(unrelated, prior_invoices=first)["candidates"])

    def test_po_check_needs_same_document_cumulative_values(self):
        base = "Invoice number: SYNTH-INV-3\nCurrency: USD\nPO: SYNTH-PO-3\nPO limit: 1000.00\nInvoice total: 2000.00\n"
        partial = evaluate_controls(self.extract(base))
        self.assertEqual(self.check(partial, "po_overrun")["status"], "not_evaluated")
        complete = evaluate_controls(self.extract(base + "PO cumulative: 1200.00\n"))
        candidate = next(c for c in complete["candidates"] if c["rule_id"] == "po_overrun")
        self.assertEqual(candidate["amount_cents"], 20000)
        self.assertIn("dated authoritative SAP", candidate["description"])

    def test_hours_compare_only_explicit_approval_and_do_not_infer_attendance(self):
        row = self.invoice(hours="10", amount="1250.00", invoice_total="1250.00", approved_hours="8")
        result = evaluate_controls(self.extract(csv_text([row]), "invoice.csv"))
        self.assertEqual(self.check(result, "labor_hours")["status"], "flagged")
        candidate = next(c for c in result["candidates"] if c["rule_id"] == "labor_hours")
        self.assertIsNone(candidate["amount_cents"])
        without_approval = evaluate_controls(self.extract(csv_text([self.invoice(hours="50")]), "no-approval.csv"))
        self.assertEqual(self.check(without_approval, "labor_hours")["status"], "not_evaluated")

    def test_missing_support_requires_explicit_required_and_supplied_declarations(self):
        base = "Invoice number: SYNTH-INV-4\nRequired documents: receipt; delivery record\n"
        partial = evaluate_controls(self.extract(base))
        self.assertEqual(self.check(partial, "required_documentation")["status"], "not_evaluated")
        complete = evaluate_controls(self.extract(base + "Provided documents: receipt\n"))
        self.assertEqual(self.check(complete, "required_documentation")["status"], "flagged")
        self.assertIsNone(next(c for c in complete["candidates"] if c["rule_id"] == "required_documentation")["amount_cents"])

    def test_unknown_or_conflicting_fields_do_not_create_false_passes(self):
        unknown = evaluate_controls(self.extract("Contract language without a supported invoice structure.\n"))
        self.assertTrue(all(c["status"] == "not_evaluated" for c in unknown["controls"]))
        conflict = self.extract("Invoice number: SYNTH-INV-5\nSubtotal: 100.00\nInvoice total: 100.00\nInvoice total: 200.00\n")
        self.assertIsNone(conflict["invoices"][0]["amount_cents"])
        self.assertIn("Conflicting", " ".join(conflict["limitations"]))
        self.assertEqual(self.check(evaluate_controls(conflict), "invoice_arithmetic")["status"], "not_evaluated")

    def test_unknown_or_other_currency_is_not_reported_as_dollar_exposure(self):
        base = "Invoice number: SYNTH-CURRENCY\nSubtotal: 100.00\nInvoice total: 130.00\n"
        for currency_line in ("", "Currency: EUR\n"):
            result = evaluate_controls(self.extract(base + currency_line))
            candidate = result["candidates"][0]
            self.assertEqual(candidate["expected"], "100.00")
            self.assertEqual(candidate["observed"], "130.00")
            self.assertIsNone(candidate["amount_cents"])
            self.assertIn("USD financial impact is not established", candidate["amount_label"])

    def test_stated_subtotal_is_reconciled_with_supplied_lines(self):
        rows = [self.invoice(line_number=str(index), hours="8", rate="100", amount="800", subtotal="1000", invoice_total="1000")
                for index in (1, 2)]
        result = evaluate_controls(self.extract(csv_text(rows), "subtotal.csv"))
        candidate = next(c for c in result["candidates"] if "subtotal differs" in c["title"])
        self.assertEqual(candidate["expected"], "1,600.00")
        self.assertEqual(candidate["observed"], "1,000.00")
        self.assertEqual(candidate["amount_cents"], -60000)

    def test_ambiguous_quantity_basis_does_not_manufacture_exposure(self):
        row = self.invoice(hours="8", quantity="1", rate="100", amount="100", invoice_total="100")
        result = evaluate_controls(self.extract(csv_text([row]), "ambiguous.csv"))
        self.assertFalse(result["candidates"])
        self.assertEqual(self.check(result, "invoice_arithmetic")["status"], "partial")
        self.assertIn("hours and quantity disagree", self.check(result, "invoice_arithmetic")["detail"])

    def test_incomplete_rows_remain_visible_in_control_coverage(self):
        rows = [self.invoice(line_number="1", approved_hours="20"),
                self.invoice(line_number="2", amount="", rate="", role="", approved_hours="")]
        extraction = self.extract(csv_text(rows), "partial.csv")
        self.assertEqual(len(extraction["invoices"][0]["line_items"]), 2)
        result = evaluate_controls(extraction)
        self.assertGreater(self.check(result, "invoice_arithmetic")["not_evaluated"], 0)
        self.assertEqual(self.check(result, "labor_hours")["status"], "partial")
        self.assertEqual(self.check(result, "labor_hours")["evaluated"], 1)
        self.assertEqual(self.check(result, "labor_hours")["not_evaluated"], 1)

    def test_user_associations_cannot_establish_rate_reference_authority(self):
        path = self.root / "unscoped.csv"
        path.write_text(csv_text([{"role": "Synthetic mechanic", "effective_from": "2026-01-01", "effective_to": "2026-06-30",
                                  "straight_time_rate": "100", "approval_status": "Approved", "currency": "USD"}]))
        source = extract_document(path, path.name)
        document = {"id": "SYNTH-UNSCOPED", "source_id": "SYNTH-UNSCOPED", "filename": path.name, "metadata": {}}
        reference = extract_invoice_evidence(document, source["chunks"], {"contract": "SYNTH-AGR-1", "po": "SYNTH-PO-10"})
        self.assertFalse(reference["references"][0].get("contract"))
        invoice = self.extract(csv_text([self.invoice()]), "invoice.csv")
        result = evaluate_controls(invoice, rate_references=reference["references"])
        self.assertEqual(self.check(result, "contractual_rates")["status"], "not_evaluated")


if __name__ == "__main__":
    unittest.main()

"""Persistent investigation and action workflows using only fictional data."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.documents import DocumentStore
from app.operational_routes import register_operational_routes
from app.operations import OperationError, OperationsService


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.documents = DocumentStore(self.root / "data")
        self.snapshot = json.loads((Path(__file__).resolve().parents[1] / "app/data/demo.json").read_text())
        self.baseline = copy.deepcopy(self.snapshot)
        self.app = FastAPI()
        self.service = register_operational_routes(self.app, self.documents, lambda: copy.deepcopy(self.snapshot))
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temporary.cleanup()

    def document(self, text: str, identifier="SYNTH-NEW-1", *, filename="synthetic.txt", kind="invoice", project="cobalt"):
        path = self.root / filename
        path.write_text(text)
        return self.documents.add_document(path, filename, source_id=identifier, kind=kind, project=project)["document"]

    def current_open(self):
        response = self.client.get("/api/exceptions")
        self.assertEqual(response.status_code, 200, response.text)
        return next(value for value in response.json()["exceptions"] if value["status"] == "open")

    def event(self, exception: dict, action: str, **extra):
        return self.client.post(f"/api/exceptions/{exception['id']}/events", json={
            "action": action, "actor": "Fictional reviewer", "reason": "Synthetic investigation explanation.",
            "expected_version": exception["version"], **extra})

    def test_reviewed_explained_cases_are_not_open_or_confirmed_violations(self):
        result = self.client.get("/api/exceptions").json()
        self.assertEqual(result["summary"]["total"], len(self.snapshot["findings"]))
        self.assertTrue(result["summary"]["amounts_are_not_additive"])
        explained = [value for value in result["exceptions"] if value["determination"] == "explained"]
        self.assertTrue(explained)
        self.assertTrue(all(value["status"] == "resolved" for value in explained))
        self.assertTrue(all(value["method"] == "reviewed_snapshot" for value in result["exceptions"]))
        self.assertFalse(any(value["determination"] == "confirmed_violation" for value in result["exceptions"]))
        detail = self.client.get(f"/api/exceptions/{explained[0]['id']}").json()
        self.assertEqual(detail["events"][0]["actor"], "Reviewed snapshot")
        self.assertEqual(self.snapshot, self.baseline)

    def test_assignment_investigation_resolution_and_restart_keep_audit_history(self):
        value = self.current_open()
        assigned = self.event(value, "assign", owner="Fictional procurement lead")
        self.assertEqual(assigned.status_code, 200, assigned.text)
        value = assigned.json()
        self.assertEqual(value["owner"], "Fictional procurement lead")
        value = self.event(value, "investigate").json()
        self.assertEqual(value["status"], "investigating")
        value = self.event(value, "resolve", reason="The supporting source explained the observation; no payment is asserted.").json()
        self.assertEqual(value["status"], "resolved")
        reloaded = OperationsService(self.documents, lambda: copy.deepcopy(self.snapshot)).get_exception(value["id"])
        self.assertEqual(reloaded["version"], 4)
        self.assertEqual([event["action"] for event in reloaded["events"]], ["created", "assign", "investigate", "resolve"])
        self.assertTrue(all(event["created_at"].endswith("Z") for event in reloaded["events"]))
        self.assertEqual(self.snapshot, self.baseline)

    def test_stale_versions_invalid_transitions_and_empty_reasons_are_rejected(self):
        initial = self.current_open()
        current = self.event(initial, "acknowledge").json()
        stale = self.event(initial, "resolve")
        self.assertEqual(stale.status_code, 409)
        invalid = self.event(current, "archive")
        self.assertEqual(invalid.status_code, 409)
        empty = self.event(current, "investigate", reason="   ")
        self.assertEqual(empty.status_code, 422)
        no_owner = self.event(current, "assign")
        self.assertEqual(no_owner.status_code, 422)
        dismissed = self.event(current, "dismiss").json()
        archived = self.event(dismissed, "archive").json()
        self.assertEqual(archived["status"], "archived")
        self.assertEqual(self.event(archived, "assign", owner="Fictional lead").status_code, 409)
        reopened = self.event(archived, "reopen").json()
        self.assertEqual(reopened["status"], "open")
        self.assertNotIn("archive", reopened["allowed_actions"])

    def test_audit_events_are_append_only_through_the_database(self):
        self.current_open()
        with self.service.store.connect() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE operation_events SET actor='changed'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM operation_events")

    def test_dataset_switch_isolates_exceptions_actions_analyses_and_context(self):
        exception = self.current_open()
        doc = self.document("Invoice number: SYNTH-ISOLATED\nCurrency: USD\nSubtotal: 10.00\nInvoice total: 20.00\n")
        self.service.set_document_context(doc["id"], {"contract": "SYNTH-CONTRACT-1"}, "Fictional reviewer")
        self.service.process_document(doc["id"])
        action = self.client.post("/api/actions", json={"type": "request_documents", "exception_id": exception["id"],
                                                        "actor": "Fictional reviewer", "reason": "Need synthetic receipt."}).json()
        self.snapshot["meta"]["id"] = "another-entirely-fictional-dataset"
        self.snapshot["meta"]["mode"] = "actual"  # Fixture remains fictional; this tests mode isolation.
        self.assertEqual(self.client.get(f"/api/exceptions/{exception['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/actions/{action['id']}").status_code, 404)
        self.assertEqual(self.client.get("/api/actions").json()["actions"], [])
        self.assertEqual(self.service.get_analysis(doc["id"])["status"], "not_analyzed")
        self.assertEqual(self.service.get_document_context(doc["id"])["contract"], "")
        old_ids = {exception["id"]}
        self.assertFalse(old_ids.intersection(e["id"] for e in self.client.get("/api/exceptions").json()["exceptions"]))

    def test_local_actions_never_execute_approval_writeback_or_external_delivery(self):
        exception = self.current_open()
        for kind in ("request_documents", "dispute_line", "propose_adjustment", "contractor_response", "escalate", "request_approval"):
            with self.subTest(kind=kind):
                payload = {"type": kind, "exception_id": exception["id"], "actor": "Fictional reviewer",
                           "reason": "Synthetic action for verification.", "details": "A locally recorded fictional response."}
                if kind == "propose_adjustment":
                    payload["amount_cents"] = -12345
                response = self.client.post("/api/actions", json=payload)
                self.assertEqual(response.status_code, 201, response.text)
                action = response.json()
                self.assertFalse(action["executed"])
                self.assertEqual(action["external_status"], "not_sent")
                if kind == "request_approval":
                    self.assertEqual(action["status"], "pending_authorization")
                self.assertEqual(self.client.post(f"/api/actions/{action['id']}/execute").status_code, 409)
                self.assertEqual(self.client.get(f"/api/actions/{action['id']}").json()["events"][0]["actor"], "Fictional reviewer")
        self.assertEqual(self.snapshot, self.baseline)
        self.assertEqual(self.client.post("/api/actions", json={"type": "approve", "actor": "Fictional reviewer", "reason": "Not an available approval."}).status_code, 422)

    def test_action_amount_is_integer_cents_and_targets_must_exist(self):
        exception = self.current_open()
        base = {"type": "propose_adjustment", "exception_id": exception["id"], "actor": "Fictional reviewer", "reason": "Synthetic adjustment."}
        for amount in (True, 1.25, "123", float("inf")):
            if isinstance(amount, float) and amount == float("inf"):
                continue  # HTTP JSON deliberately disallows nonfinite payloads before sending.
            self.assertEqual(self.client.post("/api/actions", json={**base, "amount_cents": amount}).status_code, 422)
        self.assertEqual(self.client.post("/api/actions", json=base).status_code, 422)
        self.assertEqual(self.client.post("/api/actions", json={**base, "exception_id": None, "amount_cents": 100, "invoice_id": "does-not-exist"}).status_code, 404)
        response = self.client.post("/api/actions", json={**base, "type": "flag_invoice", "amount_cents": None})
        self.assertEqual(response.status_code, 201)
        self.assertIn("created_exception_id", response.json())
        self.assertEqual(self.client.get(f"/api/exceptions/{response.json()['created_exception_id']}").json()["method"], "manual")
        saved = self.client.get(f"/api/actions/{response.json()['id']}").json()
        self.assertEqual(saved["created_exception_id"], response.json()["created_exception_id"])

    def test_document_associations_have_history_and_reject_version_cycles(self):
        first = self.document("Fictional source one.", "SYNTH-V1", filename="one.txt")
        second = self.document("Fictional source two.", "SYNTH-V2", filename="two.txt")
        response = self.client.post(f"/api/document-context/{second['id']}", json={"actor": "Fictional reviewer", "contractor": "Fictional EPC",
                                        "contract": "SYNTH-C1", "po": "SYNTH-PO1", "source_system": "sharepoint_export", "version_label": "R1", "supersedes": first["id"]})
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()
        self.assertEqual(value["supersedes"], first["id"])
        self.assertEqual(value["source_system"], "sharepoint_export")
        self.assertEqual(len(value["history"]), 1)
        cycle = self.client.post(f"/api/document-context/{first['id']}", json={"actor": "Fictional reviewer", "supersedes": second["id"]})
        self.assertEqual(cycle.status_code, 422)
        self.assertEqual(self.client.post(f"/api/document-context/{first['id']}", json={"supersedes": first["id"]}).status_code, 422)
        self.assertEqual(self.client.post(f"/api/document-context/{first['id']}", json={"supersedes": "nonexistent"}).status_code, 404)
        self.assertEqual(self.documents.get_document(second["id"])["project"], "cobalt")
        self.assertEqual(self.documents.get_document(second["id"])["kind"], "invoice")

    def test_reviewed_import_provenance_and_batch_context_enrichment(self):
        doc = self.document("Reviewed synthetic reference.", kind="reference")
        self.documents.update_classification(doc["id"], kind="reference", project="cobalt", reviewed={"review_status": "Fictional reviewed source"})
        catalog = self.documents.list_documents()["documents"]
        values = self.service.get_document_contexts(catalog)
        self.assertEqual(values[doc["id"]]["source_system"], "reviewed_import")
        self.assertEqual(values[doc["id"]]["ingestion_source"], "reviewed_import")

    def test_new_analysis_generates_idempotent_source_backed_exceptions_without_changing_snapshot(self):
        doc = self.document("Invoice number: SYNTH-NEW-101\nSupplier: Fictional EPC\nPO: SYNTH-PO-1\nCurrency: USD\nSubtotal: 100.00\nInvoice total: 110.00\n")
        response = self.client.post(f"/api/documents/{doc['id']}/analyze", json={"run_llm": False})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["exceptions_created"], 1)
        self.assertEqual(result["exceptions"][0]["amount_cents"], 1000)
        self.assertEqual(result["exceptions"][0]["evidence"][0]["source_id"], doc["id"])
        self.assertTrue(result["exceptions"][0]["evidence"][0]["locator"].startswith("Lines"))
        again = self.service.process_document(doc["id"])
        self.assertEqual(again["exceptions_created"], 0)
        self.assertEqual(again["exception_ids"], result["exception_ids"])
        self.assertEqual(self.snapshot, self.baseline)
        self.assertFalse(result["snapshot_updated"])
        self.assertTrue(any(c["status"] == "not_evaluated" for c in result["controls"]))

    def test_unsupported_structure_and_changed_original_do_not_report_fake_success(self):
        doc = self.document("An ordinary document with no invoice fields.", kind="supporting")
        result = self.service.process_document(doc["id"])
        self.assertEqual(result["status"], "limited")
        self.assertEqual(result["exceptions"], [])
        self.assertTrue(all(c["status"] == "not_evaluated" for c in result["controls"]))
        path, _ = self.documents.source_path(doc["id"])
        path.write_text("Changed after indexing.")
        failed = self.service.process_document(doc["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["exceptions_created"], 0)

    def test_upload_job_analysis_result_is_persistent_and_no_llm_is_implicitly_called(self):
        doc = self.document("Invoice number: SYNTH-JOB\nCurrency: USD\nSubtotal: 80.00\nInvoice total: 100.00\n")
        class NeverCalled:
            def review_document(self, *args, **kwargs):
                raise AssertionError("No automatic LLM call is permitted")
        self.service.intelligence = NeverCalled()
        job_id = self.documents.create_job()
        self.documents.update_job(job_id, status="completed", documents=[{"id": doc["id"]}], duplicates=[{"id": doc["id"]}])
        result = self.service.process_job(job_id)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["documents"]), 1)
        self.assertEqual(result["exceptions_created"], 1)
        self.assertEqual(self.documents.get_job(job_id)["analysis"], result)

    def test_llm_failure_does_not_prevent_deterministic_review(self):
        doc = self.document("Invoice number: SYNTH-LLM-ERROR\nCurrency: USD\nSubtotal: 80.00\nInvoice total: 100.00\n")
        class BrokenModel:
            def review_document(self, *args, **kwargs):
                raise TimeoutError("A fake timeout with sensitive content must not be echoed")
        self.service.intelligence = BrokenModel()
        result = self.service.process_document(doc["id"], run_llm=True)
        self.assertEqual(result["llm"]["mode"], "unavailable")
        self.assertEqual(result["exceptions_created"], 1)
        self.assertNotIn("sensitive content", json.dumps(result))

    def test_model_candidates_require_valid_exact_evidence_and_never_create_financial_facts(self):
        doc = self.document("Invoice number: SYNTH-LLM\nAmbiguous scope statement for fictional review.\n")
        chunk = self.documents.document_chunks(doc["id"])["chunks"][0]
        class FakeModel:
            def review_document(self, *args, **kwargs):
                base = {"title": "Fictional scope ambiguity", "description": "Review the literal scope statement.",
                        "severity": "high", "category": "scope", "amount_cents": 99999999, "next_steps": ["Inspect the original."],
                        "evidence": [{"source_id": doc["id"], "filename": doc["filename"], "locator": chunk["locator"],
                                      "quote": "Ambiguous scope statement for fictional review."}]}
                fake = copy.deepcopy(base)
                fake["title"] = "Invented citation"
                fake["evidence"][0]["quote"] = "A fabricated clause that is not in the document."
                return {"mode": "llm_assisted", "findings": [base, fake], "limitations": []}
        self.service.intelligence = FakeModel()
        result = self.service.process_document(doc["id"], run_llm=True)
        generated = [e for e in result["exceptions"] if e["method"] == "llm_assisted"]
        self.assertEqual(len(generated), 1)
        self.assertIsNone(generated[0]["amount_cents"])
        self.assertEqual(generated[0]["determination"], "suspected")
        self.assertIn("failed source validation", " ".join(result["limitations"]))

    def test_export_and_project_scoped_activity_keep_traceable_reasoning(self):
        cobalt = next(v for v in self.client.get("/api/exceptions").json()["exceptions"] if "cobalt" in v["project_ids"] and v["status"] == "open")
        self.event(cobalt, "investigate", reason="Fictional reason recorded for the evidence trail.")
        exported = self.client.get(f"/api/exceptions/{cobalt['id']}/export").json()
        self.assertEqual(exported["finding"]["id"], cobalt["id"])
        self.assertTrue(exported["finding"]["evidence"])
        markdown = self.client.get(f"/api/exceptions/{cobalt['id']}/export?format=markdown")
        self.assertEqual(markdown.status_code, 200)
        self.assertIn("Fictional reason recorded", markdown.text)
        self.assertIn("attachment", markdown.headers["content-disposition"])
        self.client.post("/api/actions", json={"type": "request_documents", "exception_id": cobalt["id"], "actor": "Fictional reviewer", "reason": "Synthetic supporting evidence request."})
        self.assertTrue(self.client.get("/api/actions?project=cobalt").json()["actions"])
        self.assertEqual(self.client.get("/api/actions?project=nonexistent").json()["actions"], [])
        events = self.client.get("/api/activity?project=cobalt").json()["events"]
        self.assertTrue(any(e["entity_id"] == cobalt["id"] for e in events))
        self.assertEqual(self.client.get("/api/activity?project=nonexistent").json()["events"], [])

    def test_cached_rate_reference_is_excluded_if_original_changes(self):
        text = "role,effective_from,effective_to,straight_time_rate,approval_status,contract,currency\nSynthetic mechanic,2026-01-01,2026-12-31,100,Approved,SYNTH-C1,USD\n"
        doc = self.document(text, "SYNTH-RATE", filename="rates.csv", kind="reference")
        dataset, _ = self.service.snapshot()
        references, limits = self.service._rate_references(dataset)
        self.assertEqual(len(references), 1)
        self.assertEqual(limits, [])
        path, _ = self.documents.source_path(doc["id"])
        path.write_text(text.replace(",100,", ",999,"))
        references, limits = self.service._rate_references(dataset)
        self.assertEqual(references, [])
        self.assertIn("could not be verified", " ".join(limits))

    def test_proposed_action_rejects_multiple_unrelated_primary_targets(self):
        exception = self.current_open()
        invoice = self.snapshot["invoices"][0]
        doc = self.document("Unrelated fictional source.", project="unrelated")
        response = self.client.post("/api/actions", json={"type": "propose_adjustment", "actor": "Fictional reviewer", "reason": "Mixed-target attempt.",
                                                        "exception_id": exception["id"], "invoice_id": invoice["id"], "document_id": doc["id"], "amount_cents": 12345})
        self.assertEqual(response.status_code, 422)
        self.assertIn("exactly one", response.json()["detail"])
        self.assertEqual(self.client.get("/api/actions").json()["actions"], [])

    def test_refreshed_reviewed_finding_updates_source_with_versioned_audit(self):
        original = self.current_open()
        resolved = self.event(original, "resolve").json()
        changed = next(f for f in self.snapshot["findings"] if f["id"] == original["source_finding_id"])
        changed["title"] = "Updated fictional review finding"
        changed["amount_cents"] = 77700
        changed["amount"] = 777.00
        current = self.client.get(f"/api/exceptions/{original['id']}").json()
        self.assertEqual(current["title"], "Updated fictional review finding")
        self.assertEqual(current["amount_cents"], 77700)
        self.assertEqual(current["status"], "open")
        self.assertEqual(current["version"], resolved["version"] + 1)
        self.assertEqual(current["events"][-1]["action"], "reviewed_source_refreshed")
        self.assertEqual(current["events"][-1]["payload"]["before"]["amount_cents"], original["amount_cents"])
        # A second read of the same snapshot does not create duplicate refresh events.
        same = self.client.get(f"/api/exceptions/{original['id']}").json()
        self.assertEqual(same["version"], current["version"])


if __name__ == "__main__":
    unittest.main()

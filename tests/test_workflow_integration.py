"""End-to-end API boundaries on entirely fictional, isolated local data."""
import os
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app


class WorkflowIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"MP_LLM_PROVIDER": "disabled"})
        self.environment.start()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "runtime"
        self.app = create_app(self.data, bootstrap_samples=False)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()
        self.environment.stop()

    def upload(self, text, **context):
        response = self.client.post("/api/uploads", files={"files": ("fictional-invoice.txt", text.encode(), "text/plain")},
                                    data={"role": "invoice", "project": "alder", "actor": "Fictional reviewer", **context})
        self.assertEqual(response.status_code, 202, response.text)
        job = self.client.get(response.json()["job_url"])
        self.assertEqual(job.status_code, 200, job.text)
        return job.json()

    def test_upload_creates_precise_provisional_exception_without_changing_snapshot(self):
        before = self.client.get("/api/snapshot").json()
        content = "Invoice number: SYNTH-WORKFLOW-1\nSupplier: Fictional EPC\nCurrency: USD\nSubtotal: 100.00\nInvoice total: 110.00\n"
        job = self.upload(content, contractor="Fictional EPC", po="SYNTH-PO-1")
        self.assertEqual(job["analysis"]["status"], "completed")
        self.assertFalse(job["analysis"]["snapshot_updated"])
        identifier = job["documents"][0]["id"]
        cases = self.client.get("/api/exceptions", params={"method": "deterministic"}).json()["exceptions"]
        case = next(case for case in cases if case["amount_cents"] == 1000)
        self.assertEqual(case["determination"], "suspected")
        self.assertTrue(case["evidence"])
        for evidence in case["evidence"]:
            # Match the UI's sourceLocation conversion: line citations open
            # the containing indexed section by row, not by exact chunk label.
            line = re.search(r"Lines (\d+)", evidence["locator"])
            self.assertIsNotNone(line)
            source = self.client.get(f"/api/documents/{evidence['source_id']}", params={"row": int(line[1])}).json()
            self.assertTrue(source["chunks"])
            self.assertIn(evidence["quote"], "\n".join(chunk["text"] for chunk in source["chunks"]))
        analysis = self.client.get(f"/api/documents/{identifier}/analysis").json()
        self.assertTrue(any(control["status"] == "not_evaluated" for control in analysis["controls"]))
        after = self.client.get("/api/snapshot").json()
        self.assertEqual(before["metrics"], after["metrics"])
        self.assertEqual(before["invoices"], after["invoices"])

    def test_repeat_upload_keeps_associations_versions_and_provenance(self):
        previous = self.upload("Invoice number: SYNTH-PREVIOUS\nInvoice total: 100.00\n")
        previous_id = previous["documents"][0]["id"]
        content = "Invoice number: SYNTH-CURRENT\nInvoice total: 110.00\n"
        first = self.upload(content, contractor="Fictional EPC", contract="SYNTH-AGREEMENT", po="SYNTH-PO",
                            source_system="sharepoint_export", version_label="R1", supersedes=previous_id)
        identifier = first["documents"][0]["id"]
        original = self.client.get(f"/api/document-context/{identifier}").json()
        repeated = self.upload(content)
        self.assertEqual(len(repeated["duplicates"]), 1)
        preserved = self.client.get(f"/api/document-context/{identifier}").json()
        for key in ("contractor", "contract", "po", "source_system", "version_label", "supersedes", "version", "history"):
            self.assertEqual(preserved[key], original[key], key)
        catalog = self.client.get("/api/documents").json()["documents"]
        record = next(document for document in catalog if document["id"] == identifier)
        self.assertEqual(record["context"]["source_system"], "sharepoint_export")
        self.assertEqual(record["context"]["ingestion_source"], "local_upload")
        detail = self.client.get(f"/api/documents/{identifier}").json()["document"]
        self.assertEqual(detail["context"]["supersedes"], previous_id)
        self.assertTrue(detail["context_history"])

    def test_model_and_enterprise_state_never_claim_an_unmade_connection(self):
        health = self.client.get("/api/health").json()
        self.assertEqual(health["model_status"], "disabled")
        self.assertFalse(health["ai_connected"])
        capabilities = self.client.get("/api/capabilities").json()
        self.assertFalse(capabilities["financial_approval_enabled"])
        self.assertFalse(capabilities["external_writebacks_enabled"])
        connections = self.client.get("/api/connections").json()["connections"]
        self.assertTrue(connections[0]["read_supported"])
        self.assertTrue(all(item["status"] == "not_connected" for item in connections[1:]))

    def test_local_proposal_and_review_survive_application_restart(self):
        case = next(case for case in self.client.get("/api/exceptions").json()["exceptions"] if case["status"] == "open")
        response = self.client.post(f"/api/exceptions/{case['id']}/events", json={"action": "assign", "actor": "Fictional reviewer",
            "owner": "Example project controls", "reason": "Inspect the fictional supporting evidence.", "expected_version": case["version"]})
        self.assertEqual(response.status_code, 200, response.text)
        proposal = self.client.post("/api/actions", json={"type": "request_approval", "exception_id": case["id"],
            "actor": "Fictional reviewer", "reason": "Request authorization review of the fictional source."})
        self.assertEqual(proposal.status_code, 201, proposal.text)
        record = proposal.json()
        self.assertEqual(record["status"], "pending_authorization")
        self.assertEqual(record["external_status"], "not_sent")
        with TestClient(create_app(self.data, bootstrap_samples=False)) as restarted:
            self.assertEqual(restarted.get(f"/api/exceptions/{case['id']}").json()["owner"], "Example project controls")
            persisted = restarted.get(f"/api/actions/{record['id']}").json()
            self.assertEqual(persisted["status"], "pending_authorization")
            self.assertFalse(persisted["executed"])
            self.assertEqual(restarted.post(f"/api/actions/{record['id']}/execute").status_code, 409)

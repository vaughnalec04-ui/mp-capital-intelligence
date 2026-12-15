import unittest
from app.relationships import invoice_investigation, document_relationships
from app.connectors import CONNECTORS, ConnectorUnavailable, connection_catalog


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {"meta": {"id": "synthetic"}, "documents": [{"id": "S1", "name": "export.csv"}],
                         "invoices": [{"id": "I1", "source_id": "S1", "invoice_number": "100", "amount": 10, "selected": False},
                                      {"id": "I2", "source_id": "S1", "invoice_number": "200", "amount": 20},
                                      {"id": "I3", "source_id": "S2", "invoice_number": "100", "amount": 9, "selected": True}],
                         "findings": [{"id": "F1", "evidence": [{"source_id": "S2", "locator": "p. 1"}]}]}

    def test_export_file_is_not_an_invoice_identity(self):
        result = invoice_investigation(self.snapshot, "I1")
        self.assertEqual([i["id"] for i in result["members"]], ["I1", "I3"])
        self.assertIsNone(invoice_investigation(self.snapshot, "S1"))
        self.assertEqual(len(document_relationships(self.snapshot, "S1")["invoices"]), 2)

    def test_versions_stay_separate_and_payment_remains_unknown(self):
        result = invoice_investigation(self.snapshot, "I3")
        self.assertEqual(result["external_payment_status"], "not_connected")
        self.assertEqual(result["findings"][0]["id"], "F1")
        self.assertEqual(result["members"][0]["amount"], 10)
        self.assertEqual(result["members"][1]["amount"], 9)

    def test_shared_export_findings_match_invoice_rows(self):
        self.snapshot["invoices"][0].update(row_start=2, row_end=5)
        self.snapshot["invoices"][1].update(row_start=6, row_end=9)
        self.snapshot["findings"] = [
            {"id": "CORRECT", "evidence": [{"source_id": "S1", "locator": "CSV row 4"}]},
            {"id": "UNRELATED", "evidence": [{"source_id": "S1", "locator": "CSV row 8"}]},
            {"id": "UNSPECIFIC", "evidence": [{"source_id": "S1", "locator": "Entire export"}]},
        ]
        result = invoice_investigation(self.snapshot, "I1")
        self.assertEqual([finding["id"] for finding in result["findings"]], ["CORRECT"])

    def test_planned_connectors_cannot_execute_reads_or_writebacks(self):
        for connector in CONNECTORS:
            with self.assertRaises(ConnectorUnavailable): connector.fetch_records()
            with self.assertRaises(ConnectorUnavailable): connector.submit_authorized_action({}, {})
        catalog = connection_catalog()
        self.assertFalse(catalog["runtime"]["external_writebacks"])
        self.assertTrue(catalog["connections"][0]["read_supported"])
        self.assertTrue(all(not c["write_supported"] for c in catalog["connections"]))

"""Meaningful local pilot gates; fixtures are entirely synthetic.

Run: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import fitz
from fastapi.testclient import TestClient

from app.main import create_app
from scripts.import_corpus import import_corpus


def example_snapshot(*, reviewed=False, **changes):
    value = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "demo.json").read_text())
    if reviewed:
        value["meta"]["mode"] = "actual"
    value.update(changes)
    return value


def make_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "SYNTHETIC INVOICE 70001\nProject Example\nReview evidence for a fabricated purchase order.\nTen hours at a test rate. This is demonstration text only.")
    doc.new_page()  # Image-only/blank page is explicitly not searchable without OCR.
    output = doc.tobytes()
    doc.close()
    return output


def make_workbook() -> bytes:
    """Minimal OOXML fixture with two sheets, including a hidden sheet."""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '''<?xml version="1.0"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>''')
        archive.writestr("_rels/.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>''')
        archive.writestr("xl/workbook.xml", '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Test rates" sheetId="1" r:id="rId1"/><sheet name="Hidden rules" sheetId="2" state="hidden" r:id="rId2"/></sheets></workbook>''')
        archive.writestr("xl/_rels/workbook.xml.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>''')
        archive.writestr("xl/worksheets/sheet1.xml", '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:B3"/><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Skill</t></is></c><c r="B1" t="inlineStr"><is><t>Rate</t></is></c></row><row r="3"><c r="A3" t="inlineStr"><is><t>Synthetic mechanic</t></is></c><c r="B3"><v>42.5</v></c></row></sheetData></worksheet>''')
        archive.writestr("xl/worksheets/sheet2.xml", '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:B2"/><sheetData><row r="2"><c r="A2" t="inlineStr"><is><t>Moonlight allowance</t></is></c><c r="B2"><v>3.25</v></c></row></sheetData></worksheet>''')
    return stream.getvalue()


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.demo = self.root / "demo.json"
        self.demo.write_text(json.dumps(example_snapshot()))
        self.app = self.new_app()
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def new_app(self):
        return create_app(self.data, static_dir=self.root / "static", demo_path=self.demo,
                          public_context_path=self.root / "public.json", bootstrap_samples=False)

    def upload(self, content: bytes, name="evidence.txt", role="supporting"):
        response = self.client.post("/api/uploads", files=[("files", (name, content, "application/octet-stream"))],
                                    data={"role": role, "project": "Synthetic example"})
        self.assertEqual(response.status_code, 202, response.text)
        job = self.client.get(response.json()["job_url"])
        self.assertEqual(job.status_code, 200)
        return job.json()

    def test_upload_search_persistence_and_no_fake_analysis(self):
        original = self.client.get("/api/snapshot").json()
        job = self.upload(b"Approval evidence: the fabricated overtime waiver requires a named reviewer.")
        self.assertEqual(job["status"], "completed")
        self.assertFalse(job["snapshot_updated"])
        identifier = job["documents"][0]["id"]
        result = self.client.get("/api/search", params={"q": "overtime waiver"}).json()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["source_id"], identifier)
        self.assertIn("Lines", result["results"][0]["locator"])
        answer = self.client.post("/api/ask", json={"question": "Who approves the overtime waiver?"}).json()
        self.assertEqual(answer["mode"], "evidence_search")
        self.assertEqual(answer["label"], "Evidence search")
        self.assertTrue(answer["citations"])
        self.assertIn("no new financial", answer["answer"])
        self.assertEqual(self.client.get("/api/snapshot").json()["metrics"], original["metrics"])
        self.assertFalse(self.client.get("/api/snapshot").json()["_meta"]["uploads_recalculate_snapshot"])
        with TestClient(self.new_app()) as restarted:
            self.assertEqual(restarted.get("/api/search", params={"q": "waiver"}).json()["total"], 1)
            self.assertEqual(restarted.get(f"/api/documents/{identifier}/download").content,
                             b"Approval evidence: the fabricated overtime waiver requires a named reviewer.")
            self.assertEqual(restarted.get(f"/api/jobs/{job['job_id']}").json()["status"], "completed")

    def test_sha_deduplication(self):
        first = self.upload(b"A unique demonstration statement.", "first.txt")
        second = self.upload(b"A unique demonstration statement.", "renamed.txt")
        self.assertEqual(len(second["duplicates"]), 1)
        self.assertEqual(second["duplicates"][0]["id"], first["documents"][0]["id"])
        self.assertEqual(self.client.get("/api/documents").json()["total"], 1)

    def test_pdf_pages_ocr_flag_inline_preview_and_safe_path(self):
        pdf = make_pdf()
        job = self.upload(pdf, "example.pdf", "invoice")
        self.assertEqual(job["status"], "completed")
        identifier = job["documents"][0]["id"]
        detail = self.client.get(f"/api/documents/{identifier}", params={"page": 1}).json()
        self.assertEqual(detail["document"]["pages"], 2)
        self.assertEqual(detail["document"]["metadata"]["ocr_required_pages"], [2])
        self.assertTrue(all(chunk["page"] == 1 for chunk in detail["chunks"]))
        self.assertEqual(self.client.get(f"/api/documents/{identifier}", params={"page": 2}).json()["chunks"], [])
        preview = self.client.get(f"/api/documents/{identifier}/preview")
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.headers["content-disposition"].startswith("inline"))
        self.assertEqual(preview.content, pdf)
        self.assertNotIn("source_path", detail["document"])
        stored = next((self.data / "originals").glob("*.pdf"))
        stored.write_bytes(pdf + b" changed")
        self.assertEqual(self.client.get(f"/api/documents/{identifier}/preview").status_code, 409)
        # Even a corrupted local DB cannot make the download route read an arbitrary file.
        outside = self.root / "private.txt"
        outside.write_text("not an authorized source")
        with self.app.state.store.connect() as conn:
            conn.execute("UPDATE documents SET source_path=? WHERE id=?", (str(outside), identifier))
        self.assertEqual(self.client.get(f"/api/documents/{identifier}/download").status_code, 403)
        self.assertEqual(self.client.get("/api/documents/..%2Fprivate.txt/download").status_code, 404)

    def test_all_workbook_sheets_and_exact_row_lookup(self):
        job = self.upload(make_workbook(), "rates.xlsx", "reference")
        self.assertEqual(job["status"], "completed", job)
        identifier = job["documents"][0]["id"]
        found = self.client.get("/api/search", params={"q": "Moonlight allowance"}).json()
        self.assertEqual(found["results"][0]["sheet"], "Hidden rules")
        detail = self.client.get(f"/api/documents/{identifier}", params={"sheet": "Test rates", "row": 3}).json()
        self.assertIn("42.5", detail["chunks"][0]["text"])
        self.assertEqual(detail["document"]["metadata"]["sheets"][1]["state"], "hidden")
        absent = self.client.get(f"/api/documents/{identifier}", params={"sheet": "Test rates", "row": 99}).json()
        self.assertEqual(absent["total_chunks"], 0)
        self.assertEqual(self.client.get(f"/api/documents/{identifier}/preview").status_code, 415)

    def test_archive_traversal_and_symlinks_are_rejected_as_package(self):
        for malicious in ("../escaped.txt", "/escaped.txt", "C:\\escaped.txt", "folder\\..\\escaped.txt"):
            with self.subTest(malicious=malicious):
                stream = io.BytesIO()
                with zipfile.ZipFile(stream, "w") as archive:
                    archive.writestr("safe.txt", "This should not be partially indexed from an unsafe package.")
                    archive.writestr(malicious, "unsafe")
                result = self.upload(stream.getvalue(), "unsafe.zip")
                self.assertEqual(result["status"], "failed")
                self.assertIn("unsafe member", result["errors"][0]["error"])
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            info = zipfile.ZipInfo("link.txt")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
        self.assertEqual(self.upload(stream.getvalue(), "symlink.zip")["status"], "failed")
        self.assertFalse((self.root / "escaped.txt").exists())
        self.assertEqual(self.client.get("/api/documents").json()["total"], 0)

    def test_nested_zip_and_apple_metadata(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as archive:
            archive.writestr("nested/evidence.txt", "Synthetic nested archive evidence oranges.")
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as archive:
            archive.writestr("one/nested.zip", inner.getvalue())
            archive.writestr("__MACOSX/._evidence.txt", b"metadata")
            archive.writestr(".DS_Store", b"metadata")
            archive.writestr("unhandled.bin", b"binary")
        job = self.upload(outer.getvalue(), "collection.zip")
        self.assertEqual(job["status"], "completed")
        self.assertEqual(len(job["documents"]), 1)
        self.assertEqual(len(job["warnings"]), 1)
        self.assertEqual(self.client.get("/api/search", params={"q": "oranges"}).json()["total"], 1)

    def test_archive_bomb_and_upload_size_limit(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("huge.txt", b"a" * (3 * 1024 * 1024))
        result = self.upload(stream.getvalue(), "compressed.zip")
        self.assertEqual(result["status"], "failed")
        self.assertIn("compression-ratio", result["errors"][0]["error"])
        with patch("app.main.MAX_UPLOAD_BYTES", 1024):
            result = self.client.post("/api/uploads", files={"files": ("large.txt", b"x" * 1025)})
            self.assertEqual(result.status_code, 413)

    def test_cross_origin_upload_and_unsafe_query(self):
        response = self.client.post("/api/uploads", files={"files": ("x.txt", b"test")},
                                    headers={"origin": "https://unrelated.invalid"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/search", params={"q": '\" OR * -- invoice'}).status_code, 200)
        self.assertEqual(self.client.get("/docs").status_code, 404)
        self.assertEqual(self.client.get("/openapi.json").status_code, 404)

    def test_import_manifest_alias_ocr_snapshot_and_relocation(self):
        analysis = self.root / "analysis"
        source = analysis / "source" / "bundle"
        source.mkdir(parents=True)
        (analysis / "text").mkdir()
        pdf = source / "fabricated.pdf"
        pdf.write_bytes(make_pdf())
        manifest = [
            {"id": "F001", "path": "/old-machine/missing.pdf", "archive_path": "bundle/fabricated.pdf", "relative_path": "Invoices/Example/fabricated.pdf"},
            {"id": "F002", "path": "/old-machine/missing.pdf", "archive_path": "bundle/fabricated.pdf", "relative_path": "Invoices/Example/copy.pdf"},
        ]
        (analysis / "manifest.json").write_text(json.dumps(manifest))
        (analysis / "text" / "F001.ocr.json").write_text(json.dumps([{"page": 2, "text": "Supplied uncertain OCR reference silver", "word_confidence_mean": 61.2}]))
        snapshot = self.root / "reviewed.json"
        snapshot.write_text(json.dumps(example_snapshot(reviewed=True)))
        result = import_corpus(analysis, self.data, snapshot)
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["collection"]["sources"], 2)
        document = self.client.get("/api/documents/F002").json()["document"]
        self.assertEqual(document["id"], "F001")
        self.assertEqual({a["source_id"] for a in document["aliases"]}, {"F001", "F002"})
        self.assertEqual(document["metadata"]["supplied_ocr_pages"], [2])
        self.assertEqual(len(list((self.data / "originals").iterdir())), 0)
        self.assertEqual(self.client.get("/api/documents/F002/download").content, pdf.read_bytes())
        self.assertEqual(self.client.get("/api/snapshot").json()["_meta"]["mode"], "historical_reviewed_snapshot")
        self.assertEqual(self.client.get("/api/search", params={"q": "silver"}).json()["results"][0]["page"], 2)
        alias_search = self.client.get("/api/search", params={"q": "F002"}).json()
        self.assertEqual(alias_search["match_mode"], "source_id")
        self.assertEqual(alias_search["results"][0]["source_id"], "F002")
        self.assertEqual(self.client.get("/api/documents", params={"q": "F002"}).json()["total"], 1)

    def test_restart_marks_unfinished_job_interrupted(self):
        identifier = self.app.state.store.create_job()
        with TestClient(self.new_app()) as restarted:
            self.assertEqual(restarted.get(f"/api/jobs/{identifier}").json()["status"], "interrupted")

    def test_reviewed_classification_overrides_folders_and_preserves_unmapped(self):
        analysis = self.root / "classified"
        sources = analysis / "source"
        (sources / "Agreement").mkdir(parents=True)
        (sources / "Invoices" / "Example").mkdir(parents=True)
        agreement = sources / "Agreement" / "terms.txt"
        invoice = sources / "Invoices" / "Example" / "conflict.txt"
        agreement.write_text("Synthetic shared contract terms for the sample project.")
        invoice.write_text("Synthetic conflicting project identifiers require an unresolved classification.")
        (analysis / "manifest.json").write_text(json.dumps([
            {"id": "F001", "relative_path": "Agreement/terms.txt"},
            {"id": "F095", "relative_path": "Invoices/Example/conflict.txt"},
        ]))
        first = import_corpus(analysis, self.data)
        self.assertEqual(first["imported"], 2)
        original_hashes = {d["id"]: d["sha256"] for d in self.client.get("/api/documents").json()["documents"]}
        snapshot = self.root / "classification.json"
        snapshot.write_text(json.dumps(example_snapshot(reviewed=True, documents=[
            {"source_id": "F001", "category": "agreement", "project": "portfolio", "project_name": "Shared references"},
            {"source_id": "F095", "category": "invoice", "project": "unmapped", "project_name": "Unmapped",
             "applicability": "Synthetic source conflict. Do not infer the project from the folder."},
        ])))
        # Snapshot-only application must safely repair an existing index.
        second = import_corpus(None, self.data, snapshot)
        self.assertEqual(second["metadata_updated"], 2)
        agreement_filter = self.client.get("/api/documents", params={"kind": "agreement", "project": "portfolio"}).json()
        self.assertEqual([d["id"] for d in agreement_filter["documents"]], ["F001"])
        unresolved = self.client.get("/api/documents/F095").json()["document"]
        self.assertEqual(unresolved["project"], "unmapped")
        self.assertEqual(unresolved["project_name"], "Unmapped")
        self.assertIn("source conflict", unresolved["applicability"])
        # A later import without --snapshot must use the installed reviewed labels.
        third = import_corpus(analysis, self.data)
        self.assertEqual(third["imported"], 0)
        self.assertEqual(third["duplicates"], 2)
        self.assertEqual(self.client.get("/api/documents/F095").json()["document"]["project"], "unmapped")
        self.assertEqual(original_hashes, {d["id"]: d["sha256"] for d in self.client.get("/api/documents").json()["documents"]})
        self.assertEqual(invoice.read_text(), "Synthetic conflicting project identifiers require an unresolved classification.")

    def test_clean_clone_bootstraps_reviewed_demo_labels(self):
        repository = Path(__file__).resolve().parents[1]
        with TestClient(create_app(self.root / "clean-demo", sample_dir=repository / "samples",
                                   demo_path=repository / "app" / "data" / "demo.json")) as clean:
            snapshot = clean.get("/api/snapshot").json()
            self.assertEqual(snapshot["_meta"]["mode"], "synthetic_demo")
            expected = {d["source_id"] for d in snapshot["documents"]}
            actual = {d["source_id"] for d in clean.get("/api/documents").json()["documents"]}
            self.assertEqual(actual, expected)
            for identifier in expected:
                self.assertEqual(clean.get(f"/api/documents/{identifier}/download").status_code, 200)
            self.assertGreater(clean.get("/api/documents", params={"kind": "agreement"}).json()["total"], 0)


if __name__ == "__main__":
    unittest.main()

"""Synthetic gates for relocated evidence bundles and selected OCR supplements."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import fitz
from fastapi.testclient import TestClient

from app.documents import DocumentStore
from app.main import create_app
from scripts.import_corpus import import_corpus


def synthetic_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Synthetic example source. Native text must be preserved.")
    document.new_page()
    content = document.tobytes()
    document.close()
    return content


class ImportPortabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.original = synthetic_pdf()
        self.digest = hashlib.sha256(self.original).hexdigest()

    def tearDown(self):
        self.temp.cleanup()

    def bundle(self, name="initial", aliases=False):
        analysis = self.root / name
        sources = analysis / "source" / "example"
        sources.mkdir(parents=True)
        (analysis / "text").mkdir()
        (sources / "evidence.pdf").write_bytes(self.original)
        entries = [{"id": "T101", "archive_path": "example/evidence.pdf",
                    "relative_path": "example/evidence.pdf", "sha256": self.digest}]
        if aliases:
            (sources / "copy.pdf").write_bytes(self.original)
            entries.append({"id": "T102", "archive_path": "example/copy.pdf",
                            "relative_path": "example/copy.pdf", "sha256": self.digest})
        (analysis / "manifest.json").write_text(json.dumps(entries))
        return analysis

    def run_import(self, analysis):
        with redirect_stdout(io.StringIO()):
            return import_corpus(analysis, self.data)

    def test_selected_page_ocr_preserves_native_text_and_deduplicates_pages(self):
        analysis = self.bundle()
        text = analysis / "text"
        (text / "T101.ocr.json").write_text(json.dumps([
            {"page": 1, "text": ""},
            {"page": 2, "text": "Aggregate amber transcription"},
        ]))
        (text / "T101_p01.ocr.json").write_text(json.dumps({
            "page": 1, "text": "Supplementary cobalt transcription", "error": None,
        }))
        (text / "T101_p02.ocr.json").write_text(json.dumps({
            "page": 2, "text": "Repeated OCR candidate should not replace the aggregate", "error": None,
        }))
        result = self.run_import(analysis)
        self.assertEqual(result["errors"], [])
        store = DocumentStore(self.data)
        detail = store.document_chunks("T101")
        joined = "\n".join(chunk["text"] for chunk in detail["chunks"])
        self.assertIn("Native text must be preserved", joined)
        self.assertEqual(joined.count("Supplementary cobalt transcription"), 1)
        self.assertEqual(joined.count("Aggregate amber transcription"), 1)
        self.assertNotIn("Repeated OCR candidate", joined)
        self.assertEqual(detail["document"]["metadata"]["supplied_ocr_pages"], [1, 2])
        self.assertEqual(store.search("cobalt")["results"][0]["page"], 1)
        self.assertEqual(store.search("amber")["results"][0]["page"], 2)
        self.assertEqual((analysis / "source" / "example" / "evidence.pdf").read_bytes(), self.original)

    def test_reimport_after_bundle_move_restores_downloads_and_preserves_aliases(self):
        analysis = self.bundle(aliases=True)
        result = self.run_import(analysis)
        self.assertEqual((result["imported"], result["duplicates"]), (1, 1))
        store = DocumentStore(self.data)
        before_stats = store.stats()
        before_chunks = store.document_chunks("T101")["chunks"]
        moved = self.root / "relocated"
        analysis.rename(moved)
        with TestClient(create_app(self.data, bootstrap_samples=False)) as client:
            self.assertEqual(client.get("/api/documents/T101/download").status_code, 404)
            result = self.run_import(moved)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["originals_relinked"], 1)
            self.assertEqual((result["imported"], result["duplicates"]), (0, 2))
            for identifier in ("T101", "T102"):
                response = client.get(f"/api/documents/{identifier}/download")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(hashlib.sha256(response.content).hexdigest(), self.digest)
        self.assertEqual(store.stats(), before_stats)
        self.assertEqual(store.document_chunks("T101")["chunks"], before_chunks)
        restored, _ = store.source_path("T101")
        self.assertTrue(restored.is_relative_to(moved / "source"))

    def test_existing_original_is_not_silently_rebound_to_another_copy(self):
        analysis = self.bundle()
        self.run_import(analysis)
        store = DocumentStore(self.data)
        first_path, _ = store.source_path("T101")
        duplicate = self.root / "another-copy"
        shutil.copytree(analysis, duplicate)
        result = self.run_import(duplicate)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["originals_relinked"], 0)
        self.assertEqual(store.source_path("T101")[0], first_path)

        # A changed existing source remains an explicit integrity failure. A
        # matching copy elsewhere does not silently erase that review signal.
        first_path.write_bytes(b"Changed original must require explicit source review.")
        result = self.run_import(duplicate)
        self.assertEqual(result["originals_relinked"], 0)
        with TestClient(create_app(self.data, bootstrap_samples=False)) as client:
            self.assertEqual(client.get("/api/documents/T101/download").status_code, 409)

    def test_moved_bundle_with_changed_bytes_cannot_replace_the_registered_original(self):
        analysis = self.bundle()
        self.run_import(analysis)
        moved = self.root / "relocated-invalid"
        analysis.rename(moved)
        (moved / "source" / "example" / "evidence.pdf").write_bytes(b"Different content")
        result = self.run_import(moved)
        self.assertEqual(result["originals_relinked"], 0)
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("hash differs", result["errors"][0]["error"])
        with TestClient(create_app(self.data, bootstrap_samples=False)) as client:
            self.assertEqual(client.get("/api/documents/T101/download").status_code, 404)


if __name__ == "__main__":
    unittest.main()

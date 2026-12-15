"""Adversarial checks for evidence completeness, scope, activation and recovery.

All source material and identifiers in this module are fabricated.
"""
from __future__ import annotations

import codecs
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from docx import Document
from fastapi.testclient import TestClient

from app.documents import DocumentError, DocumentStore, extract_document, sha256_file
from app.main import create_app
from scripts.import_corpus import import_corpus
from test_backend import example_snapshot, make_pdf, make_workbook


class EvidenceAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / 'data'
        self.app = create_app(self.data, bootstrap_samples=False,
                              public_context_path=self.root / 'context.json')
        self.store = self.app.state.store
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def upload(self, name, body, *, project='alpha', role='reference'):
        response = self.client.post('/api/uploads', files={'files': (name, body)},
                                    data={'project': project, 'role': role})
        self.assertEqual(response.status_code, 202, response.text)
        result = self.client.get(response.json()['job_url'])
        self.assertEqual(result.status_code, 200)
        return result.json()

    def test_understated_or_overstated_workbook_dimensions_do_not_hide_cells(self):
        for dimension in (b'A1:A1', b'A1:XFD1048576'):
            with self.subTest(dimension=dimension):
                rewritten = io.BytesIO()
                with zipfile.ZipFile(io.BytesIO(make_workbook())) as original:
                    with zipfile.ZipFile(rewritten, 'w', zipfile.ZIP_DEFLATED) as changed:
                        for name in original.namelist():
                            value = original.read(name)
                            if name == 'xl/worksheets/sheet1.xml':
                                value = value.replace(b'A1:B3', dimension)
                            changed.writestr(name, value)
                job = self.upload('declared-range.xlsx', rewritten.getvalue())
                self.assertEqual(job['status'], 'completed')
                identifier = job['documents'][0]['id']
                rows = self.client.get(f'/api/documents/{identifier}', params={'sheet': 'Test rates', 'row': 3}).json()
                self.assertEqual(len(rows['chunks']), 1)
                self.assertIn('Synthetic mechanic', rows['chunks'][0]['text'])
                self.assertIn('B=42.5', rows['chunks'][0]['text'])
                self.assertEqual(rows['document']['metadata']['sheets'][0]['rows'], 3)
                hidden = self.client.get(f'/api/documents/{identifier}', params={'sheet': 'Hidden rules', 'row': 2}).json()
                self.assertIn('Moonlight allowance', hidden['chunks'][0]['text'])

    def test_unicode_financial_exports_preserve_searchable_words_and_original_bytes(self):
        text = 'Role,Hours\nMagnet technician,8\n'
        exports = [
            ('utf16le', codecs.BOM_UTF16_LE + text.encode('utf-16-le')),
            ('utf16be', codecs.BOM_UTF16_BE + text.encode('utf-16-be')),
            ('utf32le', codecs.BOM_UTF32_LE + text.encode('utf-32-le')),
            ('utf32be', codecs.BOM_UTF32_BE + text.encode('utf-32-be')),
            ('utf8', text.encode('utf-8-sig')),
        ]
        for label, content in exports:
            with self.subTest(encoding=label):
                job = self.upload(label + '.csv', content)
                self.assertEqual(job['status'], 'completed')
                identifier = job['documents'][0]['id']
                evidence = self.client.get(f'/api/documents/{identifier}', params={'row': 2}).json()
                self.assertIn('Magnet technician', evidence['chunks'][0]['text'])
                self.assertIn('C2=8', evidence['chunks'][0]['text'])
                self.assertEqual(self.client.get(f'/api/documents/{identifier}/download').content, content)
        matches = self.client.get('/api/search', params={'q': 'Magnet technician'}).json()['results']
        self.assertEqual(len({entry['document_id'] for entry in matches}), len(exports))

    def test_undecodable_null_filled_text_is_rejected_instead_of_indexed_as_garbage(self):
        job = self.upload('unknown.csv', 'Role,Hours\nTechnician,8\n'.encode('utf-16-le'))
        self.assertEqual(job['status'], 'failed')
        self.assertEqual(self.store.stats()['documents'], 0)
        self.assertIn('encoding', job['errors'][0]['error'])

    def test_duplicate_reference_keeps_both_project_associations_and_matching_role_pairs(self):
        content = b'Synthetic annual allowance rules apply to evidence review.'
        first = self.upload('alpha-notes.txt', content, project='alpha', role='invoice')
        second = self.upload('beta-notes.txt', content, project='beta', role='reference')
        self.assertEqual(len(second['duplicates']), 1)
        self.assertEqual(self.store.stats()['documents'], 1)
        doc = self.client.get('/api/documents').json()['documents'][0]
        self.assertEqual(doc['projects'], ['alpha', 'beta'])
        self.assertEqual(doc['kinds'], ['invoice', 'reference'])
        for query in ('allowance', first['documents'][0]['source_id']):
            self.assertEqual(self.client.get('/api/search', params={'q': query, 'project': 'beta', 'kind': 'reference'}).json()['returned'], 1)
            self.assertEqual(self.client.get('/api/search', params={'q': query, 'project': 'beta', 'kind': 'invoice'}).json()['total'], 0)
        self.assertEqual(self.client.get('/api/documents', params={'project': 'beta', 'kind': 'reference'}).json()['total'], 1)
        self.assertEqual(self.client.get('/api/documents', params={'project': 'beta', 'kind': 'invoice'}).json()['total'], 0)
        with TestClient(create_app(self.data, bootstrap_samples=False)) as restarted:
            self.assertEqual(restarted.get('/api/documents', params={'project': 'beta'}).json()['total'], 1)

    def test_reviewed_unmapped_decision_cannot_be_overridden_by_duplicate_upload(self):
        content = b'Synthetic conflicting attribution must remain unresolved.'
        first = self.upload('conflict.txt', content, project='alpha')
        identifier = first['documents'][0]['id']
        self.store.update_classification(identifier, kind='invoice', project='unmapped',
                                         reviewed={'project_name': 'Unmapped', 'review_status': 'reviewed'})
        duplicate = self.upload('conflict-copy.txt', content, project='beta')
        self.assertTrue(any('reviewed project' in warning['reason'] for warning in duplicate['warnings']))
        self.assertEqual(self.client.get('/api/documents', params={'project': 'alpha'}).json()['total'], 0)
        self.assertEqual(self.client.get('/api/documents', params={'project': 'beta'}).json()['total'], 0)
        document = self.client.get(f'/api/documents/{identifier}').json()['document']
        self.assertEqual(document['projects'], ['unmapped'])
        self.assertEqual(document['kinds'], ['invoice'])
        self.assertEqual(document['upload_scopes'], [])

    def test_plain_text_line_location_and_docx_table_location_select_the_cited_passage(self):
        text = '\n'.join(f'Observed line {n}: ' + 'context ' * 80 for n in range(1, 81))
        job = self.upload('reference.txt', text.encode())
        identifier = job['documents'][0]['id']
        passage = self.client.get(f'/api/documents/{identifier}', params={'row': 67}).json()
        self.assertEqual(len(passage['chunks']), 1)
        self.assertIn('Observed line 67:', passage['chunks'][0]['text'])
        self.assertNotIn('Observed line 1:', passage['chunks'][0]['text'])
        document = Document()
        document.add_paragraph('First supporting paragraph')
        document.add_paragraph('Second supporting paragraph')
        document.add_table(rows=1, cols=1).cell(0, 0).text = 'First table acceptance'
        document.add_table(rows=1, cols=1).cell(0, 0).text = 'Second table delivery'
        output = io.BytesIO(); document.save(output)
        job = self.upload('terms.docx', output.getvalue())
        identifier = job['documents'][0]['id']
        table = self.client.get(f'/api/documents/{identifier}', params={'locator': 'Table 2 · row 1', 'row': 1}).json()
        self.assertEqual(table['requested_locator'], 'Table 2 · row 1')
        self.assertEqual([c['text'] for c in table['chunks']], ['Second table delivery'])
        paragraph = self.client.get(f'/api/documents/{identifier}', params={'locator': 'Paragraph 2'}).json()
        self.assertEqual([c['text'] for c in paragraph['chunks']], ['Second supporting paragraph'])
        self.assertTrue(any('Headers' in warning for warning in table['document']['warnings']))

    def test_wrong_pdf_format_is_not_accepted_as_a_pdf(self):
        # A valid one-pixel PNG which MuPDF can open, but which is not a PDF.
        import base64
        content = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0WQAAAAASUVORK5CYII=')
        job = self.upload('misnamed.pdf', content)
        self.assertEqual(job['status'], 'failed')
        self.assertEqual(self.store.stats()['documents'], 0)
        self.assertIn('not a PDF', job['errors'][0]['error'])

    def test_original_changes_during_extraction_cannot_leave_a_trusted_index(self):
        source = self.root / 'changing.txt'; source.write_text('Before extraction')
        real_extractor = extract_document
        def modified(path, *args, **kwargs):
            result = real_extractor(path, *args, **kwargs)
            path.write_text('After extraction')
            return result
        with patch('app.documents.extract_document', side_effect=modified):
            with self.assertRaisesRegex(DocumentError, 'changed while'):
                self.store.add_document(source)
        self.assertEqual(self.store.stats()['documents'], 0)
        self.assertEqual(self.store.stats()['chunks'], 0)

    def test_identical_reupload_restores_missing_app_owned_original(self):
        content = b'Original synthetic supporting data.'
        first = self.upload('source.txt', content)
        identifier = first['documents'][0]['id']
        path, _ = self.store.source_path(identifier)
        path.unlink()
        self.assertEqual(self.client.get(f'/api/documents/{identifier}/download').status_code, 404)
        second = self.upload('source-again.txt', content)
        self.assertEqual(len(second['duplicates']), 1)
        self.assertEqual(self.client.get(f'/api/documents/{identifier}/download').content, content)
        self.assertEqual(self.store.stats()['documents'], 1)

    def test_canonical_ocr_refresh_preserves_identity_and_alias_cannot_remove_richer_evidence(self):
        source = self.root / 'source.pdf'; source.write_bytes(make_pdf())
        self.store.register_source_root(self.root)
        first = self.store.add_document(source, source_id='T210', copy_original=False,
                                        preextracted=[{'page': 1, 'text': 'Original synthetic native evidence'}], ocr_pages=[])
        digest = first['document']['sha256']
        update = self.store.add_document(source, source_id='T210', copy_original=False,
                                         preextracted=[{'page': 1, 'text': 'Corrected synthetic native evidence'}],
                                         ocr_pages=[{'page': 2, 'text': 'Supplemental certified allowance 901'}])
        self.assertTrue(update['duplicate'])
        self.assertTrue(update['extraction_refreshed'])
        self.assertEqual(update['document']['id'], 'T210')
        self.assertEqual(update['document']['sha256'], digest)
        self.assertEqual(self.store.search('Supplemental certified allowance')['total'], 1)
        self.assertEqual(self.store.search('Original synthetic native evidence')['match_mode'], 'any_term')
        before = self.store.document_chunks('T210')['chunks']
        alias = self.store.add_document(source, source_id='T211', copy_original=False,
                                        preextracted=[{'page': 1, 'text': 'Inferior alias transcription'}], ocr_pages=[])
        self.assertFalse(alias['extraction_refreshed'])
        self.assertEqual(self.store.document_chunks('T211')['chunks'], before)
        self.assertEqual(self.store.get_document('T210')['metadata']['supplied_ocr_pages'], [2])
        # A non-canonical alias must also preserve richer text even if it supplies OCR.
        another = self.store.add_document(source, source_id='T212', copy_original=False,
                                          preextracted=[{'page': 1, 'text': 'Another alias transcription'}],
                                          ocr_pages=[{'page': 2, 'text': 'Alias OCR should not replace canonical OCR'}])
        self.assertFalse(another['extraction_refreshed'])
        self.assertEqual(self.store.document_chunks('T210')['chunks'], before)

    def test_external_ocr_page_beyond_pdf_range_is_rejected(self):
        source = self.root / 'source.pdf'; source.write_bytes(make_pdf())
        with self.assertRaisesRegex(DocumentError, 'missing page'):
            self.store.add_document(source, ocr_pages=[{'page': 99, 'text': 'Wrong document transcription'}])
        self.assertEqual(self.store.stats()['documents'], 0)

    def test_archive_without_supported_files_is_explicit_failure(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('notes.unsupported', 'This source cannot be indexed.')
        job = self.upload('nothing-supported.zip', archive.getvalue())
        self.assertEqual(job['status'], 'failed')
        self.assertIn('No supported documents', job['errors'][0]['error'])
        self.assertEqual(self.store.stats()['documents'], 0)

    def test_missing_public_context_is_renderable_and_malformed_context_is_unavailable(self):
        absent = self.client.get('/api/public-context')
        self.assertEqual(absent.status_code, 200)
        self.assertEqual({key: absent.json()[key] for key in ['sites', 'facts', 'sources']},
                         {'sites': [], 'facts': [], 'sources': []})
        (self.root / 'context.json').write_text('{"facts":"not-a-list"}')
        self.assertEqual(self.client.get('/api/public-context').status_code, 503)

    def test_invalid_reviewed_snapshot_fails_without_falling_back_to_demo(self):
        target = self.data / 'snapshot.json'
        cases = ['{', '{}', json.dumps(example_snapshot()),
                 json.dumps(example_snapshot(reviewed=True, metrics={'value': float('nan')})),
                 json.dumps(example_snapshot(reviewed=True, findings=['malformed']))]
        for content in cases:
            with self.subTest(content=content[:30]):
                target.write_text(content)
                result = self.client.get('/api/snapshot')
                self.assertEqual(result.status_code, 503)
                self.assertIn('snapshot', result.json()['detail'].lower())
        target.write_text(json.dumps(example_snapshot(reviewed=True)))
        response = self.client.get('/api/snapshot')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['_meta']['dataset'], 'reviewed')

    def test_untrusted_host_and_malformed_origin_are_rejected_while_loopback_works(self):
        self.assertEqual(self.client.get('/api/health', headers={'Host': 'unrelated.example'}).status_code, 400)
        for host in ['localhost:8000', '127.0.0.1:8000', '[::1]:8000']:
            self.assertEqual(self.client.get('/api/health', headers={'Host': host}).status_code, 200)
        request = self.client.post('/api/ask', json={'question': 'rate'}, headers={'origin': 'http://[broken'})
        self.assertEqual(request.status_code, 403)


class ImportActivationAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / 'data'
        self.analysis = self.root / 'analysis'
        (self.analysis / 'source').mkdir(parents=True)
        self.snapshot = self.root / 'reviewed.json'
        self.snapshot.write_text(json.dumps(example_snapshot(reviewed=True)))
        self.client = TestClient(create_app(self.data))
        self.client.__enter__()
        self.starting_ids = [d['id'] for d in self.client.get('/api/documents').json()['documents']]

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def run_import(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return import_corpus(self.analysis, self.data, self.snapshot)

    def test_missing_manifest_original_prevents_any_collection_or_snapshot_switch(self):
        source = self.analysis / 'source' / 'good.txt'; source.write_text('Valid synthetic source')
        (self.analysis / 'manifest.json').write_text(json.dumps([
            {'id': 'T301', 'relative_path': 'good.txt', 'sha256': sha256_file(source)},
            {'id': 'T302', 'relative_path': 'missing.pdf'},
        ]))
        result = self.run_import()
        self.assertFalse(result['snapshot_installed'])
        self.assertEqual(result['imported'], 0)
        self.assertTrue(result['errors'])
        self.assertEqual([d['id'] for d in self.client.get('/api/documents').json()['documents']], self.starting_ids)
        self.assertEqual(self.client.get('/api/snapshot').json()['_meta']['dataset'], 'demo')

    def test_extraction_failure_keeps_prior_snapshot_and_does_not_remove_demo_evidence(self):
        source = self.analysis / 'source' / 'good.txt'; source.write_text('Usable synthetic source')
        corrupt = self.analysis / 'source' / 'bad.pdf'; corrupt.write_text('This is not a PDF.')
        (self.analysis / 'manifest.json').write_text(json.dumps([
            {'id': 'T310', 'relative_path': 'good.txt'}, {'id': 'T311', 'relative_path': 'bad.pdf'},
        ]))
        prior = example_snapshot(reviewed=True)
        prior['meta']['name'] = 'Previously reviewed fictional portfolio'
        (self.data / 'snapshot.json').write_text(json.dumps(prior))
        before = (self.data / 'snapshot.json').read_bytes()
        result = self.run_import()
        self.assertFalse(result['snapshot_installed'])
        self.assertEqual(result['imported'], 1)
        self.assertEqual((self.data / 'snapshot.json').read_bytes(), before)
        ids = {d['id'] for d in self.client.get('/api/documents').json()['documents']}
        self.assertTrue(set(self.starting_ids).issubset(ids))
        self.assertIn('T310', ids)
        self.assertNotIn('T311', ids)

    def test_invalid_snapshot_is_rejected_before_mutating_current_index(self):
        source = self.analysis / 'source' / 'good.txt'; source.write_text('Valid source')
        (self.analysis / 'manifest.json').write_text(json.dumps([{'id': 'T320', 'relative_path': 'good.txt'}]))
        self.snapshot.write_text('{"documents": []}')
        with self.assertRaises(DocumentError):
            self.run_import()
        self.assertEqual([d['id'] for d in self.client.get('/api/documents').json()['documents']], self.starting_ids)
        self.assertFalse((self.data / 'snapshot.json').exists())


if __name__ == '__main__':
    unittest.main()

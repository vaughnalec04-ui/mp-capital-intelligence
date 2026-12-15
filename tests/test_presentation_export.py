"""Only public synthetic fixtures are materialized in these export tests."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess

import tempfile
import unittest
from unittest.mock import patch

from scripts.export_presentation import ROOT, copy_runtime, materialize, render_export


class PresentationExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.captured = materialize()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.tmp_path = Path(self.temporary.name)

    def test_default_export_ignores_runtime_environment(self):
        with patch.dict('os.environ', {'MP_DATA_DIR': str(self.tmp_path / 'unrelated-private-runtime')}):
            value = materialize()
        assert value['meta']['source_mode'] == 'demo'
        assert value['routes']['/api/snapshot']['meta']['id'] == 'public-synthetic-demo'
        assert not (self.tmp_path / 'unrelated-private-runtime').exists()


    def test_materialized_reads_include_every_source_chunk_and_related_record(self):
        captured = self.captured
        assert len(captured['documents']) == 6
        assert sum(len(item['chunks']) for item in captured['details'].values()) == captured['collection']['chunks']
        for document in captured['documents']:
            detail = captured['details'][document['id']]
            assert len(detail['chunks']) == detail['total_chunks']
            assert '/api/documents/' + document['id'] + '/relationships' in captured['routes']
        for finding in captured['scopes']['portfolio']['exceptions']['exceptions']:
            assert '/api/exceptions/' + finding['id'] + '/export' in captured['routes']
        assert captured['routes']['/api/intelligence/status']['enabled'] is False
        assert all(not connection['write_supported'] for connection in captured['routes']['/api/connections']['connections'])


    def test_single_html_inlines_actual_assets_and_modules_without_imports(self):
        captured, tmp_path = self.captured, self.tmp_path
        output = render_export(captured)
        assert 'Read-only presentation copy' in output
        assert "connect-src 'none'" in output
        assert 'src="/static/' not in output
        assert 'href="/static/' not in output
        assert 'type="module"' not in output
        assert '<link rel="stylesheet"' not in output
        assert 'data:image/svg+xml;base64,' in output
        assert 'data:image/jpeg;base64,' in output
        assert 'function openDocument(' in output
        assert 'function createWorkspace(' in output
        assert 'function createPresentationFetch(' in output
        script = re.findall(r'<script>(.*?)</script>', output, re.S)[0]
        assert not re.search(r'^\s*(import|export)\s', script, re.M)
        bundle = tmp_path / 'presentation.js'
        bundle.write_text(script)
        subprocess.run(['node', '--check', str(bundle)], check=True, capture_output=True)


    def test_source_content_cannot_terminate_the_embedded_json_script(self):
        captured = self.captured
        value = json.loads(json.dumps(captured))
        value['documents'][0]['filename'] = '</script><script>alert("source text")</script>'
        output = render_export(value)
        embedded = re.search(r'<script id="mp-presentation-data" type="application/json">(.*?)</script>', output, re.S)[1]
        assert '<script>' not in embedded
        assert json.loads(embedded)['documents'][0]['filename'].startswith('</script>')


    def test_private_runtime_is_backed_up_without_originals_or_source_mutation(self):
        tmp_path = self.tmp_path
        source, target = tmp_path / 'source', tmp_path / 'isolated'
        source.mkdir(); target.mkdir()
        (source / 'snapshot.json').write_text('{"synthetic_test_marker":true}')
        (source / 'originals').mkdir(); (source / 'originals' / 'private.bin').write_bytes(b'not copied')
        with sqlite3.connect(source / 'documents.sqlite3') as database:
            database.execute('CREATE TABLE marker(value TEXT)'); database.execute("INSERT INTO marker VALUES ('fictional')")
        before = hashlib.sha256((source / 'documents.sqlite3').read_bytes()).hexdigest()
        copy_runtime(source, target)
        with sqlite3.connect(target / 'documents.sqlite3') as database:
            database.execute("UPDATE marker SET value='changed only in temporary copy'")
        assert hashlib.sha256((source / 'documents.sqlite3').read_bytes()).hexdigest() == before
        assert not (target / 'originals').exists()
        with self.assertRaises(ValueError):
            copy_runtime(tmp_path / 'missing', target)

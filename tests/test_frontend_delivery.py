"""Verify the actual browser entry point can load its scripts, styles, and assets."""
from pathlib import Path
import re
import tempfile
import unittest
from fastapi.testclient import TestClient
from app.main import create_app


class FrontendDeliveryTests(unittest.TestCase):
    def test_entrypoint_and_its_local_dependencies_are_served(self):
        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(data_dir=directory)) as client:
                root = client.get('/')
                self.assertEqual(root.status_code, 200)
                self.assertIn('text/html', root.headers['content-type'])
                paths = re.findall(r'(?:src|href)="(/static/[^"]+)"', root.text)
                self.assertGreaterEqual(len(paths), 4)
                paths += ['/static/ui.js', '/static/charts.js', '/static/assets/independence-site.jpg']
                for path in paths:
                    with self.subTest(path=path):
                        response = client.get(path)
                        self.assertEqual(response.status_code, 200)
                        self.assertGreater(len(response.content), 50)
                self.assertIn('javascript', client.get('/static/app.js').headers['content-type'])
                self.assertIn('text/css', client.get('/static/style.css').headers['content-type'])
                # Neither the source index nor a private snapshot is a static asset.
                for path in ['/data/snapshot.json', '/data/documents.sqlite3', '/static/../data/snapshot.json']:
                    self.assertEqual(client.get(path).status_code, 404)


if __name__ == '__main__':
    unittest.main()

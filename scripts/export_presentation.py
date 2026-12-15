#!/usr/bin/env python3
"""Export the actual application UI and captured read APIs into one offline HTML.

Defaults to the public synthetic fixture, regardless of MP_DATA_DIR. Private
reviewed data is read only when --data-dir is supplied explicitly. Databases are
backed up into a temporary runtime before application initialization, so seeding
or interrupted-job recovery cannot modify the original runtime.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime
import html
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'app' / 'static'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@contextmanager
def isolated_environment(directory: Path):
    changes = {'MP_DATA_DIR': str(directory), 'MP_LLM_PROVIDER': 'disabled'}
    original = {key: os.environ.get(key) for key in changes}
    os.environ.update(changes)
    try:
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def copy_runtime(source: Path, destination: Path) -> None:
    if not source.is_dir() or not (source / 'snapshot.json').is_file() or not (source / 'documents.sqlite3').is_file():
        raise ValueError('--data-dir must be an indexed reviewed runtime containing snapshot.json and documents.sqlite3.')
    shutil.copy2(source / 'snapshot.json', destination / 'snapshot.json')
    for name in ('documents.sqlite3', 'operations.sqlite3'):
        if (source / name).is_file():
            with sqlite3.connect((source / name).resolve().as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(destination / name) as new:
                old.backup(new)


def materialize(data_dir: Path | None = None) -> dict:
    from fastapi.testclient import TestClient
    with tempfile.TemporaryDirectory(prefix='mp-presentation-') as tmp:
        directory = Path(tmp)
        if data_dir is not None:
            copy_runtime(data_dir.resolve(), directory)
        with isolated_environment(directory):
            from app.main import create_app
            with TestClient(create_app(directory, bootstrap_samples=data_dir is None)) as client:
                def get(path: str) -> dict:
                    response = client.get(path)
                    if response.status_code != 200:
                        raise ValueError(f'Could not capture {path}: HTTP {response.status_code}')
                    return response.json()

                snapshot = get('/api/snapshot')
                if data_dir is None and snapshot.get('meta', {}).get('mode') != 'demo':
                    raise ValueError('Default export must use synthetic data.')
                result = {'meta': {'exported_at': datetime.now(ZoneInfo('America/Chicago')).isoformat(timespec='seconds'), 'source_mode': snapshot.get('meta', {}).get('mode'), 'read_only': True}, 'routes': {'/api/snapshot': snapshot, '/api/public-context': get('/api/public-context')}, 'documents': [], 'details': {}, 'aliases': {}, 'scopes': {}}
                routes = result['routes']
                total = 1
                while len(result['documents']) < total:
                    page = get(f"/api/documents?limit=500&offset={len(result['documents'])}")
                    result['documents'].extend(page['documents']); total = page['total']; result['collection'] = page['collection']
                    if not page['documents']:
                        break
                for doc in result['documents']:
                    identifier = doc['id']; path = '/api/documents/' + quote(identifier, safe='')
                    detail = get(path + '?limit=1000'); chunks = list(detail['chunks'])
                    while len(chunks) < detail['total_chunks']:
                        batch = get(path + f'?limit=1000&offset={len(chunks)}')['chunks']
                        if not batch:
                            raise ValueError(f'Incomplete source extraction for {identifier}.')
                        chunks.extend(batch)
                    detail['chunks'] = chunks; detail['has_more'] = False
                    result['details'][identifier] = detail
                    for alias in [identifier, doc['source_id'], *[a['source_id'] for a in doc.get('aliases', [])]]:
                        result['aliases'][alias] = identifier
                    for name in ('analysis', 'relationships'):
                        routes[path + '/' + name] = get(path + '/' + name)
                    routes['/api/document-context/' + quote(identifier, safe='')] = get('/api/document-context/' + quote(identifier, safe=''))
                project_ids = {'portfolio', *[p['id'] for p in snapshot.get('breakdown', {}).get('projects', [])]}
                project_ids.update(doc['project'] for doc in result['documents'] if doc.get('project'))
                for project in sorted(project_ids):
                    query = '?project=' + quote('' if project == 'portfolio' else project, safe='')
                    result['scopes'][project] = {name: get('/api/' + name + query + ('&limit=1000' if name == 'activity' else '')) for name in ('exceptions', 'actions', 'activity')}
                for item in result['scopes']['portfolio']['exceptions']['exceptions']:
                    path = '/api/exceptions/' + quote(item['id'], safe='')
                    routes[path] = get(path); routes[path]['allowed_actions'] = []
                    routes[path + '/export'] = get(path + '/export')
                for item in result['scopes']['portfolio']['actions']['actions']:
                    path = '/api/actions/' + quote(item['id'], safe=''); routes[path] = get(path)
                for invoice in snapshot.get('invoices', []):
                    for identifier in {invoice.get('id') or invoice.get('source_id')} - {None, ''}:
                        path = '/api/investigations/invoice/' + quote(identifier, safe='')
                        routes[path] = get(path)
                jobs = get('/api/jobs?limit=100')
                for job in jobs['jobs']:
                    if job.get('status') in {'running', 'queued', 'analyzing'} or job.get('analysis', {}).get('status') in {'running', 'queued'}:
                        job['captured_status'] = job['status']; job['status'] = 'captured_at_export'
                        job['message'] = 'Captured processing state; no processing runs in this presentation copy.'
                        if job.get('analysis'):
                            job['analysis']['captured_status'] = job['analysis']['status']; job['analysis']['status'] = 'captured_at_export'
                    routes['/api/jobs/' + quote(job['job_id'], safe='')] = job
                routes['/api/jobs'] = jobs
                disabled = {'provider': 'disabled', 'model': None, 'enabled': False, 'configured': False, 'connection_state': 'disabled', 'last_call_at': None, 'last_error': None, 'configuration_issues': [], 'capabilities': ['offline_evidence_search'], 'notice': 'Read-only presentation copy. No live model, server, SAP, MyTrack, SharePoint, or identity connection is active.'}
                routes['/api/intelligence/status'] = disabled
                connections = get('/api/connections')
                connections['llm'] = disabled
                connections['runtime'] = {'mode': 'read_only_presentation', 'authenticated': False, 'external_writebacks': False}
                for connection in connections['connections']:
                    connection.update(status='presentation_only' if connection['id'] == 'local' else 'not_connected', read_supported=connection['id'] == 'local', write_supported=False)
                    if connection['id'] == 'local':
                        connection.update(name='Embedded evidence collection', description='Captured source text and reviewed records. Uploads and processing require the full application.', capabilities=['Read stored text and citations', 'Inspect captured extraction and findings', 'Export reviewed registers'], requirements=['Use the full application for originals, new uploads and saved actions'])
                routes['/api/connections'] = connections
                routes['/api/capabilities'] = {'mode': 'read_only_presentation', 'operational': ['captured_reviewed_analytics', 'offline_evidence_search', 'stored_source_navigation', 'audit_exports'], 'configuration_required': [], 'planned': [], 'requires_full_application': ['document_upload', 'exception_lifecycle', 'local_action_proposals', 'document_controls', 'model_answers'], 'financial_approval_enabled': False, 'external_writebacks_enabled': False, 'llm': disabled}
                routes['/api/health'] = {'status': 'presentation_copy', 'mode': 'read_only_presentation', 'ai_connected': False, 'sap_connected': False, 'external_writebacks': False, 'library': result['collection']}
                return result


def bundle_modules(static: Path = STATIC) -> str:
    """Bundle this small dependency graph without eval, dynamic imports or a toolchain."""
    names = ['ui.js', 'charts.js', 'workspace.js', 'insights.js', 'investigations.js', 'presentation.js', 'app.js']
    pieces = ['(()=>{\nconst __modules = Object.create(null);\n']
    import_re = re.compile(r"^import\s*\{([^}]+)\}\s*from\s*['\"]\./([^'\"]+)['\"];?\s*$", re.M)
    for name in names:
        code = (static / name).read_text(encoding='utf-8')
        def replace_import(match):
            fields = re.sub(r'\b(\w+)\s+as\s+(\w+)\b', r'\1: \2', match[1])
            return f'const {{{fields}}} = __modules[{json.dumps(match[2])}];'
        code = import_re.sub(replace_import, code)
        exported = re.findall(r'^export\s+(?:async\s+)?(?:function|const|let)\s+([\w$]+)', code, re.M)
        code = re.sub(r'^export\s+', '', code, flags=re.M)
        if re.search(r'^\s*(?:import|export)\s', code, re.M):
            raise ValueError(f'Unsupported module syntax in {name}; update exporter before release.')
        if name == 'app.js':
            pieces.append('__modules["presentation.js"].installPresentation(JSON.parse(document.getElementById("mp-presentation-data").textContent));\n')
        pieces.append(f'__modules[{json.dumps(name)}]=(()=>{{\n{code}\nreturn {{{",".join(exported)}}};\n}})();\n')
    pieces.append('})();')
    return ''.join(pieces)


def asset_url(name: str) -> str:
    path = (STATIC / name).resolve()
    if not path.is_relative_to(STATIC.resolve()) or not path.is_file():
        raise ValueError(f'Missing or unsafe static asset: {name}')
    mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    return 'data:' + mime + ';base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def render_export(data: dict) -> str:
    shell = (STATIC / 'index.html').read_text(encoding='utf-8')
    styles = '\n'.join((STATIC / filename).read_text(encoding='utf-8') for filename in ('style.css', 'workspace.css', 'enhancements.css'))
    styles += '\n.presentation-banner{position:sticky;top:0;z-index:70;padding:10px 18px;background:#173e63;color:#fff;font:500 12px/1.5 system-ui;text-align:center}.sidebar{top:38px}.presentation-notice{font-size:12px;line-height:1.6;padding:12px 14px;background:#edf4fc;border:1px solid #c9daec;border-radius:8px;color:#375673;margin:10px 0 14px}.presentation-notice+*{margin-top:12px}[data-presentation-blocked]{cursor:not-allowed!important;opacity:.55}.presentation-banner strong{font-weight:700}@media(max-width:600px){.presentation-banner{text-align:left;font-size:11px}.sidebar{top:54px}}@media print{.presentation-banner{position:static;color:#173e63;background:white;border-bottom:1px solid #c9daec}}\n'
    styles = re.sub(r'/static/([^\s\"\'()]+)', lambda m: asset_url(m[1]), styles)
    shell = re.sub(r'<link rel="stylesheet"[^>]+>', '', shell)
    shell = shell.replace('</head>', '<style>' + styles.replace('</style', '<\\/style') + '</style>\n</head>')
    shell = re.sub(r'/static/(assets/[^\s\"\'<>]+)', lambda m: asset_url(m[1]), shell)
    date = html.escape(data['meta']['exported_at'].replace('T', ' '))
    banner = f'<div class="presentation-banner" role="note"><strong>Read-only presentation copy</strong> · {date} · Use the full application for uploads and saved actions.</div>'
    shell = shell.replace('<body>', '<body>\n' + banner)
    encoded = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    bundle = re.sub(r'/static/(assets/[A-Za-z0-9_.-]+)', lambda m: asset_url(m[1]), bundle_modules())
    scripts = '<script id="mp-presentation-data" type="application/json">' + encoded + '</script>\n<script>' + bundle.replace('</script', '<\\/script') + '</script>'
    shell = re.sub(r'<script type="module" src="/static/app.js"></script>', lambda _: scripts, shell)
    csp = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
    shell = shell.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="' + csp + '">')
    return shell


def export_presentation(output: Path, data_dir: Path | None = None) -> dict:
    data = materialize(data_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_export(data), encoding='utf-8')
    return {'output': str(output.resolve()), 'bytes': output.stat().st_size, 'documents': len(data['documents']), 'source_sections': sum(len(d['chunks']) for d in data['details'].values()), 'source_mode': data['meta']['source_mode'], 'read_only': True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, help='Explicit indexed private reviewed runtime. Omit for public synthetic data.')
    parser.add_argument('--output', type=Path, default=ROOT / 'local-artifacts' / 'MP_Capital_Intelligence.html')
    args = parser.parse_args()
    print(json.dumps(export_presentation(args.output, args.data_dir), indent=2))


if __name__ == '__main__':
    main()

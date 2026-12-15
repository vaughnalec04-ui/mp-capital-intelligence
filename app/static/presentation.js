// Used only by scripts/export_presentation.py. The canonical application never imports this file.
const READ_ONLY = 'Read-only presentation copy. Use the full application for uploads, saved review decisions, actions, and model-assisted answers.';
const own = (object, key) => Object.prototype.hasOwnProperty.call(object || {}, key);
const copy = value => JSON.parse(JSON.stringify(value));
const integer = (value, fallback, max = 1000) => Math.max(0, Math.min(max, Number.parseInt(value, 10) || fallback));
const inScope = (doc, kind, project) => [{kind: doc.kind, project: doc.project}, ...(doc.upload_scopes || [])].some(scope => (!kind || scope.kind === kind) && (!project || project === 'portfolio' || scope.project === project));

export function createPresentationFetch(data) {
  const response = (body, status = 200) => new Response(JSON.stringify(copy(body)), {status, headers: {'Content-Type': 'application/json'}});
  const fail = (message, status = 404) => response({detail: message}, status);
  const resolve = id => data.aliases[id] || id;
  return async function presentationFetch(input, options = {}) {
    const method = String(options.method || input?.method || 'GET').toUpperCase();
    if (method !== 'GET') return fail(READ_ONLY, 405);
    let url;
    try { url = new URL(typeof input === 'string' || input instanceof URL ? String(input) : input.url, 'https://presentation.invalid'); }
    catch { return fail('This address is not part of the presentation.', 400); }
    if (url.origin !== 'https://presentation.invalid') return fail('Network access is disabled in this presentation copy.', 403);
    const path = url.pathname, q = url.searchParams;
    if (!path.startsWith('/api/')) return fail('This resource is not included in the presentation.');
    if (/\/(?:download|preview)$/.test(path)) return fail('Original available in the full application. This copy contains extracted evidence only.', 410);
    if (path === '/api/documents') {
      const text = (q.get('q') || '').toLocaleLowerCase();
      const rows = data.documents.filter(doc => inScope(doc, q.get('kind'), q.get('project')) && (!text || [doc.filename, doc.source_id, doc.relative_path, ...(data.details[doc.id]?.chunks || []).map(c => c.text)].join(' ').toLocaleLowerCase().includes(text)));
      const limit = integer(q.get('limit'), 200, 500), offset = integer(q.get('offset'), 0, Number.MAX_SAFE_INTEGER);
      return response({documents: rows.slice(offset, offset + limit), total: rows.length, limit, offset, collection: data.collection});
    }
    const match = path.match(/^\/api\/documents\/([^/]+)(?:\/(analysis|relationships))?$/);
    if (match) {
      const requested = decodeURIComponent(match[1]), id = resolve(requested), detail = data.details[id];
      if (!detail) return fail('This source is not installed in the exported evidence collection.');
      if (match[2]) return own(data.routes, `/api/documents/${encodeURIComponent(id)}/${match[2]}`) ? response(data.routes[`/api/documents/${encodeURIComponent(id)}/${match[2]}`]) : fail('This source record was not available at export.');
      const page = q.has('page') ? Number(q.get('page')) : null, row = q.has('row') ? Number(q.get('row')) : null;
      const sheet = q.get('sheet'), locator = q.get('locator'), limit = integer(q.get('limit'), 500), offset = integer(q.get('offset'), 0, Number.MAX_SAFE_INTEGER);
      const chunks = detail.chunks.filter(c => (page === null || c.page === page) && (!sheet || c.sheet === sheet) && (row === null || (c.row_start != null && c.row_end != null && c.row_start <= row && c.row_end >= row)) && (!locator || c.locator === locator));
      return response({...detail, document: {...detail.document, requested_id: requested}, chunks: chunks.slice(offset, offset + limit), requested_page: page, requested_row: row, requested_sheet: sheet, requested_locator: locator, limit, offset, total_chunks: chunks.length, has_more: offset + limit < chunks.length, evidence_available: chunks.length > 0, notice: chunks.length ? null : 'No stored passage matches this locator. Original available in the full application.'});
    }
    if (path === '/api/search') {
      const query = (q.get('q') || '').trim(), tokens = query.toLocaleLowerCase().match(/[\p{L}\p{N}_]+/gu) || [];
      const limit = integer(q.get('limit'), 30, 100), exact = data.details[resolve(query)];
      let candidates = [], mode = exact ? 'source_id' : 'all_terms';
      for (const doc of data.documents) {
        if (!inScope(doc, q.get('kind'), q.get('project')) || (exact && doc.id !== exact.document.id)) continue;
        for (const chunk of data.details[doc.id]?.chunks || []) {
          const haystack = [chunk.text, doc.filename, doc.source_id, doc.kind, doc.project].join(' ').toLocaleLowerCase();
          const matches = tokens.filter(token => haystack.includes(token)).length;
          if (exact || (tokens.length && matches)) candidates.push({...chunk, chunk_id: chunk.id, source_id: exact ? query : doc.source_id, document_id: doc.id, filename: doc.filename, project: doc.project, kind: doc.kind, format: doc.format, score: matches, snippet: chunk.text.slice(0, 650), download_url: null, preview_url: null});
        }
      }
      if (!exact) { const all = candidates.filter(c => c.score === tokens.length); if (all.length) candidates = all; else mode = tokens.length ? 'any_term' : 'empty'; candidates.sort((a, b) => b.score - a.score || a.chunk_id - b.chunk_id); }
      return response({query, results: candidates.slice(0, limit), total: candidates.length, returned: Math.min(limit, candidates.length), match_mode: mode, truncated: candidates.length > limit, notice: 'Offline text matching in the exported collection; no model or server request.'});
    }
    if (['/api/exceptions', '/api/actions', '/api/activity'].includes(path)) {
      const project = q.get('project') || 'portfolio', scope = data.scopes[project];
      if (!scope) return fail('This project scope was not included in the export.');
      const result = copy(scope[path.slice(5)]);
      if (path === '/api/exceptions') {
        result.exceptions = result.exceptions.filter(item => ['status', 'severity', 'method'].every(key => !q.get(key) || item[key] === q.get(key)));
        const active = new Set(['open', 'acknowledged', 'investigating']);
        result.summary = {total: result.exceptions.length, amounts_are_not_additive: true, high_open: result.exceptions.filter(e => active.has(e.status) && e.severity === 'high').length, unassigned: result.exceptions.filter(e => active.has(e.status) && !e.owner).length};
        for (const status of ['open', 'acknowledged', 'investigating', 'resolved', 'dismissed', 'archived']) result.summary[status] = result.exceptions.filter(e => e.status === status).length;
      }
      if (path === '/api/activity') result.events = result.events.slice(0, integer(q.get('limit'), 200));
      return response(result);
    }
    const contextMatch = path.match(/^\/api\/document-context\/([^/]+)$/);
    if (contextMatch) {
      const route = '/api/document-context/' + encodeURIComponent(resolve(decodeURIComponent(contextMatch[1])));
      return own(data.routes, route) ? response(data.routes[route]) : fail('This document context was not included in the export.');
    }
    if (path === '/api/jobs') return response({jobs: (data.routes[path]?.jobs || []).slice(0, integer(q.get('limit'), 20, 100))});
    if (own(data.routes, path)) return response(data.routes[path]);
    return fail('This record is not included in the read-only presentation copy.');
  };
}

export function installPresentation(data) {
  window.fetch = createPresentationFetch(data);
  const selector = '[data-upload],[data-propose-invoice],[data-investigation-action],[data-ops-propose],[data-ops-propose-exception],[data-ops-propose-document],[data-ops-analyze],[data-ops-analyze-model],[data-ops-prompt],[data-ops-clear-chat],input[type="file"],#ops-drop-zone,#upload-zone';
  const formSelector = '[data-ops-form="upload"],[data-ops-form="exception-event"],[data-ops-form="action"],[data-ops-form="chat"]';
  const notice = (container, message = READ_ONLY) => {
    if (!container || container.querySelector(':scope > .presentation-notice')) return;
    const paragraph = document.createElement('p'); paragraph.className = 'presentation-notice'; paragraph.textContent = message; container.prepend(paragraph);
  };
  const disable = element => {
    element.setAttribute('aria-disabled', 'true'); element.title = READ_ONLY; element.dataset.presentationBlocked = 'true';
    if ('disabled' in element) element.disabled = true;
  };
  const decorate = () => {
    const intakeBadge = document.querySelector('#ops-upload-form .ops-panel-heading .chip');
    if (intakeBadge && intakeBadge.textContent !== 'Read-only copy') { intakeBadge.textContent = 'Read-only copy'; intakeBadge.className = 'chip gray'; }
    for (const element of document.querySelectorAll(selector)) if (!element.dataset.presentationBlocked) disable(element);
    for (const form of document.querySelectorAll(formSelector)) {
      notice(form, form.dataset.opsForm === 'chat' ? 'Model answers are unavailable in this presentation copy. Use Evidence explorer to search the embedded source text and follow citations.' : READ_ONLY);
      for (const control of form.querySelectorAll('button,input,select,textarea')) if (!control.dataset.presentationBlocked) disable(control);
    }
    for (const link of document.querySelectorAll('a[href]')) {
      const href = link.getAttribute('href');
      if (/^\/api\/.+\/(download|preview)(?:#|$)/.test(href) || /^https?:/i.test(href)) {
        link.dataset.presentationBlocked = 'true'; link.setAttribute('aria-disabled', 'true'); link.removeAttribute('href');
        link.title = 'Original available in the full application. External navigation is disabled in this copy.';
        if (/^\/api\//.test(href)) link.textContent = 'Original available in full application';
      }
    }
    const intake = document.querySelector('.ops-intake-form-panel'); if (intake) notice(intake, 'Presentation copy: ingestion and processing controls are unavailable. Existing extraction results remain inspectable.');
  };
  document.addEventListener('click', event => {
    if (event.target.closest('[data-presentation-blocked],'+selector)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  document.addEventListener('submit', event => { if (event.target.matches(formSelector)) { event.preventDefault(); event.stopImmediatePropagation(); } }, true);
  for (const type of ['dragenter', 'dragover', 'drop']) document.addEventListener(type, event => { event.preventDefault(); event.stopImmediatePropagation(); }, true);
  new MutationObserver(decorate).observe(document.body, {subtree: true, childList: true});
  decorate();
  window.__MP_PRESENTATION__ = Object.freeze({readOnly: true, exportedAt: data.meta.exported_at, sourceMode: data.meta.source_mode, documents: data.documents.length});
}

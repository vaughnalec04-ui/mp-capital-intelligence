import {esc, icon, chip, money, number, api, showDrawer, showModal, closeModal, toast} from './ui.js';

const ACTIVE = new Set(['open', 'acknowledged', 'investigating']);
const METHOD = {reviewed_snapshot: 'Reviewed finding', deterministic: 'Deterministic control', llm_assisted: 'Model-assisted review', manual: 'Reviewer flag'};
const STATUS = {open: 'Open', acknowledged: 'Acknowledged', investigating: 'Investigating', resolved: 'Resolved', dismissed: 'Dismissed', archived: 'Archived'};
const ACTION_LABELS = {
  flag_invoice: 'Flag invoice for review', request_documents: 'Request supporting documents',
  dispute_line: 'Draft line-item dispute', propose_adjustment: 'Propose invoice adjustment',
  contractor_response: 'Record contractor response', escalate: 'Escalate a contractual issue',
  request_approval: 'Request invoice approval',
};
const MODES = {
  model_synthesis: {label: 'Model-assisted answer', tone: 'purple'},
  reviewed_answer: {label: 'Reviewed analysis', tone: 'blue'},
  evidence_only: {label: 'Evidence retrieval', tone: 'blue'},
  insufficient_evidence: {label: 'Insufficient evidence', tone: 'amber'},
};
const FILE_TYPES = /\.(pdf|xlsx|csv|docx|txt|md|zip)$/i;
const terminalJob = job => !['queued', 'running', 'analyzing'].includes(job.status) && !['queued', 'running'].includes(job.analysis?.status);
const evidenceList = value => Array.isArray(value) ? value : value && typeof value === 'object' ? [value] : [];
const textValue = value => value == null ? 'Not established' : typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value);
const bounded = (value, size = 220) => String(value ?? '').length > size ? String(value).slice(0, size) + '…' : String(value ?? '');
const jsonOptions = body => ({method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
const statusTone = status => ({open: 'coral', acknowledged: 'blue', investigating: 'purple', resolved: 'green', dismissed: 'gray', archived: 'gray'}[status] || 'gray');
const controlTone = status => ({passed: 'green', flagged: 'coral', partial: 'amber', not_evaluated: 'amber'}[status] || 'gray');
const titleCase = value => String(value ?? '').replaceAll('_', ' ').replace(/^./, s => s.toUpperCase());

export function formatTimestamp(value) {
  if (!value) return 'Not recorded';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
  }).format(parsed);
}

export function parseAmountCents(value) {
  const input = String(value ?? '').trim();
  if (!/^-?\d+(?:\.\d{1,2})?$/.test(input)) throw new Error('Enter a signed dollar amount with at most two decimal places, such as -120.00.');
  const negative = input.startsWith('-');
  const [whole, fractional = ''] = input.replace(/^-/, '').split('.');
  const cents = BigInt(whole) * 100n + BigInt(fractional.padEnd(2, '0'));
  if (cents > 100_000_000_000_000n) throw new Error('The proposed amount exceeds the supported adjustment limit.');
  return Number(cents) * (negative ? -1 : 1);
}

export function buildActionPayload(values) {
  const targetKey = {invoice: 'invoice_id', exception: 'exception_id', document: 'document_id'}[values.target_kind];
  if (!targetKey || !String(values[targetKey] || '').trim()) throw new Error('Choose one primary invoice, exception, or document for this action.');
  const payload = {type: values.type, actor: String(values.actor || '').trim(), reason: String(values.reason || '').trim(),
    details: String(values.details || ''), [targetKey]: String(values[targetKey]).trim()};
  if (String(values.owner || '').trim()) payload.owner = String(values.owner).trim();
  if (values.type === 'propose_adjustment') payload.amount_cents = parseAmountCents(values.amount);
  return payload;
}

export function exceptionTransitions(status) {
  const result = [];
  if (status !== 'archived') result.push({id: 'assign', label: 'Assign investigation'});
  if (status === 'open') result.push({id: 'acknowledge', label: 'Acknowledge'});
  if (['open', 'acknowledged'].includes(status)) result.push({id: 'investigate', label: 'Start investigation'});
  if (ACTIVE.has(status)) result.push({id: 'resolve', label: 'Resolve exception'}, {id: 'dismiss', label: 'Dismiss exception'});
  if (['resolved', 'dismissed'].includes(status)) result.push({id: 'archive', label: 'Archive'});
  if (['resolved', 'dismissed', 'archived'].includes(status)) result.push({id: 'reopen', label: 'Reopen investigation'});
  return result;
}

export function filterExceptions(rows, filters = {}) {
  const query = String(filters.query || '').trim().toLocaleLowerCase();
  const severityOrder = {high: 0, medium: 1, low: 2};
  return rows.filter(row => {
    if (filters.status === 'active' && !ACTIVE.has(row.status)) return false;
    if (filters.status && !['all', 'active'].includes(filters.status) && row.status !== filters.status) return false;
    if (filters.severity && filters.severity !== 'all' && row.severity !== filters.severity) return false;
    if (filters.method && filters.method !== 'all' && row.method !== filters.method) return false;
    if (query && ![row.title, row.description, row.id, row.owner, row.project, row.category].join(' ').toLocaleLowerCase().includes(query)) return false;
    return true;
  }).sort((a, b) => (severityOrder[a.severity] ?? 3) - (severityOrder[b.severity] ?? 3) || String(b.updated_at || '').localeCompare(String(a.updated_at || '')) || String(a.id).localeCompare(String(b.id)));
}

function sourceLink(source, label) {
  const id = source.source_id || source.document_id;
  if (!id) return '<span class="ops-note">Source link unavailable</span>';
  return `<button type="button" class="ops-source" data-ops-source="${esc(id)}" data-ops-locator="${esc(source.locator || '')}">${icon('document')}<span>${esc(label || source.filename || id)}${source.locator ? `<small>${esc(source.locator)}</small>` : ''}</span>${icon('arrowUp')}</button>`;
}

function evidenceCards(evidence = []) {
  if (!evidence.length) return '<p class="ops-note">No supporting source reference has been supplied. Treat this record as incomplete.</p>';
  return evidence.map(item => `<article class="ops-evidence">${sourceLink(item)}${item.kind ? `<span class="ops-note">${esc(titleCase(item.kind))}</span>` : ''}${item.quote ? `<blockquote>${esc(item.quote)}</blockquote>` : '<p class="ops-note">Inspect the source; no excerpt was retained with this reference.</p>'}</article>`).join('');
}

export function renderChatTurn(turn, index = 0) {
  const mode = MODES[turn.response?.mode] || {label: 'Evidence response', tone: 'gray'};
  const response = turn.response;
  const citations = response?.citations || [];
  const citationIndex = new Map(citations.map((citation, i) => [String(citation.id), i + 1]));
  const claims = response?.claims || [];
  const claimHTML = claims.map(claim => {
    const ids = [...new Set((claim.citation_ids || []).map(String))].filter(id => citationIndex.has(id));
    return `<div class="ops-answer-claim"><p>${esc(ids.length ? claim.text : 'This statement could not be displayed because its supporting citation was unavailable.')}</p>${claim.kind === 'reviewed_finding' ? `<small class="ops-claim-origin">Reviewed finding${claim.finding_id ? ' · ' + esc(claim.finding_id) : ''}${claim.amount_meaning ? ' · ' + esc(claim.amount_meaning) : ''}</small>` : claim.kind === 'model_interpretation' ? '<small class="ops-claim-origin">Model interpretation · inspect the cited evidence</small>' : ''}${ids.length ? `<div class="ops-inline-citations">${ids.map(id => `<button type="button" data-ops-citation="ops-citation-${index}-${citationIndex.get(id)}" aria-label="Inspect source ${citationIndex.get(id)}">${icon('document')}${citationIndex.get(id)}</button>`).join('')}</div>` : '<span class="ops-note ops-warning-text">No supporting citation was returned for this statement.</span>'}</div>`;
  }).join('');
  return `<section class="ops-conversation-turn" aria-label="Question and answer">
    <div class="ops-question"><span class="ops-turn-label">YOUR QUESTION</span><p>${esc(turn.question)}</p></div>
    <div class="ops-answer">
      ${turn.pending ? `<div class="ops-working" role="status"><span class="loader"></span><span>Retrieving the supporting evidence…</span></div>` : turn.error ? `<div class="ops-inline-error" role="alert">${esc(turn.error)}</div>` : `
        <div class="ops-answer-meta">${chip(mode.label, mode.tone)}<span>${esc(formatTimestamp(response?.generated_at))}</span>${response?.mode === 'model_synthesis' ? `<span>${esc(response.provider || '')}${response.model ? ' · ' + esc(response.model) : ''}</span>` : ''}</div>
        <div class="ops-answer-content">${claims.length ? claimHTML : `<p>${esc(response?.answer || 'No answer was returned.')}</p>`}</div>
        ${citations.length ? `<details class="ops-citation-list" open><summary>${number(citations.length)} source ${citations.length === 1 ? 'reference' : 'references'}</summary>${citations.map((citation, i) => `<article class="ops-evidence" id="ops-citation-${index}-${i + 1}" tabindex="-1"><span class="ops-reference-number">${i + 1}</span>${sourceLink(citation)}${citation.quote ? `<blockquote>${esc(citation.quote)}</blockquote>` : ''}</article>`).join('')}</details>` : ''}
        ${(response?.limitations || []).length ? `<div class="ops-answer-limits"><strong>Scope of this answer</strong><ul>${response.limitations.map(item => `<li>${esc(item)}</li>`).join('')}</ul></div>` : ''}
        ${response?.fallback_reason ? `<p class="ops-note ops-warning-text">${esc(response.fallback_reason)}</p>` : ''}`}
    </div>
  </section>`;
}

export function renderExceptionRows(rows, projectName = value => value || 'Portfolio') {
  if (!rows.length) return '<tr><td colspan="6"><div class="ops-empty"><h3>No exceptions match this view</h3><p>Try another status or project. An empty queue does not establish that every charge has been validated.</p></div></td></tr>';
  return rows.map(row => `<tr>
    <td>${chip(titleCase(row.severity), row.severity === 'high' ? 'coral' : row.severity === 'medium' ? 'amber' : 'blue')}</td>
    <td class="ops-case-cell"><button type="button" class="ops-record-title" data-ops-exception="${esc(row.id)}">${esc(row.title)}</button><p>${esc(bounded(row.description))}</p><span class="ops-row-meta">${esc(projectName(row.project))} <span>·</span> ${esc(row.category || row.id)}</span></td>
    <td><span class="ops-method">${esc(METHOD[row.method] || titleCase(row.method))}</span><small class="ops-cell-note">${esc(row.determination === 'explained' ? 'Explained / consistent' : row.determination === 'observation' ? 'Observation' : 'Suspected discrepancy')}</small></td>
    <td class="ops-impact"><strong>${Number.isSafeInteger(row.amount_cents) ? esc(money(row.amount_cents / 100)) : 'Not quantified'}</strong><small>${esc(row.amount_label || 'No financial impact has been established.')}</small></td>
    <td><span>${esc(row.owner || 'Unassigned')}</span></td>
    <td>${chip(STATUS[row.status] || titleCase(row.status), statusTone(row.status))}<small class="ops-cell-note">${esc(formatTimestamp(row.updated_at))}</small></td>
  </tr>`).join('');
}

function formError(form, message) {
  const error = form.querySelector('.ops-form-error');
  if (error) { error.textContent = message || ''; error.hidden = !message; }
}

function downloadJSON(filename, value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + '\n'], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function readSession(key, fallback) {
  try { const value = sessionStorage.getItem(key); return value ? JSON.parse(value) : fallback; } catch { return fallback; }
}
function writeSession(key, value) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* Session storage is optional. */ } }

export function createWorkspace(context) {
  const state = {
    route: null, token: 0, container: null, controller: null, drawerController: null, modalController: null,
    exceptions: [], exceptionFilters: {status: 'active', severity: 'all', method: 'all', query: ''},
    selectedException: null, actions: [], actionTypes: [], auditEvents: [], jobs: [], files: [], uploadValues: {},
    uploadError: '', uploadBusy: false, uploadPoll: null, conversations: new Map(), modelStatus: null,
    documents: [], connections: null, chatBusy: false, actor: readSession('mp-local-reviewer', ''),
  };
  const detailReturns = new WeakMap();
  const snapshot = () => context.getSnapshot?.() || {};
  const project = () => context.getProject?.() || 'portfolio';
  const projects = () => snapshot().breakdown?.projects || [];
  const projectName = id => id === 'portfolio' || !id ? 'Portfolio' : projects().find(p => p.id === id)?.name || id;
  const dataset = () => `${snapshot().meta?.mode || 'unknown'}:${snapshot().meta?.snapshot_id || snapshot().meta?.id || snapshot().meta?.as_of || 'current'}`;
  const conversationKey = () => `${dataset()}:${project()}`;
  const turns = () => { const key = conversationKey(); if (!state.conversations.has(key)) state.conversations.set(key, []); return state.conversations.get(key); };
  const report = (message, tone = 'normal') => (context.notify || toast)(message, tone);
  const queryScope = () => project() === 'portfolio' ? '' : project();
  const current = (route, token) => state.route === route && state.token === token && state.container?.isConnected;
  const scopeSelect = () => `<label class="ops-select-label"><span>Project scope</span><select data-project-select aria-label="Project scope"><option value="portfolio">All projects</option>${projects().map(p => `<option value="${esc(p.id)}" ${project() === p.id ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>`;
  const header = (title, description, actions = '', scoped = true) => `<header class="ops-page-heading"><div><span class="ops-eyebrow">MP MATERIALS / CAPITAL INTELLIGENCE</span><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="ops-heading-actions">${scoped ? scopeSelect() : ''}${actions}</div></header>`;
  const frame = html => `<div id="ops-workspace" class="ops-workspace">${html}</div>`;
  const loading = label => `<div class="ops-loading" role="status"><span class="loader"></span><p>${esc(label)}</p></div>`;
  const failure = (label, error) => `<div class="ops-inline-error" role="alert"><strong>${esc(label)}</strong><p>${esc(error.message || error)}</p><button type="button" class="btn secondary" data-ops-reload>${icon('refresh')}Retry</button></div>`;

  function renderExceptions() {
    const f = state.exceptionFilters;
    return frame(header('Exception workspace', 'Investigate discrepancies, preserve the evidence, and record review decisions.', `<button type="button" class="btn secondary" data-ops-reload>${icon('refresh')}Refresh</button>`) + `
      <div class="ops-summary-strip" id="ops-exception-summary" aria-live="polite"><span>Loading the review queue…</span></div>
      <section class="ops-panel">
        <div class="ops-toolbar">
          <label class="ops-search">${icon('search')}<input id="ops-exception-search" type="search" placeholder="Find an issue, project or owner" value="${esc(f.query)}" aria-label="Search exceptions"></label>
          <label class="ops-field compact"><span>Status</span><select data-ops-filter="status"><option value="active" ${f.status === 'active' ? 'selected' : ''}>Active investigations</option><option value="all" ${f.status === 'all' ? 'selected' : ''}>All statuses</option>${Object.entries(STATUS).map(([id, label]) => `<option value="${id}" ${f.status === id ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
          <label class="ops-field compact"><span>Severity</span><select data-ops-filter="severity"><option value="all">All severities</option>${['high', 'medium', 'low'].map(s => `<option value="${s}" ${f.severity === s ? 'selected' : ''}>${titleCase(s)}</option>`).join('')}</select></label>
          <label class="ops-field compact"><span>Detection</span><select data-ops-filter="method"><option value="all">All methods</option>${Object.entries(METHOD).map(([id, label]) => `<option value="${id}" ${f.method === id ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
        </div>
        <p class="ops-table-context">Referenced amounts describe different populations and may overlap. They are not a savings total.</p>
        <div class="ops-table-scroll"><table class="ops-table ops-exception-table"><thead><tr><th>Severity</th><th>Investigation</th><th>Detection / evidence</th><th>Referenced amount</th><th>Owner</th><th>Status</th></tr></thead><tbody id="ops-exception-rows"><tr><td colspan="6">${loading('Loading exceptions')}</td></tr></tbody></table></div>
        <div class="ops-table-footer" id="ops-exception-count"></div>
      </section>`);
  }

  function renderAssistant() {
    return frame(header('Evidence assistant', 'Ask about the collection and inspect the records behind every answer.', `<button type="button" class="btn secondary" data-ops-clear-chat>${icon('refresh')}New conversation</button>`) + `
      <div class="ops-assistant-status" id="ops-assistant-status" aria-live="polite">Checking analysis mode…</div>
      <div class="ops-assistant-layout">
        <section class="ops-chat-panel">
          <div class="ops-chat-transcript" id="ops-chat-transcript" aria-live="polite" aria-relevant="additions text">${renderTranscript()}</div>
          <form class="ops-composer" data-ops-form="chat"><label for="ops-chat-question">Ask a question about the evidence</label><div class="ops-composer-input"><textarea id="ops-chat-question" name="question" rows="2" maxlength="1000" placeholder="Which charges need additional support, and what evidence is missing?" required ${state.chatBusy ? 'disabled' : ''}></textarea><button class="btn primary" type="submit" ${state.chatBusy ? 'disabled' : ''}>${icon('arrow')}Ask</button></div><p class="ops-note">Enter to send · Shift+Enter for a new line. Conversation stays in this browser session.</p><p class="ops-form-error" role="alert" hidden></p></form>
        </section>
        <aside class="ops-assistant-guide"><h2>Follow a question to its evidence</h2><p>The assistant can retrieve source passages, explain reviewed findings, and use a configured model for cited synthesis.</p><h3>Start with a question</h3>${[
          'Which rate differences are supported by the records?',
          'How were invoice revisions treated?',
          'What evidence is missing to assess labor hours?',
          'What do the documents say about per diem?',
        ].map(q => `<button type="button" class="ops-prompt" data-ops-prompt="${esc(q)}">${esc(q)}${icon('arrow')}</button>`).join('')}<div class="ops-guide-note">${icon('shield')}<p>Sources establish the answer's scope. Missing records remain an evidence gap; they do not establish a contractual breach or a saving.</p></div></aside>
      </div>`);
  }

  function renderTranscript() {
    const history = turns();
    return history.length ? history.map(renderChatTurn).join('') : `<div class="ops-chat-intro"><span class="ops-intro-icon">${icon('fileSearch')}</span><h2>Interrogate the evidence.</h2><p>Explore invoice terms, purchase orders, labor rates, and prior findings. Every answer identifies its evidence and limits.</p><div class="ops-intro-details"><span>${icon('document')}Source passages</span><span>${icon('layers')}Cross-document context</span><span>${icon('shield')}Explicit uncertainty</span></div></div>`;
  }

  function renderIngest() {
    const values = state.uploadValues;
    const field = (name, label, placeholder = '') => `<label class="ops-field"><span>${label}</span><input name="${name}" value="${esc(values[name] || '')}" placeholder="${esc(placeholder)}" maxlength="200"></label>`;
    return frame(header('Document intake', 'Add invoices and reusable references. Inspect extraction, validation, and generated exceptions.', `<a class="btn secondary" href="#library">${icon('book')}Open library</a>`, false) + `
      <div class="ops-intake-layout">
        <section class="ops-panel ops-intake-form-panel">
          <form data-ops-form="upload" id="ops-upload-form">
            <div class="ops-panel-heading"><div><h2>Upload documents</h2><p>Files remain in this local workspace.</p></div>${chip('Operational', 'green')}</div>
            <label for="ops-file-input" class="ops-drop-zone" id="ops-drop-zone" tabindex="0" role="button">${icon('upload')}<strong>Drop documents here or browse files</strong><span>PDF, XLSX, CSV, DOCX, TXT, Markdown or ZIP · up to 150 MB combined</span></label>
            <input id="ops-file-input" class="ops-file-input" type="file" multiple accept=".pdf,.xlsx,.csv,.docx,.txt,.md,.zip" aria-label="Choose documents">
            <div id="ops-selected-files">${renderSelectedFiles()}</div>
            <div class="ops-form-grid">
              <label class="ops-field"><span>Document classification</span><select name="role"><option value="invoice" ${values.role === 'invoice' ? 'selected' : ''}>Invoice</option><option value="reference" ${!values.role || values.role === 'reference' ? 'selected' : ''}>Reusable reference</option><option value="supporting" ${values.role === 'supporting' ? 'selected' : ''}>Supporting documentation</option></select></label>
              <label class="ops-field"><span>Project association</span><select name="project"><option value="portfolio">Cross-project / unassigned</option>${projects().map(p => `<option value="${esc(p.id)}" ${(values.project || project()) === p.id ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
              ${field('contractor', 'Contractor', 'Optional contractor name')}${field('contract', 'Contract reference', 'Optional contract ID')}${field('po', 'Purchase order', 'Optional PO reference')}${field('invoice', 'Invoice reference', 'Optional invoice number')}
              <label class="ops-field"><span>Source system</span><select name="source_system">${[['local_upload', 'Local document upload'], ['sap_export', 'SAP export file'], ['mytrack_export', 'MyTrack export file'], ['sharepoint_export', 'SharePoint export file']].map(([id, label]) => `<option value="${id}" ${(values.source_system || 'local_upload') === id ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
              ${field('version_label', 'Version label', 'Optional revision label')}
              ${field('supersedes', 'Prior source reference', 'Optional existing document ID')}
              <label class="ops-field"><span>Recorded by</span><input name="actor" value="${esc(values.actor || state.actor)}" required maxlength="120" placeholder="Your name for the local audit trail"></label>
            </div>
            <p class="ops-note">Associations are supplied context. They do not establish a contractual match or overwrite reviewed project attribution. A system export is a file upload, not a live connection.</p>
            <p class="ops-form-error" id="ops-upload-error" role="alert" ${state.uploadError ? '' : 'hidden'}>${esc(state.uploadError)}</p>
            <div class="ops-form-footer"><span class="ops-note" id="ops-upload-selection-count">${number(state.files.length)} selected</span><button type="submit" class="btn primary" id="ops-upload-submit" ${!state.files.length || state.uploadBusy ? 'disabled' : ''}>${icon('upload')}${state.uploadBusy ? 'Uploading…' : 'Upload & evaluate'}</button></div>
          </form>
        </section>
        <aside class="ops-intake-guide"><h2>From document to review</h2><ol class="ops-process-list"><li><strong>Retain the original</strong><p>Content identity and original files remain available for inspection.</p></li><li><strong>Extract the evidence</strong><p>Text, tables, and source locations are indexed. Extraction errors are visible.</p></li><li><strong>Run supported controls</strong><p>Deterministic checks use the fields available. Unavailable inputs are marked not evaluated.</p></li><li><strong>Review any exceptions</strong><p>Investigate, assign, and record a disposition with a timestamped history.</p></li></ol><div class="ops-guide-note">${icon('info')}<p>Uploads do not change the reviewed historical portfolio totals. New analysis remains separate until reviewed.</p></div></aside>
      </div>
      <section class="ops-panel ops-section-gap"><div class="ops-panel-heading"><div><h2>Processing history</h2><p>Saved extraction and validation results.</p></div><button type="button" class="btn text" data-ops-refresh-jobs>${icon('refresh')}Refresh</button></div><div id="ops-jobs">${loading('Loading processing history')}</div></section>
      <section class="ops-panel ops-section-gap"><div class="ops-panel-heading"><div><h2>Indexed documents</h2><p>Inspect fields, applicable controls, and generated exceptions.</p></div><a href="#library" class="ops-source">Full library ${icon('arrow')}</a></div><div id="ops-intake-documents">${loading('Loading indexed documents')}</div></section>`);
  }

  function renderSelectedFiles() {
    return state.files.length ? `<div class="ops-file-list">${state.files.map((file, index) => `<div class="ops-file-row">${icon('document')}<span>${esc(file.name)}<small>${number(file.size / 1024, 1)} KB</small></span><button type="button" class="icon-button" data-ops-remove-file="${index}" aria-label="Remove ${esc(file.name)}" ${state.uploadBusy ? 'disabled' : ''}>${icon('close')}</button></div>`).join('')}</div>` : '';
  }

  function renderConnections() {
    return frame(header('Data & model connections', 'A clear view of available capabilities, configuration, and integration boundaries.', `<button type="button" class="btn secondary" data-ops-reload>${icon('refresh')}Refresh status</button>`, false) + `
      <div class="ops-runtime-banner">${icon('lock')}<div><strong>Local workspace</strong><p>Operational records and document analysis run locally. External systems are connected only when an integration is explicitly configured.</p></div></div>
      <div id="ops-connections">${loading('Checking data sources and model configuration')}</div>`);
  }

  function renderActivity() {
    return frame(header('Actions & audit trail', 'Document investigations, proposed adjustments, contractor responses, and approval requests.', `<button type="button" class="btn primary" data-ops-propose>${icon('document')}Record an action</button>`) + `
      <div class="ops-runtime-banner">${icon('shield')}<div><strong>Recorded locally · external execution disabled</strong><p>Requests and proposals are retained for review. No email, SAP update, payment approval, or financial posting is sent from this workspace.</p></div></div>
      <section class="ops-panel"><div class="ops-panel-heading"><div><h2>Operational record</h2><p>Each entry retains its actor, rationale, relationships, and timestamp.</p></div><button type="button" class="btn text" data-ops-reload>${icon('refresh')}Refresh</button></div><div id="ops-actions-list">${loading('Loading recorded actions')}</div></section><section class="ops-panel ops-section-gap"><div class="ops-panel-heading"><div><h2>Review history</h2><p>Timestamped events across exceptions, actions, and document analysis.</p></div></div><div id="ops-audit-events">${loading('Loading review history')}</div></section>`);
  }

  const routes = {
    exceptions: {title: 'Exception workspace', render: renderExceptions},
    assistant: {title: 'Evidence assistant', render: renderAssistant},
    ingest: {title: 'Document intake', render: renderIngest},
    connections: {title: 'Data & model connections', render: renderConnections},
    activity: {title: 'Actions & audit trail', render: renderActivity},
  };

  async function loadExceptions(token = state.token) {
    const result = await api('/api/exceptions?' + new URLSearchParams({project: queryScope()}));
    if (!current('exceptions', token)) return;
    state.exceptions = result.exceptions || [];
    const counts = result.summary || {};
    const active = state.exceptions.filter(row => ACTIVE.has(row.status));
    const summary = state.container.querySelector('#ops-exception-summary');
    summary.innerHTML = `<div><strong>${number(active.length)}</strong><span>Active</span></div><div><strong>${number(counts.high_open ?? active.filter(row => row.severity === 'high').length)}</strong><span>High priority</span></div><div><strong>${number(counts.unassigned ?? active.filter(row => !row.owner).length)}</strong><span>Unassigned</span></div><div><strong>${number(state.exceptions.filter(row => row.status === 'resolved').length)}</strong><span>Resolved</span></div><p>Review status is a local disposition. It does not establish payment, recovery, or approval.</p>`;
    paintExceptionRows();
  }

  function paintExceptionRows() {
    if (state.route !== 'exceptions' || !state.container) return;
    const rows = filterExceptions(state.exceptions, state.exceptionFilters);
    state.container.querySelector('#ops-exception-rows').innerHTML = renderExceptionRows(rows, projectName);
    state.container.querySelector('#ops-exception-count').textContent = `${rows.length} of ${state.exceptions.length} exceptions in this project scope`;
  }

  function paintModelStatus() {
    const node = state.container?.querySelector('#ops-assistant-status');
    if (!node) return;
    const status = state.modelStatus;
    const stateLabel = {disabled: 'Evidence retrieval available · model disabled', not_configured: 'Evidence retrieval available · model not configured', configured_not_tested: 'Model configured · connection not yet tested', last_call_succeeded: 'Last model call succeeded', last_call_failed: 'Model unavailable · evidence fallback active'}[status?.connection_state] || 'Model status unavailable · evidence retrieval remains available';
    node.innerHTML = `${chip(stateLabel, status?.connection_state === 'last_call_failed' ? 'amber' : 'blue')}<span>${esc(status?.provider && status.provider !== 'disabled' ? status.provider + (status.model ? ' · ' + status.model : '') : 'Local source retrieval and reviewed findings')}</span><a href="#connections">Connection details ${icon('arrow')}</a>`;
  }

  async function loadAssistant(token = state.token) {
    try {
      const status = await api('/api/intelligence/status');
      if (!current('assistant', token)) return;
      state.modelStatus = status;
    } catch { if (!current('assistant', token)) return; state.modelStatus = null; }
    paintModelStatus();
  }

  async function ask(question, form = null) {
    const cleaned = String(question || '').trim();
    if (!cleaned || state.chatBusy) return;
    if (cleaned.length > 1000) { if (form) formError(form, 'Keep your question within 1,000 characters.'); return; }
    const history = turns();
    const turn = {question: cleaned, pending: true};
    const prior = history.filter(item => item.response).slice(-3).flatMap(item => [{role: 'user', content: item.question}, {role: 'assistant', content: String(item.response.answer || item.response.claims?.map(claim => claim.text).join('\n') || '').slice(0, 1500)}]);
    history.push(turn);
    if (history.length > 20) history.shift();
    state.chatBusy = true;
    repaintChat();
    try {
      const response = await api('/api/chat', jsonOptions({question: cleaned, project: queryScope(), history: prior}));
      turn.response = response;
    } catch (error) { turn.error = error.message || 'The evidence request could not be completed. Try again.'; }
    finally {
      turn.pending = false;
      state.chatBusy = false;
      if (state.route === 'assistant') { repaintChat(); loadAssistant().catch(() => {}); }
    }
  }

  function repaintChat() {
    if (state.route !== 'assistant' || !state.container?.isConnected) return;
    const transcript = state.container.querySelector('#ops-chat-transcript');
    transcript.innerHTML = renderTranscript();
    const form = state.container.querySelector('[data-ops-form="chat"]');
    if (form) {
      const input = form.querySelector('textarea');
      input.disabled = state.chatBusy;
      form.querySelector('button[type="submit"]').disabled = state.chatBusy;
      if (state.chatBusy) input.value = '';
    }
    transcript.lastElementChild?.scrollIntoView({behavior: 'smooth', block: 'nearest'});
  }

  function renderJobs() {
    const jobs = state.jobs;
    if (!jobs.length) return '<div class="ops-empty"><h3>No intake jobs yet</h3><p>Upload a document to create a processing record. Existing imported documents remain available in the library.</p></div>';
    return `<div class="ops-job-list">${jobs.map(job => {
      const pending = !terminalJob(job);
      const files = [...(job.documents || []), ...(job.duplicates || [])];
      const completed = Number(job.progress?.completed || 0), total = Number(job.progress?.total || 0);
      const analysis = job.analysis;
      return `<article class="ops-job"><div class="ops-job-heading"><div><strong>${files.length ? esc(files[0].filename) + (files.length > 1 ? ` + ${files.length - 1} more` : '') : 'Document intake'}</strong><small>${esc(formatTimestamp(job.created_at))} · ${esc(String(job.job_id || '').slice(0, 8))}</small></div>${chip(titleCase(job.status), /failed|interrupted/.test(job.status) ? 'coral' : /errors/.test(job.status) ? 'amber' : pending ? 'blue' : 'green')}</div><div class="ops-job-progress"><span>Extraction: ${total ? `${completed} of ${total} files` : pending ? 'Preparing files' : 'No extractable files'}</span><span>Analysis: ${esc(titleCase(analysis?.status || 'Not recorded'))}</span></div>${pending ? `<progress max="${Math.max(total, 1)}" ${total ? `value="${completed}"` : ''} aria-label="Document extraction progress"></progress>` : ''}${analysis ? `<p class="ops-note">${number(analysis.exceptions_created || 0)} exceptions created · reviewed portfolio totals unchanged</p>` : ''}${files.length ? `<details class="ops-job-files"><summary>Inspect ${files.length} indexed ${files.length === 1 ? 'document' : 'documents'}</summary>${files.map(file => `<div class="ops-indexed-file"><span>${esc(file.filename)}<small>${esc(titleCase(file.status))} · ${number(file.chunks)} sections</small></span><button class="btn text" type="button" data-ops-analysis="${esc(file.id || file.source_id)}">Inspect analysis ${icon('arrow')}</button></div>`).join('')}</details>` : ''}${(job.errors || []).length ? `<div class="ops-job-errors" role="status"><strong>Processing errors</strong><ul>${job.errors.map(error => `<li>${esc(error.filename || '')}${error.filename ? ': ' : ''}${esc(error.error || error.message)}</li>`).join('')}</ul></div>` : ''}${(analysis?.errors || []).length ? `<div class="ops-job-errors"><strong>Analysis errors</strong><ul>${analysis.errors.map(error => `<li>${esc(textValue(error.error || error.message || error))}</li>`).join('')}</ul></div>` : ''}${(job.warnings || []).length ? `<details class="ops-job-files"><summary>${job.warnings.length} processing ${job.warnings.length === 1 ? 'note' : 'notes'}</summary><ul class="ops-note-list">${job.warnings.map(warning => `<li>${esc(warning.filename || '')}${warning.filename ? ': ' : ''}${esc(warning.reason || warning.message || warning)}</li>`).join('')}</ul></details>` : ''}</article>`;
    }).join('')}</div>`;
  }

  async function loadJobs(token = state.token) {
    const hadPending = state.jobs.some(job => !terminalJob(job));
    const result = await api('/api/jobs?limit=20');
    if (!current('ingest', token)) return;
    state.jobs = Array.isArray(result) ? result : result.jobs || [];
    state.container.querySelector('#ops-jobs').innerHTML = renderJobs();
    clearTimeout(state.uploadPoll);
    if (state.jobs.some(job => !terminalJob(job))) state.uploadPoll = setTimeout(() => loadJobs(token).catch(error => showRouteError('#ops-jobs', 'Processing status unavailable', error)), 1200);
    else if (hadPending) { await loadIntakeDocuments(token); context.refreshLibrary?.(); }
  }

  async function loadIntakeDocuments(token = state.token) {
    const result = await api('/api/documents?limit=200');
    if (!current('ingest', token)) return;
    state.documents = result.documents || [];
    const rows = [...state.documents].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || ''))).slice(0, 12);
    state.container.querySelector('#ops-intake-documents').innerHTML = rows.length ? `<div class="ops-table-scroll"><table class="ops-table"><thead><tr><th>Document</th><th>Classification / source</th><th>Extraction</th><th></th></tr></thead><tbody>${rows.map(doc => `<tr><td>${sourceLink({source_id: doc.source_id || doc.id, filename: doc.filename})}</td><td>${esc(titleCase(doc.kind))}<small class="ops-cell-note">${esc(titleCase(doc.context?.source_system || doc.source_system || (doc.metadata?.classification_source === 'reviewed_snapshot' ? 'Reviewed import' : 'Local evidence')))}</small></td><td>${chip(doc.status === 'indexed' ? 'Searchable' : titleCase(doc.status), doc.status === 'indexed' ? 'blue' : 'amber')}<small class="ops-cell-note">${number(doc.chunks)} sections</small></td><td><button type="button" class="btn text" data-ops-analysis="${esc(doc.source_id || doc.id)}">Inspect analysis ${icon('arrow')}</button></td></tr>`).join('')}</tbody></table></div><div class="ops-table-footer">Showing ${rows.length} of ${number(result.total)} indexed documents · source order is independent of financial approval</div>` : '<div class="ops-empty"><h3>No indexed documents</h3><p>Upload a file to begin.</p></div>';
  }

  async function upload(form) {
    if (state.uploadBusy) return;
    if (!state.files.length) { formError(form, 'Choose at least one supported file.'); return; }
    if (state.files.length > 200 || state.files.reduce((sum, file) => sum + file.size, 0) > 150 * 1024 * 1024) { formError(form, 'Choose up to 200 files with a combined size below 150 MB.'); return; }
    const body = new FormData(form);
    state.uploadValues = Object.fromEntries([...body.entries()].filter(([, value]) => typeof value === 'string'));
    if (body.get('actor')) rememberActor(body.get('actor'));
    for (const file of state.files) body.append('files', file);
    state.uploadBusy = true;
    formError(form, '');
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true; submit.innerHTML = icon('upload') + 'Uploading…';
    try {
      const job = await api('/api/uploads', {method: 'POST', body});
      state.files = [];
      state.uploadError = '';
      report('Documents received. Extraction and supported controls are running.');
      if (state.route === 'ingest' && state.container?.isConnected) {
        state.container.querySelector('#ops-selected-files').innerHTML = '';
        state.container.querySelector('#ops-file-input').value = '';
        state.container.querySelector('#ops-upload-selection-count').textContent = '0 selected';
        await loadJobs();
        await pollJobUntilFinished(job.job_id);
      }
    } catch (error) { state.uploadError = error.message; if (form.isConnected) formError(form, error.message); }
    finally {
      state.uploadBusy = false;
      if (submit.isConnected) { submit.disabled = !state.files.length; submit.innerHTML = icon('upload') + 'Upload & evaluate'; }
    }
  }

  async function pollJobUntilFinished(id) {
    const token = state.token;
    const poll = async () => {
      if (!current('ingest', token)) return;
      const job = await api('/api/jobs/' + encodeURIComponent(id));
      if (!current('ingest', token)) return;
      const found = state.jobs.findIndex(item => item.job_id === id);
      if (found < 0) state.jobs.unshift(job); else state.jobs[found] = job;
      state.container.querySelector('#ops-jobs').innerHTML = renderJobs();
      if (terminalJob(job)) {
        await loadIntakeDocuments(token);
        context.refreshLibrary?.();
      } else {
        clearTimeout(state.uploadPoll);
        state.uploadPoll = setTimeout(() => poll().catch(error => showRouteError('#ops-jobs', 'Processing status unavailable', error)), 1200);
      }
    };
    await poll();
  }

  function chooseFiles(files) {
    if (state.uploadBusy) return;
    const rejected = files.filter(file => !FILE_TYPES.test(file.name));
    const keys = new Set(state.files.map(file => `${file.name}:${file.size}:${file.lastModified}`));
    for (const file of files.filter(file => FILE_TYPES.test(file.name))) {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (!keys.has(key)) { state.files.push(file); keys.add(key); }
    }
    state.uploadError = rejected.length ? `Unsupported files were omitted: ${rejected.map(file => file.name).join(', ')}.` : '';
    if (state.files.length > 200 || state.files.reduce((sum, file) => sum + file.size, 0) > 150 * 1024 * 1024) state.uploadError = 'This selection exceeds the 200-file or 150 MB limit. Remove files before uploading.';
    paintFileSelection();
  }

  function paintFileSelection() {
    if (state.route !== 'ingest' || !state.container) return;
    state.container.querySelector('#ops-selected-files').innerHTML = renderSelectedFiles();
    state.container.querySelector('#ops-upload-selection-count').textContent = `${state.files.length} selected`;
    state.container.querySelector('#ops-upload-submit').disabled = !state.files.length || state.uploadBusy;
    formError(state.container.querySelector('#ops-upload-form'), state.uploadError);
  }

  async function loadConnections(token = state.token) {
    const result = await api('/api/connections');
    if (!current('connections', token)) return;
    state.connections = result;
    const model = result.llm || {};
    const connectionState = {disabled: 'Disabled', not_configured: 'Not configured', configured_not_tested: 'Configured · untested', last_call_succeeded: 'Last call succeeded', last_call_failed: 'Last call failed'}[model.connection_state] || 'Not configured';
    state.container.querySelector('#ops-connections').innerHTML = `
      <section class="ops-panel"><div class="ops-panel-heading"><div><h2>Enterprise data sources</h2><p>Connection state reflects the running application.</p></div></div><div class="ops-table-scroll"><table class="ops-table ops-connections-table"><thead><tr><th>Source</th><th>Connection</th><th>Available capability</th><th>Writeback</th></tr></thead><tbody>${(result.connections || []).map(connection => `<tr><td><strong>${esc(connection.name)}</strong><p class="ops-note">${esc(connection.description || '')}</p><details class="ops-connection-requirements"><summary>Integration requirements</summary><ul>${(connection.requirements || ['No additional requirements supplied.']).map(item => `<li>${esc(item)}</li>`).join('')}</ul></details></td><td>${chip(titleCase(connection.status), /operational|connected|available|local/.test(connection.status) && !/disconnected|not_|planned/.test(connection.status) ? 'green' : 'gray')}</td><td>${(connection.capabilities || []).map(item => `<p class="ops-note">${esc(item)}</p>`).join('') || '<span class="ops-note">No connected capability</span>'}</td><td>${chip(connection.write_supported ? 'Configured integration' : 'Unavailable', connection.write_supported ? 'blue' : 'gray')}</td></tr>`).join('')}</tbody></table></div></section>
      <section class="ops-panel ops-section-gap"><div class="ops-panel-heading"><div><h2>Document intelligence model</h2><p>The financial controls and evidence library operate independently of the model.</p></div>${chip(connectionState, model.connection_state === 'last_call_failed' ? 'amber' : 'blue')}</div><dl class="ops-definition-grid"><div><dt>Provider</dt><dd>${esc(model.provider || 'Disabled')}</dd></div><div><dt>Model</dt><dd>${esc(model.model || 'Not configured')}</dd></div><div><dt>Last provider request</dt><dd>${esc(model.last_call_at ? formatTimestamp(model.last_call_at) : 'No request recorded')}</dd></div><div><dt>Fallback</dt><dd>Local evidence retrieval</dd></div></dl><p class="ops-note">${esc(model.notice || 'An approved model connection can add grounded synthesis. Provider configuration is managed on the server; no credentials are exposed here.')}</p>${(model.configuration_issues || []).length ? `<ul class="ops-note-list">${model.configuration_issues.map(item => `<li>${esc(item)}</li>`).join('')}</ul>` : ''}${model.last_error ? `<div class="ops-inline-error"><strong>Last provider error</strong><p>${esc(model.last_error.message || model.last_error.code)}</p></div>` : ''}<div class="ops-panel-links"><a class="btn secondary" href="#assistant">${icon('fileSearch')}Open evidence assistant</a></div></section>
      <section class="ops-boundary-note"><h2>Production boundary</h2><p>${result.runtime?.authenticated ? 'Authentication is configured for this runtime.' : 'This local pilot does not authenticate users. Recorded actor names are descriptive audit entries, not verified identities.'} ${result.runtime?.external_writebacks ? 'External writeback capability must be checked per action and connection.' : 'External writebacks, payment approval, and financial posting are disabled.'}</p></section>`;
  }

  async function loadActions(token = state.token) {
    const [actionsResult, eventsResult] = await Promise.allSettled([
      api('/api/actions?' + new URLSearchParams({project: queryScope()})),
      api('/api/activity?' + new URLSearchParams({project: queryScope(), limit: '200'})),
    ]);
    if (!current('activity', token)) return;
    if (actionsResult.status === 'fulfilled') {
      state.actions = actionsResult.value.actions || [];
      state.actionTypes = actionsResult.value.types || [];
      state.container.querySelector('#ops-actions-list').innerHTML = renderActions();
    } else showRouteError('#ops-actions-list', 'Actions could not be loaded', actionsResult.reason);
    if (eventsResult.status === 'fulfilled') {
      state.auditEvents = eventsResult.value.events || [];
      state.container.querySelector('#ops-audit-events').innerHTML = renderActivityEvents(eventsResult.value.identity_basis);
    } else showRouteError('#ops-audit-events', 'Review history could not be loaded', eventsResult.reason);
  }

  function renderActivityEvents(identityBasis) {
    if (!state.auditEvents.length) return '<div class="ops-empty"><h3>No review history in this scope</h3><p>Recorded decisions and processing activity appear here with their timestamps.</p></div>';
    const link = event => {
      const attr = event.entity_type === 'exception' ? 'data-ops-exception' : event.entity_type === 'action' ? 'data-ops-action' : /analysis|document/.test(event.entity_type) ? 'data-ops-analysis' : null;
      return attr ? `<button type="button" class="ops-record-title" ${attr}="${esc(event.entity_id)}">${esc(event.entity_id)}</button>` : esc(event.entity_id || 'System');
    };
    return `<div class="ops-table-scroll"><table class="ops-table ops-history-table"><thead><tr><th>Time / actor</th><th>Event</th><th>Record</th><th>Review rationale</th></tr></thead><tbody>${state.auditEvents.map(event => `<tr><td>${esc(formatTimestamp(event.created_at))}<small class="ops-cell-note">${esc(event.actor || 'System')}</small></td><td><strong>${esc(titleCase(event.action))}</strong>${event.to_status ? `<small class="ops-cell-note">${esc(STATUS[event.to_status] || titleCase(event.to_status))}</small>` : ''}</td><td>${link(event)}</td><td><p class="ops-note">${esc(event.reason || 'No additional rationale recorded.')}</p>${event.owner ? `<small class="ops-cell-note">Owner: ${esc(event.owner)}</small>` : ''}</td></tr>`).join('')}</tbody></table></div><div class="ops-table-footer">Latest ${number(state.auditEvents.length)} recorded events in this scope. ${esc(identityBasis || 'Actor names are locally supplied; enterprise identity is not connected.')}</div>`;
  }

  function renderActions() {
    if (!state.actions.length) return '<div class="ops-empty"><h3>No operational actions recorded</h3><p>Record a review flag, proposed adjustment, contractor response, or approval request. The resulting entry will have a timestamped audit history.</p><button type="button" class="btn secondary" data-ops-propose>Record an action</button></div>';
    return `<div class="ops-table-scroll"><table class="ops-table"><thead><tr><th>Action</th><th>Related record</th><th>Recorded by</th><th>Local status</th><th>Recorded</th></tr></thead><tbody>${state.actions.map(action => `<tr><td><button type="button" class="ops-record-title" data-ops-action="${esc(action.id)}">${esc(action.label || ACTION_LABELS[action.type] || titleCase(action.type))}</button><p class="ops-note">${esc(bounded(action.reason, 130))}</p>${Number.isSafeInteger(action.amount_cents) ? `<strong class="ops-action-amount">${money(action.amount_cents / 100)} proposed</strong>` : ''}</td><td>${esc(action.invoice_id || action.exception_id || action.document_id || 'General record')}<small class="ops-cell-note">${esc(action.owner ? 'Owner: ' + action.owner : 'Owner not assigned')}</small></td><td>${esc(action.actor)}</td><td>${chip(titleCase(action.status), action.status === 'pending_authorization' ? 'amber' : 'blue')}<small class="ops-cell-note">${esc(action.external_status === 'not_sent' ? 'Not sent externally' : titleCase(action.external_status || 'not_sent'))}</small></td><td>${esc(formatTimestamp(action.created_at))}</td></tr>`).join('')}</tbody></table></div><div class="ops-table-footer">${number(state.actions.length)} local action records · no posted adjustments or verified savings are implied</div>`;
  }

  function drawer(html, returnTo) {
    context.beforeOpenDetail?.();
    state.drawerController?.abort();
    showDrawer(`<div id="ops-detail" class="ops-detail">${html}</div>`);
    const root = document.querySelector('#ops-detail');
    if (returnTo) detailReturns.set(root, returnTo);
    state.drawerController = bindEvents(root);
    return root;
  }
  const drawerHeader = (label, id = '') => `<header class="drawer-header"><span class="eyebrow">${esc(label)}${id ? ' / ' + esc(id) : ''}</span><button type="button" class="icon-button" data-close-drawer aria-label="Close detail">${icon('close')}</button></header>`;
  const section = (title, body) => `<section class="ops-detail-section"><h3>${esc(title)}</h3>${body}</section>`;

  async function openException(id) {
    const root = drawer(drawerHeader('EXCEPTION') + `<div class="drawer-body">${loading('Opening investigation')}</div>`, {label: 'Back to exception', restore: () => openException(id)});
    try {
      const item = await api('/api/exceptions/' + encodeURIComponent(id));
      if (!root.isConnected) return;
      state.selectedException = item;
      const transitions = exceptionTransitions(item.status).filter(transition => !Array.isArray(item.allowed_actions) || item.allowed_actions.includes(transition.id));
      root.innerHTML = drawerHeader('EXCEPTION', item.id) + `<div class="drawer-body ops-detail-body"><div class="ops-detail-badges">${chip(STATUS[item.status] || titleCase(item.status), statusTone(item.status))}${chip(titleCase(item.severity) + ' priority', item.severity === 'high' ? 'coral' : 'amber')}${chip(item.determination === 'explained' ? 'Explained / consistent' : item.determination === 'observation' ? 'Observation' : 'Suspected discrepancy', item.determination === 'explained' ? 'green' : 'gray')}</div><h2 class="drawer-title" id="drawer-title">${esc(item.title)}</h2><p class="ops-detail-description">${esc(item.description)}</p><div class="ops-impact-panel"><span>REFERENCED AMOUNT</span><strong>${Number.isSafeInteger(item.amount_cents) ? esc(money(item.amount_cents / 100)) : 'Not quantified'}</strong><p>${esc(item.amount_label || 'No financial impact has been established.')}</p></div><dl class="ops-definition-grid"><div><dt>Owner</dt><dd>${esc(item.owner || 'Unassigned')}</dd></div><div><dt>Project</dt><dd>${esc(projectName(item.project))}</dd></div><div><dt>Detection</dt><dd>${esc(METHOD[item.method] || titleCase(item.method))}</dd></div><div><dt>Last updated</dt><dd>${esc(formatTimestamp(item.updated_at))}</dd></div></dl>${item.expected != null || item.observed != null ? section('Expected and observed', `<div class="ops-comparison"><div><span>Expected</span><p>${esc(textValue(item.expected))}</p></div><div><span>Observed</span><p>${esc(textValue(item.observed))}</p></div></div>`) : ''}${section('Detection methodology', `<p>${esc(item.methodology || 'Methodology not supplied.')}</p>`)}${section('Supporting evidence', evidenceCards(item.evidence))}${(item.next_steps || []).length ? section('Recommended next steps', `<ul>${item.next_steps.map(step => `<li>${esc(step)}</li>`).join('')}</ul>`) : ''}${(item.limits || item.limitations || []).length ? section('Evidence limits', `<ul>${(item.limits || item.limitations).map(limit => `<li>${esc(limit)}</li>`).join('')}</ul>`) : ''}<div class="ops-detail-actions"><button type="button" class="btn secondary" data-ops-propose-exception="${esc(item.id)}">${icon('document')}Record related action</button><button type="button" class="btn secondary" data-ops-export-exception="${esc(item.id)}">${icon('download')}Export finding</button></div>${transitions.length ? section('Record a review decision', `<form data-ops-form="exception-event" data-ops-exception-id="${esc(item.id)}" data-ops-version="${Number(item.version)}"><div class="ops-form-grid"><label class="ops-field"><span>Action</span><select name="action" id="ops-review-action">${transitions.map((transition, i) => `<option value="${transition.id}" ${i === 0 ? 'selected' : ''}>${transition.label}</option>`).join('')}</select></label><label class="ops-field"><span>Recorded by</span><input name="actor" value="${esc(state.actor)}" required maxlength="120" autocomplete="name" placeholder="Your name"></label><label class="ops-field ops-form-full" id="ops-owner-field"><span>Investigation owner</span><input name="owner" value="${esc(item.owner || '')}" maxlength="120" placeholder="Person or team" ${transitions[0]?.id === 'assign' ? 'required' : ''}></label><label class="ops-field ops-form-full"><span>Reason / review note</span><textarea name="reason" required minlength="3" maxlength="4000" rows="3" placeholder="Explain the evidence reviewed and the reason for this decision."></textarea></label></div><p class="ops-note">This records a local review disposition. It does not approve an invoice, send a request, or establish a financial recovery.</p><p class="ops-form-error" role="alert" hidden></p><button type="submit" class="btn primary">Save review decision</button></form>`) : ''}${section('Audit trail', renderHistory(item.events || []))}</div>`;
      root.querySelector('#ops-owner-field')?.classList.toggle('ops-hidden', transitions[0]?.id !== 'assign');
    } catch (error) { if (root.isConnected) root.innerHTML = drawerHeader('EXCEPTION') + `<div class="drawer-body">${failure('Could not open the investigation', error)}</div>`; }
  }

  function renderHistory(events) {
    if (!events.length) return '<p class="ops-note">No review events have been recorded.</p>';
    return `<ol class="ops-audit-history">${[...events].reverse().map(event => `<li><div><strong>${esc(titleCase(event.action || event.event || 'Created'))}</strong><span>${esc(formatTimestamp(event.created_at || event.timestamp))}</span></div><p>${esc(event.reason || event.description || 'Record created.')}</p><small>${esc(event.actor || 'System')}${event.owner ? ' · Owner: ' + esc(event.owner) : ''}${event.to_status ? ' · ' + esc(STATUS[event.to_status] || titleCase(event.to_status)) : ''}</small></li>`).join('')}</ol>`;
  }

  async function saveReview(form) {
    const data = Object.fromEntries(new FormData(form));
    data.expected_version = Number(form.dataset.opsVersion);
    if (data.action !== 'assign') delete data.owner;
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true; formError(form, '');
    try {
      const result = await api('/api/exceptions/' + encodeURIComponent(form.dataset.opsExceptionId) + '/events', jsonOptions(data));
      rememberActor(data.actor);
      report('Review decision recorded.');
      if (state.route === 'exceptions') await loadExceptions();
      if (form.isConnected) await openException(result.id || form.dataset.opsExceptionId);
    } catch (error) {
      if (form.isConnected) {
        formError(form, error.message);
        if (/changed|version|stale/i.test(error.message)) {
          const note = document.createElement('button');
          note.type = 'button'; note.className = 'btn secondary'; note.dataset.opsException = form.dataset.opsExceptionId; note.textContent = 'Reload latest record';
          form.querySelector('.ops-form-error').append(' ', note);
        }
      }
    } finally { if (submit.isConnected) submit.disabled = false; }
  }

  async function openAnalysis(identifier) {
    const root = drawer(drawerHeader('DOCUMENT ANALYSIS') + `<div class="drawer-body">${loading('Loading extraction and controls')}</div>`, {label: 'Back to document analysis', restore: () => openAnalysis(identifier)});
    try {
      const [analysis, source, modelStatus] = await Promise.all([api('/api/documents/' + encodeURIComponent(identifier) + '/analysis'), api('/api/documents/' + encodeURIComponent(identifier) + '?limit=1'), api('/api/intelligence/status').catch(() => null)]);
      state.modelStatus = modelStatus;
      if (!root.isConnected) return;
      renderAnalysisDetail(root, analysis, source.document || {}, identifier);
    } catch (error) { if (root.isConnected) root.innerHTML = drawerHeader('DOCUMENT ANALYSIS') + `<div class="drawer-body">${failure('Analysis could not be loaded', error)}</div>`; }
  }

  function renderAnalysisDetail(root, analysis, doc, identifier) {
    const controls = analysis.controls || [];
    root.innerHTML = drawerHeader('DOCUMENT ANALYSIS', doc.source_id || identifier) + `<div class="drawer-body ops-detail-body">${chip(titleCase(analysis.status), analysis.status === 'complete' ? 'blue' : analysis.status === 'failed' ? 'coral' : 'amber')}<h2 class="drawer-title" id="drawer-title">${esc(doc.filename || 'Document analysis')}</h2><p class="ops-detail-description">${esc(analysis.methodology || 'Extracted document fields and supported deterministic controls. This analysis is separate from the reviewed financial snapshot.')}</p><div class="ops-detail-actions">${sourceLink({source_id: identifier}, 'Open original evidence')}<button type="button" class="btn secondary" data-ops-analyze="${esc(identifier)}">${icon('refresh')}${analysis.status === 'not_analyzed' ? 'Evaluate document' : 'Run controls again'}</button><button type="button" class="btn secondary" data-ops-analyze-model="${esc(identifier)}" ${state.modelStatus?.enabled && state.modelStatus?.configured ? '' : 'disabled title="Configure an approved model provider to enable assisted review"'}>${icon('fileSearch')}Review with model</button><button type="button" class="btn secondary" data-ops-propose-document="${esc(identifier)}">${icon('document')}Record action</button></div><p class="ops-note">Model-assisted review requires a configured provider. It adds suspected findings with citations and cannot establish a financial adjustment.</p><div class="ops-analysis-feedback" id="ops-analysis-feedback" role="status"></div>${section('Extracted fields', analysis.fields?.length ? `<dl class="ops-extracted-fields">${analysis.fields.map(field => `<div><dt>${esc(field.label || titleCase(field.name))}</dt><dd>${esc(textValue(field.value))}${evidenceList(field.evidence).map(e => sourceLink(e, `${e.source_id || 'Source'} · ${e.locator || 'Evidence'}`)).join('')}</dd></div>`).join('')}</dl>` : '<p class="ops-note">No structured invoice fields have been extracted. Original text remains available in the library.</p>')}${section('Control coverage', controls.length ? `<div class="ops-controls">${controls.map(control => `<article><div><strong>${esc(control.title || control.id)}</strong>${chip(titleCase(control.status), controlTone(control.status))}</div><p>${esc(control.detail || '')}</p>${control.evaluated != null || control.not_evaluated != null ? `<p class="ops-control-coverage">${number(control.evaluated || 0)} evaluated · ${number(control.flagged || 0)} flagged · ${number(control.not_evaluated || 0)} not evaluated</p>` : ''}${evidenceList(control.evidence).map(e => sourceLink(e, `${e.source_id || 'Source'} · ${e.locator || 'Evidence'}`)).join('')}</article>`).join('')}</div>` : '<p class="ops-note">No controls have run for this document.</p>')}${analysis.exceptions?.length ? section('Related exceptions', `<div class="ops-related-list">${analysis.exceptions.map(item => `<button type="button" data-ops-exception="${esc(typeof item === 'string' ? item : item.id)}">${icon('radar')}<span>${esc(typeof item === 'string' ? item : item.title || item.id)}</span>${icon('arrow')}</button>`).join('')}</div>`) : ''}${(analysis.limitations || []).length ? section('Analysis limits', `<ul>${analysis.limitations.map(limit => `<li>${esc(limit)}</li>`).join('')}</ul>`) : ''}<p class="ops-note">${analysis.analyzed_at ? 'Evaluated ' + esc(formatTimestamp(analysis.analyzed_at)) : 'Not yet evaluated'} · financial snapshot unchanged</p></div>`;
  }

  async function analyze(identifier, useModel, button) {
    const root = button.closest('#ops-detail');
    const feedback = root?.querySelector('#ops-analysis-feedback');
    button.disabled = true;
    if (feedback) feedback.innerHTML = `<div class="ops-working"><span class="loader"></span><span>${useModel ? 'Reviewing available evidence…' : 'Running supported controls…'}</span></div>`;
    try {
      await api('/api/documents/' + encodeURIComponent(identifier) + '/analyze', jsonOptions({run_llm: !!useModel, actor: state.actor || 'Local reviewer'}));
      if (root?.isConnected) await openAnalysis(identifier);
      if (state.route === 'exceptions') await loadExceptions();
      report('Document analysis updated. Review its control coverage and evidence limits.');
    } catch (error) { if (feedback?.isConnected) feedback.innerHTML = `<p class="ops-inline-error">${esc(error.message)}</p>`; }
    finally { if (button.isConnected) button.disabled = false; }
  }

  async function proposeAction(input = {}) {
    const linked = {...input, document_id: input.document_id || input.source_id || ''};
    state.modalController?.abort();
    const available = state.actionTypes.length ? state.actionTypes : Object.entries(ACTION_LABELS).map(([id, label]) => ({id, label}));
    const defaultType = ACTION_LABELS[input.type] ? input.type : 'flag_invoice';
    const defaultTarget = linked.exception_id ? 'exception' : linked.invoice_id ? 'invoice' : linked.document_id ? 'document' : 'invoice';
    const invoices = snapshot().invoices || [];
    const selectedInvoice = invoices.find(invoice => invoice.id === linked.invoice_id);
    showModal(`<div id="ops-action-composer" class="ops-workspace"><header class="modal-header"><h2 id="modal-title">Record an operational action</h2><button type="button" class="icon-button" data-close-modal aria-label="Close action composer">${icon('close')}</button></header><form data-ops-form="action"><div class="modal-body ops-action-body"><div class="ops-local-notice">${icon('shield')}<span>Saved locally. No external request or financial approval will be sent.</span></div><div class="ops-form-grid"><label class="ops-field ops-form-full"><span>Action</span><select name="type" id="ops-action-type">${available.map(type => `<option value="${esc(type.id)}" ${type.id === defaultType ? 'selected' : ''}>${esc(type.label)}</option>`).join('')}</select></label><label class="ops-field ops-form-full"><span>Primary record</span><select name="target_kind" id="ops-action-target">${[['invoice','Reviewed invoice'],['exception','Exception / investigation'],['document','Source document']].map(([id,label]) => `<option value="${id}" ${defaultTarget === id ? 'selected' : ''}>${label}</option>`).join('')}</select><small>Choose one primary record. Its source relationships are retained with the action.</small></label><label class="ops-field"><span>Recorded by</span><input name="actor" required value="${esc(state.actor)}" maxlength="120" placeholder="Your name"></label><label class="ops-field"><span>Owner / recipient context</span><input name="owner" value="${esc(input.owner || '')}" maxlength="120" placeholder="Person or team"></label><label class="ops-field ops-form-full ${defaultTarget === 'invoice' ? '' : 'ops-hidden'}" id="ops-target-invoice"><span>Related invoice</span><select name="invoice_id" ${defaultTarget === 'invoice' ? 'required' : ''}><option value="">No invoice selected</option>${invoices.map(invoice => `<option value="${esc(invoice.id || invoice.source_id)}" ${(invoice.id || invoice.source_id) === linked.invoice_id ? 'selected' : ''}>${esc(invoice.invoice_number)} · ${esc(invoice.project_name || projectName(invoice.project))} · ${esc(money(invoice.amount))} · ${invoice.selected === false ? 'Earlier copy' : invoice.revision ? 'Revised' : invoice.credit ? 'Credit' : 'Selected candidate'}</option>`).join('')}${linked.invoice_id && !selectedInvoice ? `<option value="${esc(linked.invoice_id)}" selected>${esc(linked.invoice_id)}</option>` : ''}</select></label><label class="ops-field ops-form-full ${defaultTarget === 'exception' ? '' : 'ops-hidden'}" id="ops-target-exception"><span>Exception reference</span><input name="exception_id" value="${esc(linked.exception_id || '')}" maxlength="100" placeholder="Exception ID" ${defaultTarget === 'exception' ? 'required' : ''}></label><label class="ops-field ops-form-full ${defaultTarget === 'document' ? '' : 'ops-hidden'}" id="ops-target-document"><span>Document reference</span><input name="document_id" value="${esc(linked.document_id || '')}" maxlength="200" placeholder="Existing source document ID" ${defaultTarget === 'document' ? 'required' : ''}></label><label class="ops-field ops-form-full ${defaultType === 'propose_adjustment' ? '' : 'ops-hidden'}" id="ops-action-amount-field"><span>Proposed signed adjustment (USD)</span><input name="amount" inputmode="decimal" maxlength="18" placeholder="For example, -120.00" ${defaultType === 'propose_adjustment' ? 'required' : ''}><small>A proposal only. A negative value proposes reducing the charge.</small></label><label class="ops-field ops-form-full"><span>Reason / evidence</span><textarea name="reason" rows="3" required minlength="3" maxlength="4000" placeholder="Describe what should be reviewed and the evidence supporting this action."></textarea></label><label class="ops-field ops-form-full"><span>Additional detail / contractor response</span><textarea name="details" rows="3" maxlength="6000" placeholder="Optional line reference, requested documentation, or response text."></textarea></label></div><p class="ops-note" id="ops-action-help">${actionHelp(defaultType)}</p><p class="ops-form-error" role="alert" hidden></p></div><footer class="modal-footer"><button type="button" class="btn secondary" data-close-modal>Cancel</button><button type="submit" class="btn primary">Save local record</button></footer></form></div>`);
    state.modalController = bindEvents(document.querySelector('#ops-action-composer'));
  }

  function actionHelp(type) {
    if (type === 'request_approval') return 'This creates a pending authorization request. It does not approve the invoice or release it to SAP.';
    if (type === 'request_documents') return 'This saves a documentation request draft. It is not emailed or sent to the contractor.';
    if (type === 'dispute_line') return 'This records a proposed line-item dispute. No dispute is submitted externally.';
    if (type === 'propose_adjustment') return 'The signed amount remains a proposed adjustment. It is not posted and does not count as realized savings.';
    if (type === 'contractor_response') return 'Record the response already received and its provenance. This does not contact the contractor.';
    if (type === 'escalate') return 'This records an escalation and intended owner locally. It does not notify another person.';
    return 'This creates a local review record with your rationale and linked evidence.';
  }

  async function saveAction(form) {
    const values = Object.fromEntries(new FormData(form));
    const button = form.querySelector('button[type="submit"]');
    formError(form, '');
    try {
      const data = buildActionPayload(values);
      button.disabled = true;
      const record = await api('/api/actions', jsonOptions(data));
      rememberActor(data.actor);
      closeModal();
      if (state.route === 'activity') await loadActions();
      await openAction(record.id);
      report('Action recorded locally. No external writeback was performed.');
    } catch (error) { if (form.isConnected) formError(form, error.message); }
    finally { if (button.isConnected) button.disabled = false; }
  }

  async function openAction(id) {
    const root = drawer(drawerHeader('OPERATIONAL RECORD') + `<div class="drawer-body">${loading('Loading audit record')}</div>`, {label: 'Back to action record', restore: () => openAction(id)});
    try {
      const action = await api('/api/actions/' + encodeURIComponent(id));
      if (!root.isConnected) return;
      root.innerHTML = drawerHeader('OPERATIONAL RECORD', action.id) + `<div class="drawer-body ops-detail-body">${chip(titleCase(action.status), action.status === 'pending_authorization' ? 'amber' : 'blue')}<h2 class="drawer-title" id="drawer-title">${esc(action.label || ACTION_LABELS[action.type] || titleCase(action.type))}</h2><div class="ops-local-notice">${icon('lock')}<span>${esc(action.external_status === 'not_sent' ? 'Not sent externally. No financial posting or approval has occurred.' : 'Inspect external status before drawing a conclusion.')}</span></div><dl class="ops-definition-grid"><div><dt>Recorded by</dt><dd>${esc(action.actor)}</dd></div><div><dt>Owner / intended recipient</dt><dd>${esc(action.owner || 'Not specified')}</dd></div><div><dt>Created</dt><dd>${esc(formatTimestamp(action.created_at))}</dd></div><div><dt>External status</dt><dd>${esc(titleCase(action.external_status || 'not_sent'))}</dd></div></dl>${Number.isSafeInteger(action.amount_cents) ? `<div class="ops-impact-panel"><span>PROPOSED SIGNED ADJUSTMENT</span><strong>${money(action.amount_cents / 100)}</strong><p>Proposal only · not posted · not verified savings</p></div>` : ''}${section('Reason and evidence', `<p>${esc(action.reason)}</p>`)}${action.details ? section('Additional detail', `<p>${esc(action.details)}</p>`) : ''}${section('Related records', `<div class="ops-related-list">${action.exception_id ? `<button type="button" data-ops-exception="${esc(action.exception_id)}">${icon('radar')}Exception ${esc(action.exception_id)}${icon('arrow')}</button>` : ''}${action.invoice_id ? `<button type="button" data-ops-invoice="${esc(action.invoice_id)}">${icon('document')}Invoice ${esc(action.invoice_id)}${icon('arrow')}</button>` : ''}${action.document_id ? sourceLink({source_id: action.document_id}, 'Source document ' + action.document_id) : ''}${!action.exception_id && !action.invoice_id && !action.document_id ? '<p class="ops-note">No source relationship was supplied.</p>' : ''}</div>`)}${section('Audit trail', renderHistory(action.events || []))}<button type="button" class="btn secondary" data-ops-export-action="${esc(action.id)}">${icon('download')}Export documented action</button></div>`;
    } catch (error) { if (root.isConnected) root.innerHTML = drawerHeader('OPERATIONAL RECORD') + `<div class="drawer-body">${failure('Could not open the action', error)}</div>`; }
  }

  function rememberActor(actor) { if (String(actor || '').trim()) { state.actor = String(actor).trim(); writeSession('mp-local-reviewer', state.actor); } }

  function showRouteError(selector, label, error) {
    const node = state.container?.querySelector(selector);
    if (node) node.innerHTML = failure(label, error);
  }

  async function exportException(id) {
    try { const result = await api('/api/exceptions/' + encodeURIComponent(id) + '/export'); downloadJSON(`finding-${String(id).replace(/[^a-zA-Z0-9_-]/g, '_')}.json`, result); }
    catch (error) { report(error.message, 'error'); }
  }

  function bindEvents(root) {
    const controller = new AbortController();
    const options = {signal: controller.signal};
    if (!root) return controller;
    root.addEventListener('click', async event => {
      const button = event.target.closest('button, a');
      if (!button || !root.contains(button)) return;
      try {
        if (button.hasAttribute('data-ops-exception')) await openException(button.dataset.opsException);
        else if (button.hasAttribute('data-ops-action')) await openAction(button.dataset.opsAction);
        else if (button.hasAttribute('data-ops-source')) {
          const returnTo = detailReturns.get(button.closest('#ops-detail')) || null;
          if (context.openSourceWithReturn) context.openSourceWithReturn(button.dataset.opsSource, button.dataset.opsLocator || '', returnTo);
          else context.openSource?.(button.dataset.opsSource, button.dataset.opsLocator || '');
        }
        else if (button.hasAttribute('data-ops-invoice')) context.openInvoice?.(button.dataset.opsInvoice);
        else if (button.hasAttribute('data-ops-analysis')) await openAnalysis(button.dataset.opsAnalysis);
        else if (button.hasAttribute('data-ops-analyze')) await analyze(button.dataset.opsAnalyze, false, button);
        else if (button.hasAttribute('data-ops-analyze-model')) await analyze(button.dataset.opsAnalyzeModel, true, button);
        else if (button.hasAttribute('data-ops-propose')) await proposeAction();
        else if (button.hasAttribute('data-ops-propose-exception')) await proposeAction({exception_id: button.dataset.opsProposeException});
        else if (button.hasAttribute('data-ops-propose-document')) await proposeAction({document_id: button.dataset.opsProposeDocument});
        else if (button.hasAttribute('data-ops-export-exception')) await exportException(button.dataset.opsExportException);
        else if (button.hasAttribute('data-ops-export-action')) { const action = await api('/api/actions/' + encodeURIComponent(button.dataset.opsExportAction)); downloadJSON(`action-${String(action.id).replace(/[^a-zA-Z0-9_-]/g, '_')}.json`, action); }
        else if (button.hasAttribute('data-ops-reload')) await mount(state.route);
        else if (button.hasAttribute('data-ops-refresh-jobs')) { await loadJobs(); await loadIntakeDocuments(); }
        else if (button.hasAttribute('data-ops-remove-file')) { state.files.splice(Number(button.dataset.opsRemoveFile), 1); state.uploadError = ''; paintFileSelection(); }
        else if (button.hasAttribute('data-ops-prompt')) await ask(button.dataset.opsPrompt);
        else if (button.hasAttribute('data-ops-clear-chat') && !state.chatBusy) { state.conversations.set(conversationKey(), []); repaintChat(); }
        else if (button.hasAttribute('data-ops-citation')) { const target = document.getElementById(button.dataset.opsCitation); target?.scrollIntoView({behavior: 'smooth', block: 'nearest'}); target?.focus({preventScroll: true}); }
      } catch (error) { report(error.message || 'The operation could not be completed.', 'error'); }
    }, options);
    root.addEventListener('submit', event => {
      const form = event.target.closest('[data-ops-form]');
      if (!form || !root.contains(form)) return;
      event.preventDefault();
      if (!form.reportValidity()) return;
      const kind = form.dataset.opsForm;
      if (kind === 'chat') ask(new FormData(form).get('question'), form);
      if (kind === 'upload') upload(form);
      if (kind === 'exception-event') saveReview(form);
      if (kind === 'action') saveAction(form);
    }, options);
    root.addEventListener('change', event => {
      const target = event.target;
      if (target.dataset.opsFilter) { state.exceptionFilters[target.dataset.opsFilter] = target.value; paintExceptionRows(); }
      if (target.id === 'ops-file-input') chooseFiles([...target.files]);
      if (target.closest('#ops-upload-form') && target.name) state.uploadValues[target.name] = target.value;
      if (target.id === 'ops-review-action') {
        const field = root.querySelector('#ops-owner-field');
        if (field) { field.classList.toggle('ops-hidden', target.value !== 'assign'); field.querySelector('input').required = target.value === 'assign'; }
      }
      if (target.id === 'ops-action-target') {
        for (const kind of ['invoice', 'exception', 'document']) {
          const field = root.querySelector('#ops-target-' + kind);
          field.classList.toggle('ops-hidden', target.value !== kind);
          field.querySelector('input,select').required = target.value === kind;
        }
      }
      if (target.id === 'ops-action-type') {
        const field = root.querySelector('#ops-action-amount-field');
        field.classList.toggle('ops-hidden', target.value !== 'propose_adjustment');
        field.querySelector('input').required = target.value === 'propose_adjustment';
        root.querySelector('#ops-action-help').textContent = actionHelp(target.value);
      }
    }, options);
    root.addEventListener('input', event => {
      if (event.target.id === 'ops-exception-search') { state.exceptionFilters.query = event.target.value; paintExceptionRows(); }
      if (event.target.closest('#ops-upload-form') && event.target.name) state.uploadValues[event.target.name] = event.target.value;
    }, options);
    root.addEventListener('keydown', event => {
      if (event.target.id === 'ops-chat-question' && event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); event.target.closest('form').requestSubmit(); }
      if (event.target.id === 'ops-drop-zone' && ['Enter', ' '].includes(event.key)) { event.preventDefault(); root.querySelector('#ops-file-input').click(); }
    }, options);
    for (const type of ['dragenter', 'dragover', 'dragleave', 'drop']) root.addEventListener(type, event => {
      const zone = event.target.closest('#ops-drop-zone');
      if (!zone) return;
      event.preventDefault();
      zone.classList.toggle('is-dragging', type === 'dragenter' || type === 'dragover');
      if (type === 'drop') chooseFiles([...event.dataTransfer.files]);
    }, options);
    return controller;
  }

  function unmount() {
    state.controller?.abort();
    state.controller = null;
    clearTimeout(state.uploadPoll);
    state.uploadPoll = null;
    state.token += 1;
    state.container = null;
    state.route = null;
  }

  async function mount(route) {
    unmount();
    if (!routes[route]) return;
    state.route = route;
    state.container = document.getElementById('ops-workspace');
    if (!state.container) return;
    const token = state.token;
    state.controller = bindEvents(state.container);
    try {
      if (route === 'exceptions') await loadExceptions(token);
      if (route === 'assistant') await loadAssistant(token);
      if (route === 'ingest') await Promise.all([loadJobs(token), loadIntakeDocuments(token)]);
      if (route === 'connections') await loadConnections(token);
      if (route === 'activity') await loadActions(token);
    } catch (error) {
      if (!current(route, token)) return;
      const selector = {exceptions: '#ops-exception-rows', assistant: '#ops-assistant-status', ingest: '#ops-jobs', connections: '#ops-connections', activity: '#ops-actions-list'}[route];
      const node = state.container.querySelector(selector);
      if (node) node.innerHTML = route === 'exceptions' ? `<tr><td colspan="6">${failure('The exception queue could not be loaded', error)}</td></tr>` : failure('This workspace could not be loaded', error);
    }
  }

  return {routes, mount, unmount, openException, openAction, openAnalysis, proposeAction};
}

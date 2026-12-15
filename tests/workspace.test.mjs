import assert from 'node:assert/strict';
import test from 'node:test';
import {parseAmountCents, buildActionPayload, exceptionTransitions, filterExceptions, renderChatTurn, renderExceptionRows, createWorkspace} from '../app/static/workspace.js';

// These tests exercise financial input, lifecycle choices, and source rendering.
// Full interaction and layout are separately tested in Chromium.

test('proposed adjustments preserve exact signed cents and reject ambiguous amounts', () => {
  assert.equal(parseAmountCents('-120.10'), -12010);
  assert.equal(parseAmountCents('0.29'), 29);
  assert.equal(parseAmountCents(' 14000000.01 '), 1400000001);
  assert.equal(parseAmountCents('0'), 0);
  for (const input of ['1.005', '1e3', 'NaN', 'Infinity', '$120', '1,200', '', '12.00/2', '90071992547410.00']) {
    assert.throws(() => parseAmountCents(input), Error, input);
  }
});

test('exception review offers only supported lifecycle transitions and no financial approval', () => {
  assert.deepEqual(exceptionTransitions('archived').map(action => action.id), ['reopen']);
  assert.deepEqual(exceptionTransitions('resolved').map(action => action.id), ['assign', 'archive', 'reopen']);
  assert.ok(exceptionTransitions('open').some(action => action.id === 'acknowledge'));
  assert.ok(!exceptionTransitions('investigating').some(action => ['acknowledge', 'investigate', 'archive'].includes(action.id)));
  for (const status of ['open', 'acknowledged', 'investigating', 'resolved', 'dismissed', 'archived']) {
    assert.ok(!exceptionTransitions(status).some(action => /approve|pay|post|execute/.test(action.id)));
  }
});

test('queue filters preserve historical dispositions and do not mutate source records', () => {
  const rows = [
    {id: 'EX-1', title: 'Arithmetic difference', status: 'open', severity: 'medium', method: 'deterministic', owner: 'Finance'},
    {id: 'EX-2', title: 'Explained split', status: 'resolved', severity: 'high', method: 'reviewed_snapshot'},
    {id: 'EX-3', title: 'Missing commercial support', status: 'investigating', severity: 'high', method: 'llm_assisted', owner: 'Commercial'},
  ];
  const original = structuredClone(rows);
  assert.deepEqual(filterExceptions(rows, {status: 'active'}).map(row => row.id), ['EX-3', 'EX-1']);
  assert.deepEqual(filterExceptions(rows, {status: 'all', query: 'finance', method: 'deterministic'}).map(row => row.id), ['EX-1']);
  assert.deepEqual(filterExceptions(rows, {status: 'resolved'}).map(row => row.id), ['EX-2']);
  assert.deepEqual(rows, original);
});

test('exception rows escape record text and retain the meaning of referenced amounts', () => {
  const html = renderExceptionRows([
    {id: 'EX-" onmouseover="bad', title: '<script>bad()</script>', description: '<b>Unsupported</b>',
      project: 'a', severity: 'high', status: 'open', method: 'llm_assisted', determination: 'suspected',
      amount_cents: null, amount: 999999, amount_label: 'Financial impact not established', owner: '<img src=x onerror=bad()>'},
    {id: 'EX-2', title: 'Rate check', severity: 'medium', status: 'open', method: 'deterministic',
      amount_cents: 12010, amount_label: 'Affected population; not verified savings'},
  ], () => 'Example project');
  assert.doesNotMatch(html, /<script>|<img src=x/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Suspected discrepancy/);
  assert.match(html, /Not quantified/);
  assert.match(html, /\$120\.10/);
  assert.match(html, /Affected population; not verified savings/);
  assert.doesNotMatch(html, /\$999,999/);
});

test('chat links exact source references and labels an existing reviewed finding', () => {
  const html = renderChatTurn({question: 'What supports the rate?', response: {
    mode: 'reviewed_answer', generated_at: '2026-01-03T12:00:00Z',
    claims: [{text: 'The fictional rate differs by $120.', kind: 'reviewed_finding', finding_id: 'DEMO-1', amount_meaning: 'Difference, not recovery', citation_ids: ['c1']}],
    citations: [{id: 'c1', source_id: 'S005', filename: 'rate<schedule>.csv', locator: 'CSV row 3', quote: '<not HTML> 120.00'}],
    limitations: ['Approval is not established.'],
  }}, 2);
  assert.match(html, /Reviewed analysis/);
  assert.match(html, /Reviewed finding · DEMO-1 · Difference, not recovery/);
  assert.match(html, /data-ops-source="S005"/);
  assert.match(html, /data-ops-locator="CSV row 3"/);
  assert.match(html, /data-ops-citation="ops-citation-2-1"/);
  assert.match(html, /rate&lt;schedule&gt;\.csv/);
  assert.match(html, /&lt;not HTML&gt;/);
  assert.match(html, /Approval is not established/);
});

test('an unresolved model citation cannot render an unsupported substantive claim', () => {
  const html = renderChatTurn({question: 'Any savings?', response: {
    mode: 'model_synthesis', claims: [{text: 'Confirmed savings of $900,000.', citation_ids: ['invented']}],
    citations: [], limitations: ['Missing source.'],
  }});
  assert.doesNotMatch(html, /Confirmed savings of \$900,000/);
  assert.doesNotMatch(html, /data-ops-citation=/);
  assert.match(html, /supporting citation was unavailable/);
});

test('evidence-only and insufficient answers never claim a model connection', () => {
  const html = renderChatTurn({question: '<script>q</script>', response: {
    mode: 'insufficient_evidence', answer: 'No matching evidence was found.',
    claims: [], citations: [], limitations: ['A model is not configured.'],
  }});
  assert.match(html, /Insufficient evidence/);
  assert.match(html, /No matching evidence was found/);
  assert.doesNotMatch(html, /Model-assisted answer|<script>/);
});

test('new workspaces distinguish local proposals and file exports from external integrations', () => {
  const workspace = createWorkspace({getSnapshot: () => ({meta: {mode: 'demo'}, breakdown: {projects: [{id: 'p', name: 'Example project'}]}}), getProject: () => 'p'});
  assert.deepEqual(Object.keys(workspace.routes), ['exceptions', 'assistant', 'ingest', 'connections', 'activity']);
  const intake = workspace.routes.ingest.render();
  assert.match(intake, /accept="\.pdf,\.xlsx,\.csv,\.docx,\.txt,\.md,\.zip"/);
  for (const field of ['contractor', 'contract', 'po', 'invoice', 'source_system', 'version_label', 'supersedes', 'actor']) assert.match(intake, new RegExp('name="' + field + '"'));
  assert.match(intake, /A system export is a file upload, not a live connection/);
  assert.match(workspace.routes.activity.render(), /No email, SAP update, payment approval, or financial posting is sent/);
  assert.match(workspace.routes.connections.render(), /explicitly configured/);
  for (const route of Object.values(workspace.routes)) assert.match(route.render(), /id="ops-workspace"/);
});


test('action composition submits exactly the selected primary record despite related context', () => {
  const base = {type: 'propose_adjustment', target_kind: 'invoice', actor: ' Analyst ', reason: 'Review documented difference',
    invoice_id: 'INV-1', document_id: 'SOURCE-1', exception_id: 'EX-1', owner: '', details: '', amount: '-120.10'};
  const payload = buildActionPayload(base);
  assert.equal(payload.invoice_id, 'INV-1');
  assert.equal(payload.actor, 'Analyst');
  assert.equal(payload.amount_cents, -12010);
  assert.ok(!('document_id' in payload));
  assert.ok(!('exception_id' in payload));
  assert.ok(!('target_kind' in payload));
  assert.equal(buildActionPayload({...base, target_kind: 'document'}).document_id, 'SOURCE-1');
  assert.equal(buildActionPayload({...base, target_kind: 'exception'}).exception_id, 'EX-1');
  assert.throws(() => buildActionPayload({...base, invoice_id: ''}), /primary/);
  assert.throws(() => buildActionPayload({...base, target_kind: 'all'}), /primary/);
});

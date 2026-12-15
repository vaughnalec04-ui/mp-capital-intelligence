// Executes the shipped UI code with a small DOM adapter and in-memory API replies.
// These are render/integration smoke checks, not browser or visual-layout tests.
// No private data, external network, DOM package or browser is used.
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');
const fixture = JSON.parse(read('app/data/demo.json'));
const publicContext = JSON.parse(read('app/data/public_context.json'));
const copy = value => JSON.parse(JSON.stringify(value));

function domAdapter() {
  const nodes = new Map();
  let document;
  class Element {
    constructor(id = '') {
      this.id = id;
      this.hidden = ['detail-drawer', 'drawer-backdrop', 'modal', 'modal-backdrop', 'toast'].includes(id);
      this.html = '';
      this.textContent = '';
      this.value = '';
      this.listeners = new Map();
      this.childIDs = [];
      const classes = new Set();
      this.classList = {
        add: value => classes.add(value),
        remove: value => classes.delete(value),
        contains: value => classes.has(value),
        toggle: value => classes.has(value) ? classes.delete(value) : classes.add(value),
      };
    }
    get innerHTML() { return this.html; }
    set innerHTML(html) {
      this.html = String(html);
      for (const id of this.childIDs) nodes.delete(id);
      this.childIDs = [];
      for (const match of this.html.matchAll(/\bid="([^"]+)"/g)) {
        const id = match[1];
        nodes.set(id, new Element(id));
        this.childIDs.push(id);
      }
    }
    addEventListener(type, callback) {
      const callbacks = this.listeners.get(type) || [];
      callbacks.push(callback);
      this.listeners.set(type, callbacks);
    }
    focus() { document.activeElement = this; }
    querySelector(selector) {
      if (selector.startsWith('#')) return nodes.get(selector.slice(1)) || null;
      if (selector === 'button' || selector === 'input,button,select') {
        return /<(button|input|select)\b/.test(this.html) ? new Element() : null;
      }
      return null;
    }
    querySelectorAll() { return []; }
  }
  const sidebar = new Element('sidebar');
  document = {
    title: '',
    activeElement: null,
    body: new Element('body'),
    listeners: new Map(),
    addEventListener(type, callback) {
      const callbacks = this.listeners.get(type) || [];
      callbacks.push(callback);
      this.listeners.set(type, callbacks);
    },
    querySelector(selector) {
      if (selector === '.sidebar') return sidebar;
      if (/^#[\w-]+$/.test(selector)) return nodes.get(selector.slice(1)) || null;
      if (selector === '#detail-drawer .drawer-body') {
        return nodes.get('drawer-body') || null;
      }
      return null;
    },
    querySelectorAll() { return []; },
  };
  for (const match of read('app/static/index.html').matchAll(/\bid="([^"]+)"/g)) {
    nodes.set(match[1], new Element(match[1]));
  }
  // Error rendering writes this descendant directly; keep it observable to tests.
  nodes.set('drawer-body', new Element('drawer-body'));
  return {document, nodes};
}

async function loadApp() {
  const snapshot = copy(fixture);
  const {document, nodes} = domAdapter();
  const requests = [];
  const details = new Map();
  const documents = snapshot.documents.map(source => {
    const text = read(source.path);
    const doc = {
      id: `content-${source.id}`, source_id: source.id, filename: source.name,
      kind: source.category, project: source.project, format: source.type,
      pages: 0, chunks: 1, status: 'indexed', warnings: [], aliases: [source.id],
    };
    details.set(source.id, {
      document: doc,
      chunks: [{id: source.id, locator: 'Rows 1–' + text.split('\n').length,
        row_start: 1, row_end: text.split('\n').length, text}],
      total_chunks: 1, offset: 0, limit: 12,
    });
    return doc;
  });
  const location = {hash: '#overview', reload() {}};
  const window = {location, addEventListener() {}, scrollTo() {}, print() {}};
  const fetch = async path => {
    const url = new URL(path, 'http://app.test');
    requests.push(url);
    let payload;
    if (url.pathname === '/api/snapshot') payload = snapshot;
    else if (url.pathname === '/api/public-context') payload = publicContext;
    else if (url.pathname === '/api/documents') {
      const offset = Number(url.searchParams.get('offset') || 0);
      const limit = Number(url.searchParams.get('limit') || 200);
      payload = {documents: documents.slice(offset, offset + limit), total: documents.length};
    } else if (url.pathname.endsWith('/relationships')) {
      payload = {invoices: [], findings: []};
    } else if (url.pathname.startsWith('/api/documents/')) {
      const id = decodeURIComponent(url.pathname.split('/').at(-1));
      payload = details.get(id);
    } else if (url.pathname === '/api/search') {
      const query = (url.searchParams.get('q') || '').toLowerCase();
      const results = [...details.values()].filter(d => d.chunks.some(c => c.text.toLowerCase().includes(query))).map(d => ({
        ...d.document, document_id: d.document.id, source_id: d.document.source_id,
        text: d.chunks[0].text, snippet: d.chunks[0].text.slice(0, 300), locator: d.chunks[0].locator,
      }));
      payload = {results, total: results.length};
    }
    return {
      ok: payload !== undefined, statusText: payload === undefined ? 'Not Found' : 'OK',
      json: async () => copy(payload === undefined ? {detail: 'Fixture endpoint not found'} : payload),
    };
  };
  const context = vm.createContext({
    document, window, location, fetch, URL, URLSearchParams, console,
    setTimeout: callback => { callback(); return 0; }, clearTimeout() {},
  });
  for (const file of ['ui.js', 'charts.js', 'insights.js', 'workspace.js', 'investigations.js', 'app.js']) {
    let code = read(`app/static/${file}`)
      .replace(/^import .*?;\s*$/gm, '')
      .replace(/^export\s+/gm, '');
    if (file === 'app.js') {
      assert.match(code, /\bboot\(\);\s*$/, 'The actual application entry point must be exercised');
      code = code.replace(/\bboot\(\);\s*$/, 'globalThis.appBoot = boot();');
      code += '\nglobalThis.appTest = {state,render,docsFiltered,openFinding,openDocument,openInvoice,searchEvidence};';
    }
    vm.runInContext(code, context, {filename: fileURLToPath(new URL(`app/static/${file}`, root))});
  }
  await context.appBoot;
  assert.match(nodes.get('main').innerHTML, /<h1>Capital intelligence<\/h1>/, 'The entry point must successfully load the overview');
  return {api: context.appTest, document, nodes, requests, details, documents, location};
}

test('all seven routes render for the portfolio and three fictional projects', async () => {
  const app = await loadApp();
  const headings = {
    overview: 'Capital intelligence', findings: 'Analytical findings',
    costs: 'Cost &amp; commitments', workforce: 'Workforce intelligence',
    sites: 'Site intelligence', library: 'Reference library', search: 'Evidence explorer',
  };
  for (const project of ['portfolio', ...fixture.breakdown.projects.map(p => p.id)]) {
    for (const [route, heading] of Object.entries(headings)) {
      app.api.state.project = project;
      app.location.hash = `#${route}`;
      await app.api.render();
      const html = app.nodes.get('main').innerHTML;
      assert.ok(html.includes(`<h1>${heading}</h1>`), `${project}/${route} heading`);
      assert.doesNotMatch(html, /\b(?:NaN|undefined|Infinity)\b/, `${project}/${route} missing or non-finite value`);
      assert.equal(app.nodes.get('dataset-badge').textContent, 'Synthetic demo');
    }
  }
  assert.match(app.nodes.get('navigation').innerHTML, /href="#workforce"/);
  assert.match(app.nodes.get('research-navigation').innerHTML, /href="#library"/);
  assert.ok(app.requests.some(url => url.pathname === '/api/documents'));
});

test('reference filtering includes policies, data and shared support while respecting project scope', async () => {
  const {api, documents} = await loadApp();
  api.state.documents = [
    ...documents,
    {source_id: 'policy-example', filename: 'policy.txt', kind: 'policy', project: 'portfolio', format: 'TXT'},
    {source_id: 'data-example', filename: 'reference.csv', kind: 'data', project: 'portfolio', format: 'CSV'},
    {source_id: 'support-example', filename: 'support.txt', kind: 'supporting', project: 'alder', format: 'TXT'},
    {source_id: 'unrelated-example', filename: 'unrelated.txt', kind: 'reference', project: 'cobalt', format: 'TXT'},
  ];
  api.state.docKind = 'reference';
  api.state.project = 'alder';
  const filtered = Array.from(api.docsFiltered());
  const ids = filtered.map(d => d.source_id);
  for (const expected of ['policy-example', 'data-example', 'support-example']) assert.ok(ids.includes(expected));
  assert.ok(!ids.includes('unrelated-example'));
  assert.ok(filtered.every(d => !['invoice', 'agreement'].includes(d.kind)));
});

test('finding evidence and source text are escaped, and spreadsheet citations reach the row API', async () => {
  const app = await loadApp();
  const injected = '<img src=x onerror="unsafe()">';
  const finding = copy(fixture.findings[0]);
  finding.id = 'render-safety-example';
  finding.title = injected;
  finding.summary = injected;
  finding.evidence = [{source_id: 'S900', locator: 'Example sheet!DP137', quote: injected}];
  app.api.state.snapshot.findings.push(finding);
  app.api.openFinding(finding.id);
  const findingHTML = app.nodes.get('detail-drawer').innerHTML;
  assert.ok(!findingHTML.includes(injected));
  assert.match(findingHTML, /&lt;img src=x onerror=&quot;unsafe\(\)&quot;&gt;/);
  assert.match(findingHTML, /data-source="S900"/);

  app.api.state.snapshot.documents.push({id: 'S900', name: 'Example.xlsx', type: 'XLSX'});
  app.details.set('S900', {
    document: {source_id: 'S900', filename: `${injected}.xlsx`, kind: 'data', project: 'portfolio', format: 'XLSX'},
    chunks: [{sheet: 'Example sheet', row_start: 137, row_end: 137, locator: 'Example sheet!row 137', text: injected}],
    total_chunks: 1,
  });
  await app.api.openDocument('S900', 'Example sheet!DP137');
  const request = app.requests.findLast(r => r.pathname === '/api/documents/S900');
  assert.ok(request, 'The exact source endpoint must be requested');
  assert.equal(request.pathname, '/api/documents/S900');
  assert.equal(request.searchParams.get('row'), '137');
  assert.equal(request.searchParams.get('sheet'), 'Example sheet');
  assert.equal(request.searchParams.has('page'), false);
  const sourceHTML = app.nodes.get('detail-drawer').innerHTML;
  assert.ok(!sourceHTML.includes(injected));
  assert.match(sourceHTML, /&lt;img src=x onerror=&quot;unsafe\(\)&quot;&gt;/);
  assert.match(sourceHTML, /href="\/api\/documents\/S900\/download"/);
  assert.doesNotMatch(sourceHTML, /Locating the source passage/);
});

test('PDF evidence requests the cited page and keeps the original-preview page anchor', async () => {
  const app = await loadApp();
  app.api.state.snapshot.documents.push({id: 'S901', name: 'Example.pdf', type: 'PDF'});
  app.details.set('S901', {
    document: {source_id: 'S901', filename: 'Example.pdf', kind: 'reference', project: 'portfolio', format: 'PDF'},
    chunks: [{page: 2, locator: 'Page 2', text: 'A fictional source passage.'}], total_chunks: 1,
  });
  await app.api.openDocument('S901', 'pp. 2–3');
  const request = app.requests.findLast(r => r.pathname === '/api/documents/S901');
  assert.ok(request);
  assert.equal(request.searchParams.get('page'), '2');
  assert.equal(request.searchParams.has('row'), false);
  assert.match(app.nodes.get('detail-drawer').innerHTML, /\/api\/documents\/S901\/preview#page=2/);
});

test('different invoices in a shared CSV open their own financial records', async () => {
  const app = await loadApp();
  const first = fixture.invoices[0];
  const second = fixture.invoices.find(invoice => invoice.source_id === first.source_id && invoice.id !== first.id);
  assert.ok(second, 'The demo must exercise more than one invoice per source file');
  app.api.openInvoice(first.id);
  assert.ok(app.nodes.get('detail-drawer').innerHTML.includes(`Invoice ${first.invoice_number}`));
  app.api.openInvoice(second.id);
  assert.ok(app.nodes.get('detail-drawer').innerHTML.includes(`Invoice ${second.invoice_number}`));
  assert.notEqual(first.invoice_number, second.invoice_number);
});

test('evidence search sends the query and renders the returned source pointers', async () => {
  const app = await loadApp();
  app.location.hash = '#search';
  await app.api.render();
  await app.api.searchEvidence('timekeeper');
  const request = app.requests.at(-1);
  assert.equal(request.pathname, '/api/search');
  assert.equal(request.searchParams.get('q'), 'timekeeper');
  const html = app.nodes.get('evidence-results').innerHTML;
  assert.match(html, /Evidence retrieved/);
  assert.match(html, /data-source="S\d+"/);
  assert.doesNotMatch(html, /\b(?:NaN|undefined|Infinity)\b/);
});

test('a portfolio finding keeps its amount meaning and scope qualification under a project filter', async () => {
  const app = await loadApp();
  const finding = {
    ...copy(fixture.findings[0]),
    id: 'CEO-AMOUNT-EXAMPLE', project: 'portfolio', priority: 'high',
    applicable_project_ids: ['alder', 'cobalt'],
    title: 'Synthetic multi-project version review',
    amount: 123456,
    amount_label: 'Earlier-copy invoice-face value; payment status unknown',
  };
  app.api.state.snapshot.findings = [finding];
  app.api.state.project = 'alder';
  for (const route of ['overview', 'findings']) {
    app.location.hash = `#${route}`;
    await app.api.render();
    const html = app.nodes.get('main').innerHTML;
    assert.match(html, /data-finding="CEO-AMOUNT-EXAMPLE"/);
    assert.ok(html.includes(finding.amount_label));
    if (route === 'overview') {
      assert.match(html, /Reviewed portfolio case · amount is not recalculated for this project/);
    } else {
      assert.match(html, /Project filters select applicability; reviewed cases are not recalculated/);
    }
  }
});

test('finding evidence distinguishes source material from calculations and review interpretations', async () => {
  const app = await loadApp();
  const examples = [
    ['source_excerpt', 'Source excerpt', 'Fictional original passage'],
    ['source_cells', 'Source cells', 'Fictional spreadsheet cells'],
    ['computed_summary', 'Calculated from source', 'Fictional calculated result'],
    ['review_summary', 'Review interpretation', 'Fictional analyst interpretation'],
    [undefined, 'Recorded evidence', 'Fictional legacy evidence'],
  ];
  const finding = {
    ...copy(fixture.findings[0]), id: 'CEO-EVIDENCE-EXAMPLE',
    evidence: examples.map(([kind, , quote]) => ({source_id: 'S006', locator: 'Example section', kind, quote})),
  };
  app.api.state.snapshot.findings = [finding];
  app.api.openFinding(finding.id);
  const html = app.nodes.get('detail-drawer').innerHTML;
  const cards = [...html.matchAll(/<div class="evidence-card">([\s\S]*?)<\/div><p>([^<]*)<\/p>/g)];
  assert.equal(cards.length, examples.length);
  examples.forEach(([, label, quote], index) => {
    assert.ok(cards[index][1].includes(label), `${quote} must be labeled ${label}`);
    assert.equal(cards[index][2], quote);
  });
});

test('invoice drawers expose and escape the source qualifications carried by the record', async () => {
  const app = await loadApp();
  const invoice = app.api.state.snapshot.invoices[0];
  invoice.limits = [
    'Synthetic top-sheet amount only; attachment tie-out is pending.',
    'A copied <total> does not establish payment.',
  ];
  app.api.openInvoice(invoice.id);
  const html = app.nodes.get('detail-drawer').innerHTML;
  assert.match(html, /<h3>Source qualifications<\/h3>/);
  assert.ok(html.includes(invoice.limits[0]));
  assert.match(html, /A copied &lt;total&gt; does not establish payment\./);
  assert.match(html, /Invoice-face amount · payment status not established/);
  assert.doesNotMatch(html, /A copied <total>/);
});

test('site filters retain shared corporate context and show every supporting source with its scope and dates', async () => {
  const app = await loadApp();
  const firstSource = {
    id: 'SYNTH-PUBLIC-A', title: 'Fictional award announcement', publisher: 'Example agency',
    url: 'https://example.org/fictional-award', publication_date: '2026-03-09',
  };
  const secondSource = {
    id: 'SYNTH-PUBLIC-B', title: 'Fictional subsequent filing', publisher: 'Example issuer',
    url: 'https://example.org/fictional-filing', publication_date: '2026-07-31',
  };
  const baseFact = {
    value: 'Illustrative context', summary: 'A fictional statement for a render test.',
    implication: 'The scope boundary remains visible.', limitations: 'No actual company claim.',
    status: 'published_conditional_incentive', as_of: '2026-06-30', published: '2026-07-31',
    scope: {site: 'Shared company context', entity: 'Example consolidated issuer; not a facility total'},
    source_locator: 'Announcement terms; subsequent filing, Note 7',
    source: firstSource, source_ids: [firstSource.id, secondSource.id, firstSource.id],
  };
  app.api.state.public = {
    sites: [
      {id: 'fictional-east', name: 'Fictional East', location: 'Example location A', capacity: 100, capacity_label: 'Planned capacity'},
      {id: 'fictional-west', name: 'Fictional West', location: 'Example location B', capacity: 200, capacity_label: 'Planned capacity'},
    ],
    sources: [firstSource, secondSource],
    facts: [
      {...baseFact, id: 'CORPORATE-EXAMPLE', title: 'Fictional corporate context', site_ids: []},
      {...baseFact, id: 'EAST-EXAMPLE', title: 'Fictional East fact', site_ids: ['fictional-east']},
      {...baseFact, id: 'WEST-EXAMPLE', title: 'Fictional West fact', site_ids: ['fictional-west']},
    ],
  };
  app.location.hash = '#sites';
  app.api.state.site = 'fictional-east';
  await app.api.render();
  const html = app.nodes.get('main').innerHTML;
  assert.match(html, /<h3>Fictional corporate context<\/h3>/);
  assert.match(html, /<h3>Fictional East fact<\/h3>/);
  assert.doesNotMatch(html, /<h3>Fictional West fact<\/h3>/);
  const cards = [...html.matchAll(/<article class="public-fact">([\s\S]*?)<\/article>/g)];
  assert.equal(cards.length, 2);
  for (const [, card] of cards) {
    assert.match(card, /Conditional incentive/);
    assert.match(card, /Shared company context/);
    assert.match(card, /Example consolidated issuer; not a facility total/);
    assert.match(card, /Announcement terms; subsequent filing, Note 7/);
    assert.match(card, /As of 2026-06-30 · Latest dated source 2026-07-31/);
    assert.match(card, /2 supporting sources · scope and citations/);
    assert.equal(card.split(`href="${firstSource.url}"`).length - 1, 1, 'A repeated source ID must not duplicate its link');
    assert.equal(card.split(`href="${secondSource.url}"`).length - 1, 1, 'The second source must have its own link');
    assert.match(card, /2026-03-09/);
    assert.match(card, /2026-07-31/);
  }
});

test('an empty workforce scope is a coverage gap and an unobserved holiday is not zero assurance', async () => {
  const app = await loadApp();
  const project = app.api.state.snapshot.breakdown.projects.find(p => p.id === 'alder');
  Object.assign(project.metrics, {people: 0, hours: 0, billable_hours: 0});
  Object.assign(app.api.state.snapshot.workforce.weekly_by_project, {alder: []});
  Object.assign(app.api.state.snapshot.workforce.roles_by_project, {alder: []});
  app.api.state.snapshot.workforce.holiday_by_project.alder = {
    name: 'Fictional holiday', date: '2026-04-03', hours: 0, people: 0, amount: 0, records: [],
  };
  app.api.state.project = 'alder';
  app.location.hash = '#workforce';
  await app.api.render();
  const html = app.nodes.get('main').innerHTML;
  assert.match(html, /No records in scope/);
  assert.match(html, /No holiday allocations were observed in this extract for the selected scope\./);
  assert.match(html, /This does not establish whether work occurred\./);
  assert.match(html, /A missing prerequisite is shown as a coverage gap\./);
  assert.match(html, /It is not reported as zero exceptions or a passed control\./);
  assert.doesNotMatch(html, />Available</);
  const holidayCard = html.match(/HOLIDAY LENS([\s\S]*?)<\/section>/)?.[1];
  assert.ok(holidayCard);
  assert.doesNotMatch(holidayCard, /mini-stat/);
});

test('upload scopes filter project and document kind as a pair instead of combining unrelated associations', async () => {
  const app = await loadApp();
  app.api.state.documents = [
    {source_id: 'SYNTH-UPLOAD-A', filename: 'paired-scope-a.txt', kind: 'agreement', project: 'alder', format: 'TXT',
      upload_scopes: [{project: 'cobalt', kind: 'reference'}, {project: 'pilot', kind: 'data'}]},
    {source_id: 'SYNTH-UPLOAD-B', filename: 'paired-scope-b.txt', kind: 'invoice', project: 'cobalt', format: 'TXT',
      upload_scopes: [{project: 'alder', kind: 'policy'}]},
    {source_id: 'SYNTH-UPLOAD-SHARED', filename: 'shared-support.txt', kind: 'supporting', project: 'portfolio', format: 'TXT'},
  ];
  const ids = (project, kind) => {
    app.api.state.project = project;
    app.api.state.docKind = kind;
    return Array.from(app.api.docsFiltered(), d => d.source_id).sort();
  };
  assert.deepEqual(ids('alder', 'reference'), ['SYNTH-UPLOAD-B', 'SYNTH-UPLOAD-SHARED']);
  assert.deepEqual(ids('cobalt', 'reference'), ['SYNTH-UPLOAD-A', 'SYNTH-UPLOAD-SHARED']);
  assert.deepEqual(ids('pilot', 'reference'), ['SYNTH-UPLOAD-A', 'SYNTH-UPLOAD-SHARED']);
  assert.deepEqual(ids('alder', 'agreement'), ['SYNTH-UPLOAD-A']);
  assert.deepEqual(ids('cobalt', 'agreement'), [], 'Cobalt must not inherit Alder’s agreement association');
  assert.deepEqual(ids('alder', 'invoice'), [], 'Alder must not inherit Cobalt’s invoice association');
});

test('reviewed source corruption remains visible even when the text index reports success', async () => {
  const app = await loadApp();
  const sourceId = 'SYNTH-CORRUPT-EXAMPLE';
  const note = 'Source-level corruption in this fictional workbook; extracted values are not authoritative.';
  const indexed = {
    id: 'synthetic-content-id', source_id: sourceId, filename: 'fictional-corrupt-workbook.xlsx',
    kind: 'data', project: 'portfolio', format: 'XLSX', status: 'indexed', warnings: [], chunks: 1,
  };
  app.api.state.snapshot.documents.push({id: sourceId, name: indexed.filename, type: 'XLSX', extraction_note: note});
  app.documents.push(indexed);
  app.details.set(sourceId, {
    document: indexed,
    chunks: [{sheet: 'Example', locator: 'Example!row 2', row_start: 2, row_end: 2, text: 'Row 2: Illustrative values'}],
    total_chunks: 1,
  });
  app.location.hash = '#library';
  await app.api.render();
  const tableHTML = app.nodes.get('document-table').innerHTML;
  const row = [...tableHTML.matchAll(/<tr>([\s\S]*?)<\/tr>/g)].find(match => match[1].includes(indexed.filename))?.[1];
  assert.ok(row, 'The source should be listed in the reference library');
  assert.match(row, /Review extraction/);
  assert.doesNotMatch(row, />Searchable</);
  await app.api.openDocument(sourceId, 'Example!row 2');
  const html = app.nodes.get('detail-drawer').innerHTML;
  assert.ok(html.includes(note));
  assert.match(html, /Extracted source text/);
  assert.ok(html.includes(`/api/documents/${sourceId}/download`));
});

test('extended recorded days show a 16-hour screening observation with a source and preserve cross-project totals', async () => {
  const app = await loadApp();
  // Only the in-memory fixture takes the reviewed-data branch. These worker records are invented.
  app.api.state.snapshot.meta.mode = 'actual';
  app.api.state.snapshot.workforce.outlier_screen_status = 'evaluated';
  app.api.state.snapshot.workforce.daily_outliers = [{
    person: 'Synthetic worker Q', date: '2026-06-10', projects: ['alder', 'cobalt'],
    hours: 17.25, cost: 1234.5, source_id: 'S006', locator: 'Example allocations!row 2',
  }];
  app.api.state.project = 'alder';
  app.location.hash = '#workforce';
  await app.api.render();
  const html = app.nodes.get('main').innerHTML;
  const section = html.match(/EXTENDED RECORDED DAYS([\s\S]*?)<\/section>/)?.[1];
  assert.ok(section);
  assert.match(section, /1 observations?/);
  assert.match(section, /A review population, not an attendance conclusion/);
  assert.match(section, /above a 16-hour screening threshold, allowing 0\.01 hours for rounding/);
  assert.match(section, /Totals span all project allocations before selecting relevant projects/);
  assert.match(section, /This threshold is not a contract limit/);
  assert.match(section, /badge events and approvals are needed to interpret each record/);
  assert.match(section, /Synthetic worker Q/);
  assert.match(section, /data-source="S006"/);
  for (const project of ['alder', 'cobalt']) {
    assert.ok(section.includes(fixture.breakdown.projects.find(p => p.id === project).name));
  }
  assert.doesNotMatch(section, /violation|confirmed overcharge/i);

  app.api.state.project = 'pilot';
  await app.api.render();
  const emptySection = app.nodes.get('main').innerHTML.match(/EXTENDED RECORDED DAYS([\s\S]*?)<\/section>/)?.[1];
  assert.ok(emptySection);
  assert.doesNotMatch(emptySection, /Synthetic worker Q/);
  assert.match(emptySection, /No observations crossed this screening threshold in the selected population/);
  assert.match(emptySection, /Other time or attendance exceptions have not been ruled out/);
});

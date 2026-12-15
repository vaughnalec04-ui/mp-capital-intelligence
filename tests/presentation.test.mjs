import assert from 'node:assert/strict';
import test from 'node:test';
import {createPresentationFetch} from '../app/static/presentation.js';

function fixture() {
  const document = {id:'S001',source_id:'S001',filename:'Fictional evidence.csv',kind:'reference',project:'alder',upload_scopes:[{kind:'supporting',project:'birch'}]};
  const chunks = [
    {id:1,page:1,sheet:'Rates',row_start:1,row_end:20,locator:'Rates · rows 1–20',text:'Row 1: Engineer | rate 100'},
    {id:2,page:2,sheet:'Rates',row_start:21,row_end:40,locator:'Rates · rows 21–40',text:'Row 25: Timekeeper | rate 60'},
    {id:3,page:2,sheet:'Other',row_start:21,row_end:40,locator:'Other · rows 21–40',text:'Different sheet | rate 90'},
  ];
  return {documents:[document],details:{S001:{document,chunks,total_chunks:3}},aliases:{ALIAS:'S001'},collection:{documents:1,chunks:3},
    routes:{'/api/snapshot':{meta:{mode:'demo'}},'/api/documents/S001/analysis':{status:'limited'},'/api/exceptions/EX-1':{id:'EX-1',status:'open'},'/api/jobs':{jobs:[]}},
    scopes:{portfolio:{exceptions:{exceptions:[{id:'EX-1',status:'open',severity:'high',method:'deterministic',owner:null},{id:'EX-2',status:'resolved',severity:'low',method:'reviewed_snapshot',owner:'Example reviewer'}],summary:{}},actions:{actions:[]},activity:{events:[]}},alder:{exceptions:{exceptions:[],summary:{}},actions:{actions:[]},activity:{events:[]}}}};
}

test('presentation rejects every mutation and network request without falling through to fetch', async () => {
  const data=fixture(), before=JSON.stringify(data), read=createPresentationFetch(data);
  for (const method of ['POST','PATCH','PUT','DELETE']) {
    const response=await read('/api/exceptions/EX-1/events',{method,body:'{"action":"resolve"}'});
    assert.equal(response.status,405);assert.match((await response.json()).detail,/Read-only/);
  }
  assert.equal((await read('https://example.com/api/snapshot')).status,403);
  assert.equal((await read('/api/documents/S001/download')).status,410);
  assert.equal((await read('/api/documents/S001/preview')).status,410);
  assert.equal(JSON.stringify(data),before);
});

test('source citations preserve aliases and combine page, sheet and row restrictions', async () => {
  const read=createPresentationFetch(fixture());
  const row=await(await read('/api/documents/ALIAS?page=2&sheet=Rates&row=25')).json();
  assert.deepEqual(row.chunks.map(c=>c.id),[2]);assert.equal(row.document.requested_id,'ALIAS');assert.equal(row.total_chunks,1);
  const exact=await(await read('/api/documents/S001?locator='+encodeURIComponent('Other · rows 21–40'))).json();
  assert.deepEqual(exact.chunks.map(c=>c.id),[3]);
  const missing=await(await read('/api/documents/S001?row=99')).json();assert.equal(missing.evidence_available,false);assert.equal(missing.total_chunks,0);
  const page=await(await read('/api/documents/S001?limit=1&offset=1')).json();assert.equal(page.chunks[0].id,2);assert.equal(page.has_more,true);
  assert.equal((await(await read('/api/documents/ALIAS/analysis')).json()).status,'limited');
});

test('offline library search retains sources, upload scopes, and correct filtered counts', async () => {
  const read=createPresentationFetch(fixture());
  const docs=await(await read('/api/documents?kind=supporting&project=birch')).json();assert.equal(docs.total,1);
  assert.equal((await(await read('/api/documents?project=missing')).json()).total,0);
  const found=await(await read('/api/search?q=timekeeper+rate')).json();assert.equal(found.total,1);assert.equal(found.results[0].source_id,'S001');assert.equal(found.results[0].locator,'Rates · rows 21–40');
  const direct=await(await read('/api/search?q=ALIAS&limit=1')).json();assert.equal(direct.match_mode,'source_id');assert.equal(direct.total,3);assert.equal(direct.truncated,true);
  const exceptions=await(await read('/api/exceptions?status=open')).json();assert.equal(exceptions.summary.total,1);assert.equal(exceptions.summary.high_open,1);
  assert.equal((await(await read('/api/exceptions?project=alder')).json()).summary.total,0);
});

test('returned records are copies and cannot mutate captured financial evidence', async () => {
  const data=fixture(), read=createPresentationFetch(data);
  const response=await(await read('/api/exceptions/EX-1')).json();response.status='resolved';
  assert.equal((await(await read('/api/exceptions/EX-1')).json()).status,'open');
  assert.equal((await read('/api/missing')).status,404);
});

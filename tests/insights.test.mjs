import assert from 'node:assert/strict';
import test from 'node:test';
import {comparePeriods, executiveBrief} from '../app/static/insights.js';

const a={month:'2026-01',labor:1.01,greenville:2,materials:0,other:0,total:3.01,cents:{labor:101,greenville:200,materials:0,other:0,total:301},rows:2};
const b={month:'2026-02',labor:1.03,greenville:2,materials:1,other:0,total:4.03,cents:{labor:103,greenville:200,materials:100,other:0,total:403},rows:3};
test('cost contributions reconcile exactly in cents without double-counting the total',()=>{
 const result=comparePeriods([a,b],'2026-01','2026-02');
 assert.equal(result.delta_cents,102);
 assert.equal(result.components.reduce((sum,row)=>sum+row.delta_cents,0),102);
 assert.equal(result.components.find(row=>row.key==='labor').delta_cents,2);
});
test('partial periods show recorded dollar changes but no extrapolated trend percentage',()=>{
 const result=comparePeriods([a,{...b,partial_month:true}],'2026-01','2026-02');
 assert.equal(result.partial,true);assert.equal(result.percent,null);assert.equal(result.delta_cents,102);
});
test('missing, identical and reversed periods are explicit unavailable states',()=>{
 assert.equal(comparePeriods([a,b],'missing','2026-02').available,false);
 assert.equal(comparePeriods([a,b],'2026-01','2026-01').available,false);
 assert.equal(comparePeriods([a,b],'2026-02','2026-01').available,false);
});
test('unclassified changes remain a named residual and zero baseline has no percentage',()=>{
 const result=comparePeriods([{...a,total:0,cents:{labor:0,greenville:0,materials:0,other:0,total:0}},{...b,cents:{...b.cents,total:410}}],'2026-01','2026-02');
 assert.equal(result.percent,null);assert.equal(result.components.at(-1).key,'residual');
 assert.equal(result.components.reduce((s,r)=>s+r.delta_cents,0),410);
});
test('executive assessment respects project applicability and escapes source-authored text',()=>{
 const snapshot={meta:{as_of:'2026-02-03',period_end:'2026-01-31'},findings:[
  {id:'one',classification:'source_conflict',priority:'high',applicable_project_ids:['p1'],title:'<script>unsafe</script>',summary:'& data',evidence:[{}]},
  {id:'two',classification:'observation',applicable_project_ids:['p2'],title:'Separate project',summary:'Elsewhere',evidence:[]} ]};
 const html=executiveBrief(snapshot,'p1');assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>|Separate project/);
 assert.match(html,/not a combined savings estimate/);
});
test('project-filtered executive assessment explicitly preserves a portfolio case amount scope',()=>{
 const snapshot={meta:{},findings:[{id:'portfolio-case',classification:'source_conflict',priority:'high',project:'portfolio',applicable_project_ids:['alder'],title:'Shared review',summary:'A portfolio population',evidence:[]}]};
 assert.match(executiveBrief(snapshot,'alder'),/Portfolio case · referenced amount is not recalculated for this project/);
 assert.doesNotMatch(executiveBrief(snapshot,'portfolio'),/assessment-scope/);
});

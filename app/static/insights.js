import {esc,money,number,date,icon,chip,empty} from './ui.js';

const COST_BUCKETS=[['labor','Recorded onsite labor'],['greenville','Home-office labor'],['materials','Materials and equipment'],['other','Other charges']];

export function comparePeriods(rows, from, to){
 const earlier=rows.find(r=>r.month===from),later=rows.find(r=>r.month===to);
 if(!earlier||!later||from===to)return {available:false,reason:'Choose two different recorded periods.'};
 if(from>to)return {available:false,reason:'The comparison period must follow the baseline period.'};
 const cents=(r,k)=>Number.isSafeInteger(r.cents?.[k])?r.cents[k]:Math.round(Number(r[k]||0)*100);
 const components=COST_BUCKETS.map(([key,label])=>({key,label,earlier_cents:cents(earlier,key),later_cents:cents(later,key),delta_cents:cents(later,key)-cents(earlier,key)}));
 const baseline=cents(earlier,'total'),current=cents(later,'total'),delta=current-baseline;
 const residual=delta-components.reduce((sum,r)=>sum+r.delta_cents,0);
 if(residual)components.push({key:'residual',label:'Unclassified residual',earlier_cents:baseline-components.reduce((s,r)=>s+r.earlier_cents,0),later_cents:current-components.reduce((s,r)=>s+r.later_cents,0),delta_cents:residual});
 return {available:true,from,to,components,earlier_cents:baseline,later_cents:current,delta_cents:delta,
  partial:!!(earlier.partial_month||later.partial_month),percent:baseline&&!earlier.partial_month&&!later.partial_month?delta/Math.abs(baseline)*100:null,
  basis:later.date_basis||earlier.date_basis||'Recorded source period',from_rows:earlier.rows,to_rows:later.rows};
}

export function comparisonHTML(snapshot,project,from='',to=''){
 const rows=project==='portfolio'?snapshot.breakdown.monthly:(snapshot.breakdown.monthly_by_project?.[project]||[]);
 if(rows.length<2)return `<section class="card analytical-comparison">${empty('Period comparison unavailable','Two recorded periods in the selected project are needed.')}</section>`;
 const complete=rows.filter(r=>!r.partial_month),defaults=complete.length>=2?complete:rows;
 from=rows.some(r=>r.month===from)?from:defaults.at(-2).month;
 to=rows.some(r=>r.month===to)?to:defaults.at(-1).month;
 const result=comparePeriods(rows,from,to);
 const options=selected=>rows.map(r=>`<option value="${esc(r.month)}" ${r.month===selected?'selected':''}>${esc(r.month)}${r.partial_month?' · partial':''}</option>`).join('');
 const source=snapshot.documents?.find(d=>d.category==='mytrack'||d.document_type==='mytrack_extract')?.id;
 return `<section class="card analytical-comparison"><div class="comparison-heading"><div><span class="eyebrow">COST MOVEMENT</span><h3>What explains the change?</h3></div><div class="comparison-controls"><label>Baseline<select id="comparison-from">${options(from)}</select></label><label>Comparison<select id="comparison-to">${options(to)}</select></label></div></div>${!result.available?`<p class="fine-print">${esc(result.reason)}</p>`:`<div class="comparison-summary"><strong>${result.delta_cents>=0?'+':'−'}${money(Math.abs(result.delta_cents)/100)}</strong><span>change in recorded allocations</span>${result.partial?chip('Partial period · no trend percentage','amber'):chip(result.percent==null?'Zero baseline':`${result.percent>=0?'+':''}${number(result.percent,1)}% versus baseline`,'blue')}</div><div class="table-scroll"><table class="data-table"><thead><tr><th>Cost component</th><th>${esc(from)}</th><th>${esc(to)}</th><th>Contribution to change</th></tr></thead><tbody>${result.components.map(r=>`<tr><td>${esc(r.label)}</td><td class="number">${money(r.earlier_cents/100)}</td><td class="number">${money(r.later_cents/100)}</td><td class="number">${r.delta_cents>0?'+':''}${money(r.delta_cents/100)}</td></tr>`).join('')}</tbody><tfoot><tr><th>Total</th><th class="number">${money(result.earlier_cents/100)}</th><th class="number">${money(result.later_cents/100)}</th><th class="number">${result.delta_cents>0?'+':''}${money(result.delta_cents/100)}</th></tr></tfoot></table></div><p class="fine-print mt-20">${esc(result.basis)}. Components reconcile to the dollar change. This explains recorded cost composition, not causal productivity or payment. Consolidated charges may relate to an earlier service period.${result.partial?' At least one period is incomplete; totals are shown without extrapolation.':''}</p>${source?`<button class="source-link" data-source="${esc(source)}">${icon('document')}Inspect the underlying allocation source</button>`:''}`}</section>`;
}

export function executiveBrief(snapshot,project='portfolio'){
 const population=(snapshot.findings||[]).filter(f=>project==='portfolio'||(f.applicable_project_ids||[]).includes(project));
 const selected=[];
 for(const [kind,label] of [['source_conflict','Requires reconciliation'],['observation','Changes our understanding'],['validated','Supported explanation'],['evidence_gap','Evidence still needed']]){
  const candidate=population.filter(f=>f.classification===kind).sort((a,b)=>({high:0,medium:1,low:2}[a.priority]??3)-({high:0,medium:1,low:2}[b.priority]??3))[0];
  if(candidate)selected.push({finding:candidate,label});
 }
 return `<section class="executive-assessment" aria-label="Executive assessment"><div class="assessment-header"><div><span class="eyebrow">EXECUTIVE ASSESSMENT</span><h2>The conclusions behind the numbers</h2><p>Reviewed ${esc(date(snapshot.meta.as_of))} · transactions through ${esc(date(snapshot.meta.period_end))}</p></div><a class="btn secondary" href="#exceptions">Review exceptions ${icon('arrow')}</a></div>${selected.length?`<div class="assessment-rows">${selected.map(({finding:f,label})=>`<button class="assessment-row" data-finding="${esc(f.id)}"><span class="assessment-label ${esc(f.classification)}">${esc(label)}</span><span class="assessment-narrative"><strong>${esc(f.title)}</strong><span>${esc(f.summary)}</span>${project!=='portfolio'&&String(f.project||'').toLowerCase()==='portfolio'?'<small class="assessment-scope">Portfolio case · referenced amount is not recalculated for this project.</small>':''}</span><span class="assessment-proof">${number(f.evidence?.length||0)} references ${icon('arrow')}</span></button>`).join('')}</div>`:`<p class="fine-print">No reviewed finding applies to this scope. New uploaded documents are evaluated separately in the exception workspace.</p>`}<div class="assessment-footnote">Reviewed finding amounts describe different populations and may overlap. They are not a combined savings estimate. New upload results remain provisional.</div></section>`;
}

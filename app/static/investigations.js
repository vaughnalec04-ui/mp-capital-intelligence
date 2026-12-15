import {esc,money,date,icon,chip,api,showDrawer,empty} from './ui.js';

export function createInvestigations({getSnapshot,openSource,openFinding,proposeAction}){
 let request=0,lastInvoice=null;
 const source=(id,locator,label)=>`<button class="source-link" data-investigation-source="${esc(id)}" data-locator="${esc(locator||'')}">${icon('document')}${esc(label||id)}</button>`;
 function attach(){
  document.querySelector('#investigation-content')?.addEventListener('click',event=>{
   const target=event.target.closest('button');if(!target)return;
   if(target.dataset.investigationSource)openSource(target.dataset.investigationSource,target.dataset.locator||'');
   else if(target.dataset.investigationFinding)openFinding(target.dataset.investigationFinding);
   else if(target.hasAttribute('data-investigation-action')&&lastInvoice)proposeAction({invoice_id:lastInvoice.id,source_id:lastInvoice.source_id,project:lastInvoice.project});
  });
 }
 async function open(identifier){
  const token=++request;
  showDrawer(`<header class="drawer-header"><span class="eyebrow">INVOICE INVESTIGATION</span><button class="icon-button" data-close-drawer aria-label="Close investigation">${icon('close')}</button></header><div class="drawer-body" id="investigation-content"><h2 id="drawer-title">Connecting the evidence</h2><span class="loader"></span></div>`);
  try{
   const result=await api('/api/investigations/invoice/'+encodeURIComponent(identifier));
   const container=document.querySelector('#investigation-content');if(token!==request||!container)return;
   lastInvoice=result.invoice;
   container.innerHTML=`<h2 id="drawer-title" class="drawer-title">Invoice ${esc(result.invoice.invoice_number)}</h2><p class="drawer-summary">${esc(result.relationship_basis)}</p><div class="investigation-actions"><button class="btn primary" data-investigation-action>${icon('flag')}Record a proposed action</button>${chip('Payment status unavailable','gray')}</div><section class="drawer-section"><h3>Related invoice records</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>Source / issue date</th><th>Scope / version</th><th>Signed amount</th></tr></thead><tbody>${result.members.map(i=>`<tr><td>${source(i.source_id,i.evidence?.[0]?.locator,i.source_id)}<small class="block-note">${esc(date(i.date))}</small></td><td>${esc(i.project_name||i.project)}<small class="block-note">${esc(i.billing_scope||i.service_period||'Scope not recorded')}</small>${chip(i.credit?'Credit':i.selected===false?'Earlier candidate':i.revision?'Revision':'Selected candidate',i.selected===false?'gray':'blue')}</td><td class="number">${money(i.amount)}<small class="block-note">${esc(i.version_note||'Selection remains provisional.')}</small></td></tr>`).join('')}</tbody></table></div><p class="fine-print">Records remain separate. A common identifier does not prove that the amounts represent a single obligation or a duplicate payment.</p></section><section class="drawer-section"><h3>Reviewed issues connected to these sources</h3>${result.findings.length?result.findings.map(f=>`<button class="related-finding" data-investigation-finding="${esc(f.id)}"><span>${esc(f.id)}</span><strong>${esc(f.title)}</strong>${icon('arrow')}</button>`).join(''):empty('No linked reviewed finding','This does not establish that the invoice is approved or exception-free.')}</section><section class="drawer-section"><h3>Supporting evidence across the collection</h3>${result.related_documents.length?result.related_documents.map(d=>`<div class="evidence-card"><strong>${esc(d.filename)}</strong><p class="fine-print">${esc(d.relationship)}</p>${d.locators.map(loc=>source(d.source_id,loc,`${d.source_id} · ${loc||'Source'}`)).join('')}</div>`).join(''):'<p class="fine-print">No additional source relationship was recorded in the reviewed findings.</p>'}</section><section class="drawer-section"><h3>Interpretation limits</h3><ul>${result.limits.map(l=>`<li>${esc(l)}</li>`).join('')}</ul></section>`;
   attach();
  }catch(error){const el=document.querySelector('#investigation-content');if(token===request&&el)el.innerHTML=`<h2 id="drawer-title">Investigation unavailable</h2>${empty('Could not load this invoice',error.message)}`;}
 }
 return {open,cancel:()=>{request++}};
}

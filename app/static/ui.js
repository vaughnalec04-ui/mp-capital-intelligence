export const $=(selector,root=document)=>root.querySelector(selector);
export const $$=(selector,root=document)=>[...root.querySelectorAll(selector)];
export const esc=(value)=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const money=(v,compact=false)=>v==null?'—':new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',notation:compact?'compact':'standard',minimumFractionDigits:compact?2:2,maximumFractionDigits:2}).format(Number(v));
export const number=(v,digits=0)=>v==null?'—':new Intl.NumberFormat('en-US',{maximumFractionDigits:digits}).format(Number(v));
export const percent=(v,digits=1)=>Number.isFinite(v)?`${(v*100).toFixed(digits)}%`:'—';
export const date=(s,short=false)=>{if(!s)return 'Date not supplied';const d=new Date(String(s).slice(0,10)+'T12:00:00');return Number.isNaN(d.getTime())?String(s):new Intl.DateTimeFormat('en-US',{month:short?'short':'long',day:'numeric',...(short?{}:{year:'numeric'})}).format(d)};
export const compact=(v)=>new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1}).format(v||0);
export const slug=(v)=>String(v??'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
export const safeUrl=(v)=>{try{const u=new URL(v);return ['https:','http:'].includes(u.protocol)?u.href:'#'}catch{return '#'}};
export const colors=['#427af4','#44bccb','#947fe8','#f3ad4c','#9fc4e4','#7bc5ad'];
const paths={
 overview:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
 radar:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 3v9l6 6"/><circle cx="8" cy="15" r="1"/>',
 chart:'<path d="M4 3v17h17M8 15V9m5 6V5m5 10v-4"/>',
 people:'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0112 0v3M17 4a3 3 0 010 6m1 4a5 5 0 013 4v3"/>',
 globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a20 20 0 010 18 20 20 0 010-18"/>',
 layers:'<path d="m12 3 10 5-10 5L2 8l10-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
 document:'<path d="M14 2H5a1 1 0 00-1 1v18a1 1 0 001 1h14a1 1 0 001-1V8l-6-6Zm0 0v6h6M8 13h8M8 17h6"/>',
 book:'<path d="M4 4h6a3 3 0 012 1 3 3 0 012-1h6v16h-6a3 3 0 00-2 1 3 3 0 00-2-1H4V4Zm8 1v16"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
 arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',
 arrowUp:'<path d="M6 18 18 6M6 6h12v12"/>',
 chevron:'<path d="m9 5 7 7-7 7"/>',
 down:'<path d="m6 9 6 6 6-6"/>',
 external:'<path d="M14 3h7v7m0-7L10 14M10 3H4a1 1 0 00-1 1v16a1 1 0 001 1h16a1 1 0 001-1v-6"/>',
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 16v4a1 1 0 001 1h14a1 1 0 001-1v-4"/>',
 download:'<path d="M12 3v13m-5-5 5 5 5-5M4 17v3a1 1 0 001 1h14a1 1 0 001-1v-3"/>',
 close:'<path d="m6 6 12 12M6 18 18 6"/>',
 check:'<path d="m5 12 4 4L19 6"/>',
 warning:'<path d="m12 3 10 18H2L12 3Zm0 6v5m0 3v.1"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 pin:'<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1114 0Z"/><circle cx="12" cy="10" r="2.5"/>',
 filter:'<path d="M3 5h18l-7 8v6l-4 2v-8L3 5Z"/>',
 calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18"/>',
 link:'<path d="m10 13 4-4m-6 7-2 2a4 4 0 01-6-6l5-5a4 4 0 016 0m2 1 2-2a4 4 0 016 6l-5 5a4 4 0 01-6 0"/>',
 spark:'<path d="m12 3 2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4L12 3Z"/>',
 menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
 print:'<path d="M6 9V3h12v6M6 18H3V9h18v9h-3M6 14h12v8H6V14Z"/>',
 building:'<path d="M4 21V5l8-3v19M12 9h8v12M2 21h20M7 7v2m0 3v2m0 3v1m9-6h1m-1 4h1"/>',
 grid:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 3v18m6-18v18M3 15h18"/>',
 shield:'<path d="m12 2 9 4v6c0 5-9 10-9 10s-9-5-9-10V6l9-4Z"/><path d="m8 12 3 3 5-6"/>',
 eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
 refresh:'<path d="M20 7V2m0 5h-5M4 17v5m0-5h5M20 7A8 8 0 006 5m-2 12a8 8 0 0014 2"/>',
 pause:'<path d="M8 4v16M16 4v16"/>',
 folder:'<path d="M3 6h7l2 2h9v12H3V6Z"/>',
 target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
 dollar:'<path d="M12 2v20m5-16H9a4 4 0 000 8h6a4 4 0 010 8H6"/>',
 lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 018 0v4m-4 5v3"/>',
 fileSearch:'<path d="M13 2H4v20h16V9l-7-7Zm0 0v7h7"/><circle cx="10" cy="14" r="2.5"/><path d="m12 16 3 3"/>',
 route:'<circle cx="6" cy="5" r="2"/><circle cx="18" cy="19" r="2"/><path d="M6 7v7a4 4 0 004 4h6M18 17V10a4 4 0 00-4-4h-2"/>'
};
export const icon=(name,cls='')=>`<svg class="icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||paths.document}</svg>`;
export const classification={source_conflict:{label:'Source conflict',tone:'coral',icon:'layers'},evidence_gap:{label:'Evidence gap',tone:'amber',icon:'fileSearch'},observation:{label:'Analytical signal',tone:'blue',icon:'radar'},validated:{label:'Explained / consistent',tone:'green',icon:'check'}};
export function chip(text,tone='blue',symbol=''){return `<span class="chip ${tone}">${symbol?icon(symbol):''}${esc(text)}</span>`}
export function cardHeading(eyebrow,title,action=''){return `<div class="card-heading"><div>${eyebrow?`<span class="eyebrow">${esc(eyebrow)}</span>`:''}<h3>${esc(title)}</h3></div>${action}</div>`}
export function empty(title,body,symbol='search'){return `<div class="empty-state">${icon(symbol)}<h3>${esc(title)}</h3><p>${esc(body)}</p></div>`}
export async function api(path,options={}){const r=await fetch(path,options);if(!r.ok){let text;try{text=(await r.json()).detail}catch{text=r.statusText}throw new Error(typeof text==='string'?text:JSON.stringify(text))}return r.json()}
export function toast(message,tone='normal'){const el=$('#toast');el.innerHTML=icon(tone==='error'?'warning':'check')+`<span>${esc(message)}</span>`;el.className=`toast ${tone}`;el.hidden=false;clearTimeout(window.__toastTimer);window.__toastTimer=setTimeout(()=>el.hidden=true,4500)}
let priorFocus=null;
export function showDrawer(html){priorFocus=document.activeElement;$('#detail-drawer').innerHTML=html;$('#detail-drawer').hidden=false;$('#drawer-backdrop').hidden=false;document.body.classList.add('overlay-open');$('#detail-drawer').querySelector('button')?.focus()}
export function closeDrawer(){$('#detail-drawer').hidden=true;$('#drawer-backdrop').hidden=true;if($('#modal').hidden)document.body.classList.remove('overlay-open');priorFocus?.focus?.()}
export function showModal(html,wide=false){priorFocus=document.activeElement;$('#modal').innerHTML=html;$('#modal').className=`modal ${wide?'wide':''}`;$('#modal').hidden=false;$('#modal-backdrop').hidden=false;document.body.classList.add('overlay-open');setTimeout(()=>$('#modal').querySelector('input,button,select')?.focus(),50)}
export function closeModal(){$('#modal').hidden=true;$('#modal-backdrop').hidden=true;if($('#detail-drawer').hidden)document.body.classList.remove('overlay-open');priorFocus?.focus?.()}
export function installOverlayEvents(){document.addEventListener('click',e=>{if(e.target.closest('[data-close-drawer]')||e.target.id==='drawer-backdrop')closeDrawer();if(e.target.closest('[data-close-modal]')||e.target.id==='modal-backdrop')closeModal()});document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(!$('#modal').hidden)closeModal();else closeDrawer()}if(e.key==='Tab'){const dialog=!$('#modal').hidden?$('#modal'):!$('#detail-drawer').hidden?$('#detail-drawer'):null;if(!dialog)return;const nodes=$$('button:not([disabled]),a[href],input,select,textarea,[tabindex="0"]',dialog).filter(n=>n.offsetParent!==null);if(!nodes.length)return;const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}}})}
export function serializeCSV(headers,rows){const cell=v=>{if(typeof v==='number'&&Number.isFinite(v))return String(v);const s=String(v??'');return '"'+(/^[\t\r\n]|^\s*[=+\-@]/.test(s)?"'"+s:s).replaceAll('"','""')+'"'};return '\ufeff'+[headers,...rows].map(r=>r.map(cell).join(',')).join('\r\n')}
export function downloadCSV(filename,headers,rows){const blob=new Blob([serializeCSV(headers,rows)],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
export function sourceLocation(locator='',format=''){
 const params=new URLSearchParams();
 locator=String(locator);
 if(/^(?:Paragraph\s+\d+|Table\s+\d+\s*·\s*row\s+\d+)/i.test(locator)){
  params.set('locator',locator);return params;
 }
 const spreadsheet=/xlsx|csv/i.test(format);
 const page=spreadsheet?null:locator.match(/(?:^|[\s,;])(?:pp?\.?\s*|pages?\s+)(\d+)/i);
 const row=locator.match(/\b(?:rows?|lines?)\s*(\d+)/i)||locator.match(/!\$?[A-Z]+\$?(\d+)/);
 if(page)params.set('page',page[1]);
 if(row)params.set('row',row[1]);
 if(locator.includes('!'))params.set('sheet',locator.split('!')[0].replace(/^'|'$/g,''));
 else{const sheet=locator.match(/^(.+?)\s*·\s*rows?\s+\d+/i);if(sheet&&!/^(?:CSV|Text|Page)\b/i.test(sheet[1]))params.set('sheet',sheet[1].trim())}
 return params;
}

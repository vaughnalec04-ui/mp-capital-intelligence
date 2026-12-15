import {esc,number,money,compact,colors} from './ui.js';
const ns='http://www.w3.org/2000/svg';
export function sparkline(values,color='#84a8e8'){
 if(values.length<2)return '';
 const max=Math.max(...values),min=Math.min(...values),range=max-min||1;
 const pts=values.map((v,i)=>`${i/(values.length-1)*54},${20-(v-min)/range*17}`).join(' ');
 return `<svg class="kpi-spark" viewBox="0 0 54 22" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
export function monthlyChart(rows){
 if(!rows?.length)return '<p class="fine-print">No allocated costs in this scope.</p>';
 const W=720,H=236,left=44,right=8,top=14,bottom=33,cw=W-left-right,ch=H-top-bottom;
 const max=Math.max(...rows.map(r=>Number(r.total||0)),1),magnitude=10**Math.floor(Math.log10(max)),ceiling=Math.ceil(max/magnitude*2)/2*magnitude;
 const parts=[['labor','Recorded labor','#4880ef'],['greenville','Home-office labor','#98baf4'],['materials','Materials / equipment','#45b5c9'],['other','Other charges','#c1d4e7']];
 let svg=`<svg class="svg-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Allocated cost by month, stacked by analytical category">`;
 for(let i=0;i<=4;i++){const y=top+ch*i/4;svg+=`<line x1="${left}" x2="${W-right}" y1="${y}" y2="${y}" stroke="#edf2f8"/><text x="${left-10}" y="${y+3}" text-anchor="end">${esc('$'+compact(ceiling*(1-i/4)))}</text>`}
 const slot=cw/rows.length,bw=Math.min(slot*.52,50);
 rows.forEach((r,i)=>{const x=left+slot*i+(slot-bw)/2;let y=top+ch;for(const [key,label,color] of parts){const v=Number(r[key]||0),h=v/ceiling*ch;if(v>0){y-=h;svg+=`<rect x="${x}" y="${y}" width="${bw}" height="${h}" rx="2" fill="${color}"><title>${esc(r.month)} · ${esc(label)}: ${money(v)}</title></rect>`}}const label=new Date(r.month+'-15T12:00:00');const month=Number.isNaN(label.getTime())?r.month:label.toLocaleDateString('en-US',{month:'short'});svg+=`<text x="${x+bw/2}" y="${H-8}" text-anchor="middle">${esc(month)}</text>`});
 return svg+'</svg>'+`<div class="chart-legend">${parts.map(([,label,color])=>`<span class="legend-item"><span class="legend-dot" style="background:${color}"></span>${esc(label)}</span>`).join('')}</div>`;
}
export function donutChart(rows,total){
 const filtered=(rows||[]).filter(r=>r.value>0),sum=total||filtered.reduce((a,r)=>a+r.value,0);let cursor=0;
 const gradient=filtered.map((r,i)=>{const start=cursor;cursor+=r.value/(sum||1)*360;return `${r.color||colors[i%colors.length]} ${start}deg ${cursor}deg`}).join(',');
 return `<div class="donut-layout"><div class="donut" style="background:conic-gradient(${gradient||'#e6eef8 0deg 360deg'})" role="img" aria-label="Cost composition"><div class="donut-center"><strong>${money(sum,true)}</strong><small>recorded value</small></div></div><div class="donut-legend">${filtered.map((r,i)=>`<div class="donut-legend-row"><span class="legend-dot" style="background:${r.color||colors[i%colors.length]}"></span><span>${esc(r.name)}</span><strong>${money(r.value,true)}</strong></div>`).join('')}</div></div>`;
}
export function workforceChart(rows){
 if(!rows?.length)return '<p class="fine-print">No structured workforce records in this scope.</p>';
 const weekMs=7*24*60*60*1000;
 // UTC dates keep calendar-week spacing stable across daylight-saving changes.
 const observations=rows.map(r=>({...r,stamp:typeof r.week==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(r.week)?Date.parse(r.week+'T00:00:00Z'):NaN}));
 if(observations.some(r=>!Number.isFinite(r.stamp)||new Date(r.stamp).toISOString().slice(0,10)!==r.week))return '<p class="fine-print">The weekly chart is unavailable because an observation has an invalid week date.</p>';
 observations.sort((a,b)=>a.stamp-b.stamp);
 const first=observations[0].stamp,last=observations.at(-1).stamp;
 if(observations.some((r,i)=>(r.stamp-first)%weekMs!==0||(i>0&&r.stamp===observations[i-1].stamp)))return '<p class="fine-print">The weekly chart requires one observation per week, using a consistent week-start day.</p>';
 const weekCount=(last-first)/weekMs+1,missingWeeks=weekCount-observations.length;
 const W=790,H=250,left=45,right=34,top=20,bottom=36,cw=W-left-right,ch=H-top-bottom;
 const maxH=Math.max(...observations.map(r=>Number(r.hours||0)),1),ceiling=Math.ceil(maxH/1000)*1000||1000;
 const maxP=Math.max(...observations.map(r=>Number(r.people||0)),1),maxPeople=Math.ceil(maxP/50)*50||50;
 let svg=`<svg class="svg-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Labor hours and distinct active worker IDs by calendar week, with separate axes and gaps where observations are missing">`;
 for(let i=0;i<=4;i++){let y=top+ch*i/4;svg+=`<line x1="${left}" x2="${W-right}" y1="${y}" y2="${y}" stroke="#edf2f8"/><text x="${left-9}" y="${y+3}" text-anchor="end">${esc(compact(ceiling*(1-i/4)))}</text><text x="${W-right+9}" y="${y+3}" fill="#92b9c5">${number(maxPeople*(1-i/4))}</text>`}
 const slot=cw/weekCount,bw=Math.max(1,Math.min(slot*.55,24)),segments=[],points=[];
 let segment=[];
 observations.forEach((r,i)=>{
  const x=left+slot*((r.stamp-first)/weekMs+.5),h=Number(r.hours||0)/ceiling*ch,y=top+ch-h;
  svg+=`<rect x="${x-bw/2}" y="${y}" width="${bw}" height="${h}" rx="2" fill="#aac8f1"><title>Week of ${esc(r.week)}: ${number(r.hours,1)} hours, ${number(r.people)} worker IDs</title></rect>`;
  if(i>0&&r.stamp-observations[i-1].stamp!==weekMs){segments.push(segment);segment=[]}
  const point={x,y:top+ch-Number(r.people||0)/maxPeople*ch,week:r.week,people:r.people};
  segment.push(point);points.push(point);
 });
 segments.push(segment);
 for(const pts of segments){if(pts.length>1)svg+=`<polyline points="${pts.map(p=>`${p.x},${p.y}`).join(' ')}" fill="none" stroke="#42b6bd" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`}
 // An isolated observation remains visible without implying a connection across a gap.
 for(const p of points)svg+=`<circle cx="${p.x}" cy="${p.y}" r="2.5" fill="#42b6bd"><title>Week of ${esc(p.week)}: ${number(p.people)} distinct active worker IDs</title></circle>`;
 const labelEvery=Math.max(1,Math.ceil(weekCount/7));
 for(let i=0;i<weekCount;i++){if(i%labelEvery===0||i===weekCount-1){const label=new Date(first+i*weekMs).toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});svg+=`<text x="${left+slot*(i+.5)}" y="${H-9}" text-anchor="middle">${esc(label)}</text>`}}
 return svg+'</svg><div class="chart-legend"><span class="legend-item"><span class="legend-dot" style="background:#aac8f1"></span>Recorded hours · left axis</span><span class="legend-item"><span class="legend-dot" style="background:#42b6bd"></span>Distinct active worker IDs · right axis</span></div>'+(missingWeeks?'<p class="fine-print">Calendar spacing is preserved. Blank weeks have no supplied observations; the people line stops at each gap.</p>':'');
}
export function bars(rows,{label='name',value='value',format=money,subtitle=null,maxRows=8,color='#85afe9'}={}){const r=(rows||[]).slice(0,maxRows),max=Math.max(...r.map(x=>Number(x[value]||0)),1);return `<div class="bar-list">${r.map((x,i)=>`<div><div class="bar-row-top"><span>${esc(x[label])}</span><strong>${format(x[value],true)}</strong></div><div class="bar-track"><div class="bar-fill" style="width:${Math.max(0,Number(x[value]||0)/max*100)}%;background:${x.color||color}"></div></div>${subtitle?`<div class="bar-row-sub">${esc(subtitle(x))}</div>`:''}</div>`).join('')}</div>`}
export function stateChart(rows,total){const c=['#75b9ad','#93b7e5','#bad3ed','#c9b7e6','#eacb96','#d6e1ec'];return `<div class="state-stack">${rows.map((r,i)=>`<span title="${esc(r.name||r.state)} ${money(r.value)}" style="width:${r.value/(total||1)*100}%;background:${c[i%c.length]}"></span>`).join('')}</div><div class="state-legend">${rows.map((r,i)=>`<div><span class="legend-item"><span class="legend-dot" style="background:${c[i%c.length]}"></span>${esc(r.name||r.state)}</span><strong>${money(r.value,true)}</strong></div>`).join('')}</div>`}

(() => {
'use strict';
const $ = id => document.getElementById(id);
const canvas = $('scene'), ctx = canvas.getContext('2d');
const query = new URLSearchParams(location.search);
const rate = query.get('rate')==='256' ? 256 : 8;
const requestedW = Number(query.get('load'));
const loadW = [4,24,72].includes(requestedW) ? requestedW : 24;
const baseline = query.get('baseline')==='1';
function runUrl(watts,hz) {
  const params = new URLSearchParams();
  if(watts!==24)params.set('load',watts);
  if(hz!==8)params.set('rate',hz);
  if(baseline)params.set('baseline','1');
  const search=params.toString();
  return search?'/?'+search:'/';
}
for(const link of $('loads').querySelectorAll('a')) {
  const watts=Number(link.dataset.load);
  link.href=runUrl(watts,rate);
  if(watts===loadW)link.setAttribute('aria-current','page');
}
$('rate').textContent=rate+' Hz per cell';
$('compare').textContent='Compare '+(rate===8?256:8)+' Hz ↗';
$('compare').href=runUrl(loadW,rate===8?256:8);
const palette = {bubble:'#279bff',arrow:'#ff897f',gain:'#61e9c4',loss:'#ffa868',energy:'#ffe08c'};
const fmt = (v,n=2) => Number.isFinite(v) ? v.toFixed(n) : '—';
function energy(j) {
  if (!j) return '0 J';
  const [scale,unit] = Math.abs(j)<1e-6 ? [1e9,'nJ'] : Math.abs(j)<1e-3 ? [1e6,'µJ']
    : Math.abs(j)<1 ? [1e3,'mJ'] : [1,'J'];
  return fmt(j*scale,3)+' '+unit;
}
const elapsed = t => t>=86400 ? fmt(t/86400,3)+' d' : t>=3600 ? fmt(t/3600,3)+' h'
  : t>=60 ? fmt(t/60,2)+' min' : fmt(t,1)+' s';
const micro = w => Math.abs(w)>=1e-3 ? fmt(w*1e3,3)+' mW' : fmt(w*1e6)+' µW';
const milli = w => fmt(w*1e3,4)+' mW';
let visualClockMs=0, lastFrameMs=null, state=null, session=null;
let polling=false, optimizing=false, changingRun=false;
let angle=.18, tilt=.28, zoom=1, drag=false, startedX=0, startedAngle=0;
let hit=[], selected='CELL1', phase='', size=1;

// Representative interfaces on bank 1. All links open the actual pin map.
// The full fanout, controls, returns and decouplers are in the wiring explorer.
const nodes=[
  ['J1','DC source','42.72 V',[-5.24,-.15,0],'gain',s=>fmt(s.source_W,6)+' W at the DC terminals'],
  ['MON1','Feed monitor','MON',[-5.24,-1.9,1],'loss',s=>s.distribution
    ? micro(s.distribution.bias_W)+' monitor and TVS bias · '+milli(s.distribution.common_W)+' shared path loss'
    : milli(s.current_converter_loss_W)+' lost in distribution and monitoring'],
  ['FAN1','Source star · FAN1','FAN1',[-3.3,-1.9,1],'loss',s=>s.distribution
    ? s.distribution.pairs+' copper pairs · '+fmt(s.distribution.lane_A,4)+' A each · '+micro(s.distribution.parallel_W)+' total copper loss'
    : 'Source junction for the parallel feed'],
  ['HUB1','Load star · HUB1','HUB1',[-.85,-1.9,1],'gain',s=>s.distribution
    ? fmt(s.distribution.output_V,5)+' V at the bus · '+s.converter_output_W+' W shared by load and array'
    : 'Load junction for the parallel feed'],
  ['LOAD1','Main load','LOAD',[.92,-1.9,1],'gain',s=>fmt(s.main_load_W,6)+' W delivered directly'],
  ['MCU1','Supervisor','MCU',[-5,1.55,-1],'loss',s=>s.microcomponent_power_budget.bank_count+' independent controllers · '+s.microcomponent_power_budget.cells_per_bank+' cells each'],
  ['DRV1','Pulse driver','DRIVE',[-2.75,1.55,-1],'loss',s=>energy(s.event_budget.input_J)+' per event · '+energy(s.bubble.plasma_source_j)+' thermal source input'],
  ['CELL1','Bubble chamber','CELL',[0,1.55,-1],'bubble',s=>fmt(s.bubble.equilibrium_radius_um,1)+' µm equilibrium · '+fmt(s.compression_depth_pct)+'% contraction · '+fmt(s.bubble.wall_mach_max,4)+' peak Mach'],
  ['WALL1','Wall pickup','WALL',[2.7,2.35,-1],'gain',s=>energy(s.bubble.wall_receiver_j_per_event)+' rectified from '+energy(s.bubble.wall_work_extracted_j_per_event)+' of mechanical work'],
  ['RX1','Acoustic shell','SHELL',[2.7,.65,-1],'gain',s=>s.receiver_tile_count+' tiles · '+energy(s.bubble.acoustic_receiver_j_per_event)+' rectified per cell event'],
  ['BR1','Dual rectifier','RECT',[5,2.5,-1],'gain',s=>energy(s.bubble.receiver_j_per_event)+' per event · '+micro(s.receiver_raw_W)+' across all cells'],
  ['COL1','Bank collector','COLLECT',[5,.97,-1],'gain',s=>micro(s.receiver_raw_W/s.microcomponent_power_budget.bank_count)+' from '+s.microcomponent_power_budget.cells_per_bank+' rectifiers in bank 1'],
  ['OR1','Combiner','POOL',[2.7,-.64,0],'gain',s=>s.microcomponent_power_budget.bank_count+' collectors · '+micro(s.receiver_raw_W)+' rectified before input losses'],
  ['PM1','Shared PMIC','PMIC',[5,-.43,0],'gain',s=>micro(s.startup.input_after_esr_W_pooled)+' pooled after ESR · '+micro(s.startup.minimum_input_W_pooled)+' startup minimum'],
  ['PATH1','Storage path','PATH',[5,-1.9,1],'gain',s=>fmt(s.buffer_voltage_V,3)+' V buffer · '+micro(s.current_storage_or_aux_delivery_W)+' to storage or auxiliary load'],
  ['BT1','Battery','STORE',[2.7,-1.9,1],'gain',s=>energy(s.battery_delta_J)+' added · '+fmt(s.battery_soc_pct,5)+'% charged']
].map(([id,name,label,pos,type,describe])=>({id,name,label,pos,type,describe}));
const nMap=Object.fromEntries(nodes.map(n=>[n.id,n]));
const wires=[
  ['J1','MON1'],['MON1','FAN1'],['FAN1','HUB1','pairs'],
  ['HUB1','LOAD1'],['HUB1','DRV1'],['HUB1','MCU1'],
  ['MCU1','DRV1','signal'],['DRV1','CELL1'],['CELL1','WALL1','mechanical'],
  ['CELL1','RX1','mechanical'],['WALL1','BR1'],['RX1','BR1'],['BR1','COL1'],
  ['COL1','OR1'],['OR1','PM1'],
  ['PM1','PATH1'],['PATH1','BT1']
];
for (const n of nodes) $('probeTitle').add(new Option(n.name,n.id));
$('probeTitle').onchange=e=>inspect(e.target.value);
function inspect(id) {
  selected=id;
  $('probeTitle').value=id;
  $('probeLink').href='/wiring#ref='+id;
  $('probeValue').textContent=state ? nMap[id].describe(state) : '';
}
function notice(message,ok=true) {
  $('healthText').textContent=message;
  $('health').className='health '+(ok?'ready':'fail');
}
function fit(c) {
  const w=c.clientWidth,h=c.clientHeight,dpr=Math.min(2,devicePixelRatio||1);
  const pxW=Math.round(w*dpr),pxH=Math.round(h*dpr);
  if(c.width!==pxW || c.height!==pxH) {
    c.width=pxW;c.height=pxH;
    c.getContext('2d').setTransform(dpr,0,0,dpr,0,0);
  }
  return {w,h};
}
let box={w:800,h:400};
function proj([x,y,z]) {
  const xx=x*Math.cos(angle)-z*Math.sin(angle),zz=x*Math.sin(angle)+z*Math.cos(angle);
  const yy=-y*Math.cos(tilt)+zz*Math.sin(tilt);
  const scale=Math.min(box.w/13,(box.h-45)/6.55)*zoom/(1+.025*zz);
  return {x:box.w*.5+xx*scale,y:box.h*.5+17+yy*scale,z:zz,scale};
}
function line(a,b,color,width=1.5,dashed=false) {
  ctx.save();ctx.strokeStyle=color;ctx.lineWidth=width;
  if(dashed)ctx.setLineDash([4,4]);
  ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();ctx.restore();
}
function text(t,x,y,color='#c1b2eb',font=11) {
  ctx.fillStyle=color;ctx.font='600 '+font+'px system-ui';ctx.textAlign='center';ctx.fillText(t,x,y);
}
function module(n,p) {
  const focus=selected===n.id;
  const color=focus?'#fff':palette[n.type];
  const compact=box.w<525;
  const width=Math.min(80,1.54*p.scale),height=width*.53;
  ctx.save();ctx.translate(p.x,p.y);
  ctx.fillStyle=n.type==='gain'?'#16423d':'#542f26';
  ctx.strokeStyle=color;ctx.lineWidth=focus?2:1.2;
  for (const offset of [5*size,0]) {
    ctx.beginPath();ctx.roundRect(-width/2,-height/2+offset,width,height,5*size);
    ctx.fill();ctx.stroke();
  }
  const showId=!compact && n.label!==n.id && height>=29;
  text(n.label,0,showId?-2:3,'#fff',Math.min(11,width/(n.label.length*.8)));
  if(showId)text(n.id,0,11,color,10);
  ctx.restore();
  return {...p,id:n.id,r:width*.53};
}
function eventMicros(){return (visualClockMs%8800)/8800*80;}
function drawActiveWaves(t){
 const wave=state?.bubble, arrivals=wave?.active_wave_arrival_times_s||[];
 if(!arrivals.length||!wave.active_wave_source_j)return;
 const emitter=proj(nMap.DRV1.pos),target=proj(nMap.CELL1.pos);
 const vx=target.x-emitter.x,vy=target.y-emitter.y,L=Math.hypot(vx,vy)||1;
 const ux=vx/L,uy=vy/L,nx=-uy,ny=ux;
 const eventS=eventMicros()*1e-6, travel=wave.active_wave_travel_time_s||.000001;
 for(let n=0;n<arrivals.length;n++){
   const arrival=arrivals[n],progress=(eventS-(arrival-travel))/travel;
   if(progress<0||progress>1)continue;
   const x=emitter.x+vx*progress,y=emitter.y+vy*progress;
   // Packet fronts are drawn at their predicted arrival times. They are not
   // numerical shock discontinuities, and there is no invented bubble glow.
   const half=18*size+(n%2)*4,fade=.35+.65*progress;
   ctx.save();ctx.strokeStyle=`rgba(255,220,78,${fade})`;ctx.lineWidth=(1.4+progress)*size;
   ctx.beginPath();ctx.moveTo(x-nx*half,y-ny*half);ctx.quadraticCurveTo(x+ux*5,y+uy*5,x+nx*half,y+ny*half);ctx.stroke();
   ctx.strokeStyle=`rgba(255,220,78,${.35*fade})`;ctx.lineWidth=1;
   for(let j=1;j<=2;j++){
     const px=x-ux*j*9*size,py=y-uy*j*9*size;
     ctx.beginPath();ctx.moveTo(px-nx*(half-3),py-ny*(half-3));ctx.lineTo(px+nx*(half-3),py+ny*(half-3));ctx.stroke();
   }
   ctx.restore();
 }
}
function drawCollectorShell(p){
 // Surrounding conformal array is deliberately schematic: it is drawn much smaller than its modeled 12 mm radius.
 const r=45*size;
 ctx.save();ctx.lineWidth=1.15*size;ctx.strokeStyle='rgba(56,219,141,0.71)';
 ctx.setLineDash([5*size,5*size]);
 for(const ratio of [1,.7]){ctx.beginPath();ctx.ellipse(p.x,p.y,r*ratio,r*.87,angle*.18,0,Math.PI*2);ctx.stroke();}
 ctx.setLineDash([]);ctx.beginPath();ctx.ellipse(p.x,p.y,r,r*.22,angle*.18,0,Math.PI*2);ctx.stroke();
 for(let i=0;i<12;i++){
  const a=2*Math.PI*i/12;
  const x=p.x+r*Math.cos(a),y=p.y+r*.87*Math.sin(a);
  ctx.fillStyle=palette.gain;ctx.beginPath();ctx.arc(x,y,2*size,0,Math.PI*2);ctx.fill();
 }
 ctx.restore();
}
function drawBubble(p,t){
 drawCollectorShell(p);const tr=state?.event_trajectory||[],equil=state?.bubble?.equilibrium_radius_um||96.586;
 const micros=eventMicros();
 let radius=equil,pressure=0,plasmaPressure=0;
 if(tr.length){const tt=micros*1e-6;let lo=0,hi=tr.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(tr[mid].time_s<tt)lo=mid+1;else hi=mid;}const b=tr[lo],a=tr[Math.max(0,lo-1)],alpha=b.time_s>a.time_s?(tt-a.time_s)/(b.time_s-a.time_s):0;radius=a.radius_um+(b.radius_um-a.radius_um)*alpha;pressure=a.pressure_pa+(b.pressure_pa-a.pressure_pa)*alpha;plasmaPressure=(a.plasma_pressure_pa||0)+((b.plasma_pressure_pa||0)-(a.plasma_pressure_pa||0))*alpha;}
 if(state) {
   const bubble=state.bubble;
   phase=micros<1.5 && bubble.plasma_source_j>0?'Thermal injection'
     :micros<bubble.maximum_radius_time_s*1e6?'Expansion'
     :micros<bubble.minimum_radius_time_s*1e6?'Forced compression':'Damped oscillation';
 }
 $('phase').textContent=state?phase:'Preparing event';
 const r=22*size*radius/equil;
 ctx.save();ctx.fillStyle='#14355d';ctx.strokeStyle=selected==='CELL1'?'#91d2ff':palette.bubble;ctx.lineWidth=2;ctx.beginPath();ctx.ellipse(p.x,p.y,r,r*.90,angle*.16,0,Math.PI*2);ctx.fill();ctx.stroke();
 // Restrained facets show the modeled internal-pressure deformation, never an energy glow.
 ctx.strokeStyle='#3995e6';ctx.lineWidth=.7;ctx.beginPath();ctx.ellipse(p.x,p.y,r*.6,r*.9,angle*.16,0,Math.PI*2);ctx.stroke();
 ctx.beginPath();ctx.ellipse(p.x,p.y,r,r*.3,angle*.16,0,Math.PI*2);ctx.stroke();
 if(plasmaPressure>3000){ctx.save();ctx.strokeStyle='#70bfff';ctx.lineWidth=1.1;
  const fraction=Math.min(1,plasmaPressure/1.5e5);for(let i=0;i<6;i++){const a=i*Math.PI/3+0.18;const rr=r*(.22+.23*fraction);ctx.beginPath();ctx.moveTo(p.x+Math.cos(a)*rr*.5,p.y+Math.sin(a)*rr*.5);ctx.lineTo(p.x+Math.cos(a)*rr,p.y+Math.sin(a)*rr);ctx.stroke();}ctx.restore();}
 if(pressure>4000){ctx.strokeStyle=palette.arrow;ctx.lineWidth=1.75;
  for(const a of [-Math.PI/2,Math.PI/2,0,Math.PI]){const x=p.x+Math.cos(a)*(r+25*size),y=p.y+Math.sin(a)*(r+25*size);const xx=p.x+Math.cos(a)*(r+7*size),yy=p.y+Math.sin(a)*(r+7*size);ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(xx,yy);ctx.stroke();const ux=(xx-x)/Math.hypot(xx-x,yy-y),uy=(yy-y)/Math.hypot(xx-x,yy-y);ctx.beginPath();ctx.moveTo(xx,yy);ctx.lineTo(xx-ux*7-uy*4,yy-uy*7+ux*4);ctx.moveTo(xx,yy);ctx.lineTo(xx-ux*7+uy*4,yy-uy*7-ux*4);ctx.stroke();}}
 // Near-wall green taps depict a passive mechanical damping receiver;
 // actual back-reaction is accounted for in the pressure/velocity ODE.
 if ((state?.bubble?.wall_work_extracted_j_per_event||0)>0){
  ctx.save();ctx.strokeStyle='rgba(56,219,141,.83)';ctx.lineWidth=1.1*size;
  for(let k=0;k<8;k++){const a=2*Math.PI*k/8;
   ctx.beginPath();ctx.arc(p.x+Math.cos(a)*(r+4*size),p.y+Math.sin(a)*(r*.9+4*size),2.1*size,0,Math.PI*2);ctx.stroke();}
  ctx.restore();
 }
 ctx.restore();if(box.w>520)text('CELL1',p.x,p.y-48*size,'#8dcaff',10);return {x:p.x,y:p.y,r:r+14,id:'CELL1'};
}
function drawPairs(start,end) {
  const count=state?.distribution?.pairs ?? 8;
  const dx=end.x-start.x, dy=end.y-start.y;
  const pitch=Math.min(1.6,start.scale*.029);
  ctx.save();
  ctx.translate(start.x,start.y);
  ctx.rotate(Math.atan2(dy,dx));
  const length=Math.hypot(dx,dy);
  // Return current travels back to FAN1. Both directions share the same
  // through current and are part of a single power feed.
  for(const dir of [1,-1]) {
    const color=dir===1?'#ffc579':'#87c1ff';
    ctx.strokeStyle=color;
    ctx.lineWidth=pitch*.62;
    ctx.beginPath();
    for(let i=1;i<=count;i++) {
      const y=-dir*pitch*(i+.25);
      ctx.moveTo(0,y);ctx.lineTo(length,y);
    }
    ctx.stroke();
    if(state) {
      const u=visualClockMs/2100%1;
      const x=(dir===1?u:1-u)*length;
      const y=-dir*pitch*(count+1)/2;
      ctx.strokeStyle='#fff';ctx.lineWidth=1.5*size;
      ctx.beginPath();ctx.moveTo(x-dir*4*size,y-3*size);ctx.lineTo(x,y);
      ctx.lineTo(x-dir*4*size,y+3*size);ctx.stroke();
    }
  }
  ctx.restore();
  if (box.w>525 && Math.abs(dx)>100) text(count+' pairs',(start.x+end.x)/2,(start.y+end.y)/2+pitch*count+17,'#c6d5e5',10);
}
function transfers() {
  for(const [a,b,kind] of wires) {
    const start=proj(nMap[a].pos),end=proj(nMap[b].pos),x=end.x-start.x,y=end.y-start.y;
    if(kind==='pairs') {
      drawPairs(start,end);
      continue;
    }
    const flowing=state && (a!=='PM1'||state.current_managed_recovery_W>0)
      && (a!=='PATH1'||(!state.battery_full&&state.current_storage_or_aux_delivery_W>0));
    const c=kind==='signal'?'#ba9cf1':kind==='mechanical'?'#80bcff':nMap[b].type==='gain'?'#61e9c4':'#ffc579';
    line(start,end,c+'99',1.6,!!kind);
    if (!flowing) continue;
    const u=visualClockMs/2100%1;
    ctx.fillStyle=c;ctx.beginPath();ctx.arc(start.x+u*x,start.y+u*y,2.6*size,0,2*Math.PI);ctx.fill();
    ctx.save();ctx.translate(start.x+.56*x,start.y+.56*y);ctx.rotate(Math.atan2(y,x));
    ctx.strokeStyle=c;ctx.lineWidth=2;ctx.beginPath();
    ctx.moveTo(-5*size,-4*size);ctx.lineTo(0,0);ctx.lineTo(-5*size,4*size);ctx.stroke();ctx.restore();
  }
}
function trace() {
  if(!state)return;
  const c=$('trace'),g=c.getContext('2d'),{w,h}=fit(c);
  g.clearRect(0,0,w,h);
  const lower=Math.floor((state.bubble.min_radius_um-2)/10)*10;
  const upper=Math.ceil((state.bubble.max_radius_um+2)/10)*10;
  const right=w-18, bottom=h-23, X=t=>28+(right-28)*t/80, Y=r=>bottom-(r-lower)/(upper-lower)*(bottom-9);
  g.font='10px ui-monospace,monospace';g.fillStyle='#a1b4c7';g.textAlign='right';
  for(const level of [lower,(lower+upper)/2,upper]) {
    g.fillText(level,22,Y(level)+3);g.strokeStyle='#304051';
    g.beginPath();g.moveTo(28,Y(level));g.lineTo(right,Y(level));g.stroke();
  }
  g.textAlign='center';
  for(const time of [0,20,40,60,80])g.fillText(time,X(time),h-6);
  const eq=Y(state.bubble.equilibrium_radius_um);
  g.strokeStyle='#a1b4c7';g.setLineDash([4,6]);g.beginPath();g.moveTo(28,eq);g.lineTo(right,eq);g.stroke();g.setLineDash([]);
  g.save();g.beginPath();g.rect(28,0,right-28,bottom);g.clip();
  g.beginPath();
  for(const sample of state.event_trajectory) {
    const t=sample.time_s*1e6;
    g.lineTo(X(t),Y(sample.radius_um));
    if(t>=80)break;
  }
  g.strokeStyle='#74c5ff';g.lineWidth=2;g.stroke();g.lineTo(right,bottom);g.lineTo(28,bottom);g.closePath();
  const fade=g.createLinearGradient(0,0,0,bottom);
  fade.addColorStop(0,'#409eff4b');fade.addColorStop(1,'#409eff02');
  g.fillStyle=fade;g.fill();g.restore();
  const x=X(eventMicros());
  g.beginPath();g.moveTo(x,2);g.lineTo(x,bottom);g.strokeStyle='#ffdf8e';g.stroke();
}

// Independent first-expansion study. Only precomputed SI data enters this
// view. Selecting a trial never starts, modifies or credits a live run.
async function expansionStudy() {
  const chart=$('expansionChart'),trace=$('expansionTrace');
  const select=$('expansionCase'), slider=$('expansionEnergy');
  const response=await fetch('/assets/expansion.json');
  if(!response.ok)throw Error('HTTP '+response.status);
  const {initial_m,capillary_m,studies,default_index}=await response.json();
  const all=studies.flatMap(s=>s.points);
  const colors=['#87c1ff','#61e7be'],warning='#ffae87';
  const sig=x=>Number(x.toPrecision(4));
  const ratio=x=>x&&(Math.abs(x)<.001||Math.abs(x)>9999)?x.toExponential(2):String(sig(x));
  function si(x,unit,digits=4) {
    if(x===0)return '0 '+unit;
    const n=Math.max(-5,Math.min(2,Math.floor(Math.log10(Math.abs(x))/3+1e-10)));
    return Number((x/10**(3*n)).toPrecision(digits))+' '+['f','p','n','µ','m','','k','M'][n+5]+unit;
  }
  let energyMode=false,dragging=false,xAt;
  const study=()=>studies[select.selectedIndex];
  const current=()=>study().points[Number(slider.value)];
  for(const [i,s] of studies.entries())select.add(new Option(s.name,String(i)));
  function line(g,x,y,x2,y2,color) {
    g.strokeStyle=color;g.beginPath();g.moveTo(x,y);g.lineTo(x2,y2);g.stroke();
  }
  function marker(g,x,y,peak,color) {
    if(peak) {
      g.beginPath();g.arc(x,y,3,0,2*Math.PI);g.fillStyle=color;g.fill();
    } else {
      line(g,x-3,y-3,x+3,y+3,warning);
      line(g,x-3,y+3,x+3,y-3,warning);
    }
  }
  function sweep() {
    const g=chart.getContext('2d'),{w,h}=fit(chart);
    if(w<100)return;
    const left=66,right=w-26,top=12,bottom=h-26;
    const amount=p=>energyMode?p.stored_j:p.radius_m;
    const xs=all.map(p=>Math.log10(p.source_j));
    const ys=all.map(p=>Math.log10(amount(p)));
    if(!energyMode)ys.push(Math.log10(capillary_m));
    const x0=Math.min(...xs)-.05,x1=Math.max(...xs)+.05;
    const y0=Math.min(...ys)-.1,y1=Math.max(...ys)+.1;
    const X=x=>left+(Math.log10(x)-x0)*(right-left)/(x1-x0);
    const Y=y=>bottom-(Math.log10(y)-y0)*(bottom-top)/(y1-y0);
    xAt=p=>X(p.source_j);
    g.clearRect(0,0,w,h);
    g.font='11px ui-monospace,monospace';g.fillStyle='#a1b4c7';
    g.textAlign='right';
    const spacing=Math.max(1,Math.ceil((y1-y0)*22/(bottom-top)));
    for(let n=Math.floor(y0);n<=y1;n+=spacing) {
      for(const k of ((bottom-top)/(y1-y0)>58?[1,3]:[1])) {
        const v=k*10**n,y=Y(v);
        if(y<top||y>bottom)continue;
        line(g,left,y,right,y,'#304051');
        g.fillText(si(v,energyMode?'J':'m'),left-8,y+4);
      }
    }
    g.textAlign='center';
    const step=Math.max(1,Math.ceil((x1-x0)*56/(right-left)));
    for(let n=Math.ceil(x0);n<=x1;n+=step) {
      const v=10**n,x=X(v);
      line(g,x,top,x,bottom,'#273748');g.fillText(si(v,'J'),x,h-5);
    }
    if(!energyMode) {
      g.setLineDash([5,5]);line(g,left,Y(capillary_m),right,Y(capillary_m),'#ffdf8eb3');g.setLineDash([]);
    }
    const active=current(), x=xAt(active), y=Y(amount(active));
    line(g,x,top,x,bottom,'#c3aaff99');
    // Both pulse shapes use the same gravity and source grid. Never
    // connect a censored endpoint to the curve of solved maxima.
    for(const i of [select.selectedIndex^1,select.selectedIndex]) {
      const color=colors[i%2];
      g.save();g.globalAlpha=i===select.selectedIndex?1:.62;
      g.lineWidth=1.8;
      let prev;
      for(const p of studies[i].points) {
        const px=xAt(p),py=Y(amount(p));
        if(prev?.peak&&p.peak)line(g,xAt(prev),Y(amount(prev)),px,py,color);
        marker(g,px,py,p.peak,color);
        prev=p;
      }
      g.restore();
    }
    g.beginPath();g.arc(x,y,7,0,2*Math.PI);g.strokeStyle='#e7d8ff';g.lineWidth=2;g.stroke();g.lineWidth=1;
  }
  function drawTrajectory() {
    const g=trace.getContext('2d'),{w,h}=fit(trace),p=current();
    if(w<100)return;
    const left=66,right=w-31,top=13,bottom=h-24;
    const X=t=>left+(right-left)*t/p.time_s;
    const Y=r=>bottom-(bottom-top)*r/p.radius_m;
    const color=colors[select.selectedIndex%2];
    g.clearRect(0,0,w,h);g.font='11px ui-monospace,monospace';
    g.fillStyle='#a1b4c7';g.textAlign='right';
    for(const r of [0,p.radius_m/2,p.radius_m]) {
      line(g,left,Y(r),right,Y(r),'#304051');
      g.fillText(si(r,'m'),left-8,Y(r)+4);
    }
    g.textAlign='center';
    const count=w<460?2:4;
    for(let i=0;i<=count;i++) {
      const time=p.time_s*i/count;
      g.fillText(si(time,'s'),X(time),h-5);
    }
    g.setLineDash([4,4]);line(g,left,Y(initial_m),right,Y(initial_m),'#a1b4c7aa');g.setLineDash([]);
    g.beginPath();
    for(const [t,r] of p.trace)g.lineTo(X(t),Y(r));
    g.strokeStyle=color;g.lineWidth=2;g.stroke();
    g.lineTo(right,bottom);g.lineTo(left,bottom);g.closePath();
    const shade=g.createLinearGradient(0,top,0,bottom);
    shade.addColorStop(0,color+'40');shade.addColorStop(1,color+'05');
    g.fillStyle=shade;g.fill();
    marker(g,right,top,p.peak,color);g.lineWidth=1;
  }
  function draw() {sweep();drawTrajectory();}
  function show(index) {
    slider.value=index;
    const p=current(), source=si(p.source_j,'J',5);
    const beyond=p.radius_m+Math.abs(p.rise_m)>=.002, atLimit=p.array_w>=24;
    slider.setAttribute('aria-valuetext',source);
    $('expansionSource').textContent=source;
    $('expansionStatus').textContent=p.status;
    $('expansionStatus').classList.toggle('warning',p.status!=='First peak');
    $('expansionEnd').textContent=p.peak?'Peak radius':'Radius at stop';
    $('expansionRadius').textContent=si(p.radius_m,'m');
    $('expansionRadius').classList.toggle('warning',!p.peak);
    $('expansionVolume').textContent=sig(p.volume_ratio).toLocaleString('en-US')+'× initial volume after '+si(p.time_s,'s');
    $('expansionWindow').textContent=si(p.pulse_s,'s');
    $('expansionHeat').textContent=si(p.heat_j,'J');
    $('expansionStored').textContent=si(p.stored_j,'J');
    $('expansionMach').textContent=fmt(p.mach,4);
    $('expansionPower').textContent=si(p.array_w,'W');
    $('expansionPower').classList.toggle('warning',atLimit);
    // Same programmed pulse and repetition rate. The separate larger
    // chamber study below has its own solved inputs and geometry.
    const drive96=p.array_w*96/224;
    $('expansionPower96').textContent=si(drive96,'W');
    $('expansionPower96').classList.toggle('warning',drive96>=24);
    $('expansionFlags').textContent=[
      !p.peak?'Stopped before peak.':'',
      drive96>24?'Both drives exceed 24 W.':p.array_w>24?'The 224-cell drive exceeds 24 W.':
        atLimit?'The 224-cell drive uses all 24 W before controls.':'Both drives are below 24 W.',
      beyond?'The cavity reaches the 2 mm source position.':''
    ].filter(Boolean).join(' ');
    $('expansionFlags').classList.toggle('warning',atLimit||beyond||!p.peak);
    $('expansionBond').textContent=ratio(p.bond);
    $('expansionZeta').textContent=ratio(p.zeta);
    $('expansionRise').textContent=si(p.rise_m,'m');
    const regime=!study().gravity_m_s2?'Gravity is off.':sig(p.bond)>=1?
      'Gravity reaches the surface tension scale and can affect shape.':'Surface tension outweighs gravity at this radius.';
    $('expansionRegime').textContent=regime+' ζ compares the pressure change over one radius with ambient minus vapor pressure.';
    // Compare only equal source energies and completed turning points.
    const i=select.selectedIndex%2;
    const earth=studies[i].points[index],zero=studies[i+2].points[index];
    const change=Math.abs(earth.radius_m/zero.radius_m-1);
    $('expansionCompare').textContent=!earth.peak||!zero.peak?
      'A peak comparison needs both runs to reach a turning point.':change<1e-6?
      'Peak radii at 1 g and 0 g agree within 0.0001%.':
      'Peak radius differs by '+sig(change*100)+'% between 1 g and 0 g.';
    draw();
  }
  function setMode(energy) {
    energyMode=energy;
    $('expansionRadiusMode').setAttribute('aria-pressed',String(!energy));
    $('expansionEnergyMode').setAttribute('aria-pressed',String(energy));
    $('expansionBoLine').hidden=energy;
    const quantity=energy?'Cavity potential gain':'Radius';
    $('expansionQuantity').textContent=quantity+' vs. plasma input · log scales';
    chart.setAttribute('aria-label',quantity+' versus source energy on logarithmic axes. Crosses show where integration halted before peak.');
  }
  function reset() {
    select.selectedIndex=0;
    setMode(false);show(default_index);
  }
  function nearest(distance) {
    const points=study().points;
    show(points.reduce((best,p,i)=>distance(p)<distance(points[best])?i:best,0));
  }
  function pick(event) {
    const x=event.clientX-chart.getBoundingClientRect().left;
    nearest(p=>Math.abs(xAt(p)-x));
  }
  slider.max=String(studies[0].points.length-1);
  select.disabled=false;
  $('expansionSeed').textContent='Dashed seed radius · '+si(initial_m,'m');
  $('expansionBoLine').textContent='┄ Earth Bo = 1 · '+si(capillary_m,'m');
  $('expansionCapillary').title='Select the shaped pulse at 1 g closest to the capillary length';
  $('expansionLoading').hidden=true;
  $('expansionResults').hidden=false;
  reset();
  slider.addEventListener('input',()=>show(Number(slider.value)));
  select.addEventListener('change',()=>show(Number(slider.value)));
  $('expansionReset').addEventListener('click',reset);
  $('expansionRadiusMode').addEventListener('click',()=>{setMode(false);sweep();});
  $('expansionEnergyMode').addEventListener('click',()=>{setMode(true);sweep();});
  $('expansionLimit').addEventListener('click',()=>nearest(p=>Math.abs(p.array_w-24)));
  $('expansionCapillary').addEventListener('click',()=>{
    select.selectedIndex=1;
    nearest(p=>p.peak?Math.abs(p.bond-1):Infinity);
  });
  chart.addEventListener('pointerdown',event=>{dragging=true;chart.setPointerCapture(event.pointerId);pick(event);});
  chart.addEventListener('pointermove',event=>{if(dragging)pick(event);});
  chart.addEventListener('lostpointercapture',()=>{dragging=false;});
  new ResizeObserver(draw).observe(chart);
}
expansionStudy().catch(()=>{
  $('expansionResults').hidden=true;
  $('expansionLoading').hidden=false;
  $('expansionLoading').textContent='Expansion data unavailable. The live simulator runs independently.';
});

async function studyJSON(path) {
  const response=await fetch(path);
  if(!response.ok)throw Error('HTTP '+response.status);
  return response.json();
}

// The study card reads solved, independent ledgers. Its playback clock only
// selects an event in a sequence and never advances the live array session.
function pulseStudy() {
  const el=id=>$('study'+id);
  const set=(id,text)=>{el(id).textContent=text;};
  const duration=s=>s<.001?s*1e6+' µs':s<1?s*1000+' ms':s+' s';
  const shot=el('Shot'), play=el('Play'), more=el('More');
  const tabs={Single:['Case','Test case'],Train:['Hold','Hold'],Rack:['Window','Pulse window']};
  let mode='Single', timer=null, singles=[], components=0, trains=[], windows=[];

  function gauge(fraction) {
    // A negative return means additional tank drain. Keep the signed result
    // and draw zero recovered share on the physical 0–100% scale.
    $('pulseStudy').classList.toggle('under-half',fraction<=.5);
    set('Fraction',fmt(fraction*100)+'%');
    el('Fill').style.width=Math.max(0,100*fraction)+'%';
  }
  function playback() {
    const last=shot.value===shot.max;
    el('Step').disabled=last;
    play.setAttribute('aria-pressed',String(timer!==null));
    play.textContent=timer!==null?'Pause':last?'Replay':shot.value==='1'?'Start':'Resume';
  }
  function pause() {
    clearInterval(timer);
    timer=null;
    playback();
  }
  function show() {
    if(mode==='Rack') {
      const {trial,limit,power,design}=windows[el('Window').selectedIndex];
      const shotsPerSecond=power.cells*power.rate_per_cell_hz;
      gauge(limit.receiver_fraction_max);
      set('Plasma',energy(trial.first_peak.source_j));
      set('Drive',fmt(trial.drive_w_96)+' W');
      set('Ceiling',fmt(limit.receiver_ceiling_j*shotsPerSecond)+' W');
      set('Floor',fmt(limit.loss_floor_j*shotsPerSecond)+' W');
      set('Note',(design?'Rack design':'Alternate pulse')+' · '+power.rate_per_cell_hz+
        ' Hz per cell · Perfect capture assumed · Drive excludes controls and feed');
      return;
    }
    const train=mode==='Train';
    let event, note;
    if(train) {
      const run=trains[el('Hold').selectedIndex];
      shot.max=String(run.events.length);
      event=run.events[Number(shot.value)-1];
      set('Number',event.shot+' / '+shot.max);
      more.href='/return5?train='+el('Hold').selectedIndex+'&pulse='+shot.value+'#return5Sequence';
      note='No recharge · '+duration(run.reset_s)+' reset · Return ≤ loss from pulse '+run.first_missed_target;
      playback();
    } else {
      const index=el('Case').selectedIndex;
      event=singles[index];
      more.href=index<components ? '/return5?case='+index : '/return5?delay='+(index-components)+'#return5Delays';
      note='C1 → C2 → C1 · '+Number(fmt(event.initial_j*1e6,3))+' µJ initial · '+
        duration(event.hold_s)+' hold · C2 reset included';
    }
    gauge(event.fraction);
    set('Sent',energy(event.sent_j));
    set('Returned',energy(train?event.net_regained_j:event.returned_j));
    set('Lost',energy(event.loss_j));
    set('Tank',energy(train?event.remaining_j:event.final_j));
    set('Note','Isolated 5 V · '+note+(event.fraction<0?' · Extra tank drain':''));
  }
  function choose(next) {
    pause();
    mode=next;
    for(const [tab,[select]] of Object.entries(tabs)) {
      el(tab).setAttribute('aria-pressed',String(tab===mode));
      el(select).hidden=tab!==mode;
    }
    const rack=mode==='Rack', train=mode==='Train';
    el('Label').htmlFor=el(tabs[mode][0]).id;
    set('Label',tabs[mode][1]);
    set('Title',rack?'Expansion 96':'Return 5');
    set('Metric',rack?'Max. return / drive':train?'Net / sent':'Return / sent');
    set('ReturnLabel',train?'Net returned':'Returned');
    el('Playback').hidden=!train;
    el('Transfer').hidden=rack;
    el('Bounds').hidden=!rack;
    set('More',rack?'Rack study ↓':'Full simulator ↗');
    more.href=rack?'#rack96':'/return5';
    more.target=rack?'_self':'_blank';
    show();
  }
  for(const tab of Object.keys(tabs))el(tab).addEventListener('click',()=>choose(tab));
  more.addEventListener('click',()=>{
    if(mode==='Rack')$('chamberTrials').open=true;
    if(mode==='Train')pause();
  });
  el('Case').addEventListener('change',show);
  el('Hold').addEventListener('change',()=>{pause();shot.value='1';show();});
  shot.addEventListener('input',()=>{pause();show();});
  function step() {
    shot.stepUp();
    if(shot.value===shot.max)pause();
    show();
  }
  el('Step').addEventListener('click',()=>{pause();step();});
  play.addEventListener('click',()=>{
    if(timer!==null)return pause();
    if(shot.value===shot.max)shot.value='1';
    timer=setInterval(step,500);
    show();
  });

  studyJSON('/assets/return5.json').then(data=>{
    components=data.cases.length;
    singles=[...data.cases,...data.delay_sweep];
    singles.forEach((c,i)=>{
      const label=c.name===data.cases[0].name?c.name+' · '+duration(c.hold_s):c.name;
      el('Case').add(new Option(label,String(i)));
    });
    el('Single').disabled=el('Case').disabled=false;
    if(mode==='Single')show();
  }).catch(()=>{
    if(mode==='Single')set('Note','Return 5 cases unavailable. The array runs independently.');
  });
  studyJSON('/research/return5_sequence.json').then(data=>{
    trains=data.cases;
    trains.forEach((c,i)=>el('Hold').add(new Option(duration(c.hold_s)+' · '+c.events.length+' pulses',String(i))));
    el('Train').disabled=false;
  }).catch(()=>{el('Train').title='Pulse sequences unavailable';});

  // Each option and the corresponding chamber-table button share one
  // selection. The fixed hardware reference remains visible in the rack.
  return {
    addWindow(trial,limit,power,design,button) {
      const index=windows.length;
      windows.push({trial,limit,power,design,button});
      const text=fmt(trial.first_peak.pulse_s*1e6,3)+' µs'+(design?' · Design':'');
      el('Window').add(new Option(text,String(index)));
      button.addEventListener('click',()=>{
        el('Window').selectedIndex=index;
        if(mode==='Rack')show();
      });
    },
    ready() {
      el('Window').addEventListener('change',()=>windows[el('Window').selectedIndex].button.click());
      el('Rack').disabled=false;
    }
  };
}
const study=pulseStudy();

// These trials solve a fixed first peak in the larger rack. Changing the
// reference sweep above cannot alter the selected hardware design point.
async function rackStudy() {
  const [data,power]=await Promise.all(['/research/expansion_targets.json','/hardware/expansion96/power.json'].map(studyJSON));
  const bound=t=>power.receiver_bounds.find(b=>b.scale_m_s===t.scale_m_s);
  const ceiling=t=>fmt(100*bound(t).receiver_fraction_max,2)+'%';
  const selected=data.trials.find(t=>t.scale_m_s===data.selected_scale_m_s);
  const peak=selected.first_peak;
  $('rackCeiling').textContent=ceiling(selected);
  $('rackGeometry').textContent='Source at '+Number(fmt(data.source_distance_m*1000,3))+
    ' mm · Receiver at '+fmt(data.shell_radius_m*1000,3)+' mm';
  $('rackTarget').textContent='Shaped pulse · '+fmt(data.target_m*1000,3)+' mm peak at 1 g';
  $('rackSource').textContent=fmt(peak.source_j*1000,3)+' mJ';
  $('rackPulse').textContent=fmt(peak.pulse_s*1e6,3)+' µs';
  $('rackPower').textContent=fmt(selected.drive_w_96)+' W';
  const table=$('chamberTrials').querySelector('tbody');
  for(const trial of data.trials) {
    const row=table.insertRow();
    const point=trial.first_peak;
    const windowButton=document.createElement('button');
    windowButton.type='button';
    windowButton.textContent=fmt(point.pulse_s*1e6,3);
    windowButton.setAttribute('aria-label','Inspect '+windowButton.textContent+' µs pulse');
    row.insertCell().append(windowButton);
    study.addWindow(trial,bound(trial),power,trial===selected,windowButton);
    for(const text of [fmt(point.source_j*1000,3),fmt(point.mach,4),
                        fmt(trial.drive_w_96),fmt(trial.drive_w_224)])row.insertCell().textContent=text;
    windowButton.addEventListener('click',()=>{
      for(const other of table.rows) {
        const active=other===row;
        other.setAttribute('aria-current',String(active));
        other.querySelector('button').setAttribute('aria-pressed',String(active));
      }
      $('trialReading').textContent=[trial===selected?'Rack design':'Alternate pulse',
        'Recovery ceiling '+ceiling(trial),
        'Injected heat '+fmt(point.heat_j*1000,3)+' mJ',
        'Peak at '+fmt(point.time_s*1e6,1)+' µs',
        'Cavity gain '+fmt(point.stored_j*1000,3)+' mJ',
        'Center rise '+fmt(point.rise_m*1e9,1)+' nm'].join(' · ');
    });
  }
  table.rows[data.trials.indexOf(selected)].querySelector('button').click();
  $('chamberTrials').hidden=false;
  study.ready();
}
rackStudy().catch(()=>{
  $('rackTarget').textContent='Chamber trials unavailable';
  $('studyRack').title='Chamber trials unavailable';
});

// Probe profiles travel only with the initial or replacement operating point.
// The field is a view of the solved pulse and has no connection to the ledger.
const acousticView=(()=>{
  const map=$('fieldMap'), g=map.getContext('2d'), cursor=$('fieldCursor');
  const slider=$('fieldTime'), select=$('fieldRadius');
  let field, probe, plot, full=false, following=true, dragging=false;
  let at=0, duration=80, lastTime=-1;
  const pressureColor='#87c1ff', fluxColor='#c3aaff';
  const mm=r=>Number((r*1000).toFixed(3));
  const value=(v,unit)=> (v!==0&&Math.abs(v)<.001?v.toExponential(2):Number(v.toPrecision(4)))+' '+unit;
  const tick=v=>Math.abs(v)>=10000 ? v.toExponential(1) : Number(v.toPrecision(3));
  const lastTimeUs=p=>p.samples[p.samples.length-1][0]*1e6;
  function choose(p) {
    probe=p;
    select.value=String(p.radius_m);
    duration=full?lastTimeUs(p):80;
    slider.max=String(duration);
    at=Math.min(duration,at);
    $('fieldDelay').textContent=fmt(p.delay_s*1e6,3)+' µs';
    $('fieldPeak').textContent=value(p.peak_pa,'Pa');
    $('fieldPeakFlux').textContent=value(p.peak_intensity_w_m2,'W/m²');
    $('fieldInward').disabled=!p.samples.some(row=>row[3]<0);
    plot=null;
  }
  function load(data) {
    field=data;
    const active=field.probes.find(p=>String(p.radius_m)===select.value);
    select.replaceChildren();
    for(const p of field.probes) {
      const label=(p.radius_m===field.shell_m?'Shell · ':'')+mm(p.radius_m)+' mm';
      select.add(new Option(label,String(p.radius_m)));
    }
    choose(active||field.probes[field.probes.length-1]);
    $('fieldModel').textContent='Linear monopole in lossless water · '+field.c+' m/s · '+field.rho+' kg/m³';
    $('fieldEnergy').textContent=energy(field.radiation_j);
    const scale=tick(field.probes[0].peak_pa/1000);
    $('fieldMin').textContent='−'+scale;
    $('fieldMax').textContent='+'+scale+' kPa';
    $('fieldSpectrum').hidden=!field.spectrum;
    if(field.spectrum) {
      $('fieldFreq').textContent=value(field.spectrum.peak_hz/1000,'kHz');
      $('fieldF95').textContent=value(field.spectrum.f95_hz/1000,'kHz');
      $('fieldKa95').textContent='ka = '+fmt(field.spectrum.ka95,3);
    }
    $('acousticField').hidden=$('fieldLink').hidden=false;
  }
  function sample(t) {
    const rows=probe.samples;
    if(t<probe.delay_s)return [t,0,0,0,0];
    let lo=0,hi=rows.length-1;
    while(lo+1<hi) {
      const mid=(lo+hi)>>1;
      if(rows[mid][0]<=t)lo=mid;
      else hi=mid;
    }
    const a=rows[lo],b=rows[hi],u=(t-a[0])/(b[0]-a[0]);
    return a.map((v,i)=>v+(b[i]-v)*u);
  }
  // Reuse the inner probe's pressure at equal retarded time. In the
  // lossless monopole model p(r,t) = r0/r * p(r0,t-(r-r0)/c).
  function paintPressure(x,y,width,height,minR,maxR,dpr) {
    const ref=field.probes[0], rows=ref.samples, end=rows.length-1;
    const w=Math.round(width*dpr),h=Math.round(height*dpr);
    const image=g.createImageData(w,h), pixels=image.data;
    for(let j=0;j<h;j++) {
      const radius=maxR-(maxR-minR)*j/(h-1);
      const dt=(radius-minR)/field.c;
      let k=1;
      for(let i=0;i<w;i++) {
        const t=duration*1e-6*i/(w-1)-dt;
        if(t>rows[end][0])break;
        while(k<end&&rows[k][0]<t)k++;
        let p=0;
        if(t>=ref.delay_s) {
          const a=rows[k-1],b=rows[k];
          p=(a[1]+(b[1]-a[1])*(t-a[0])/(b[0]-a[0]))*minR/radius;
        }
        const z=Math.sqrt(Math.abs(p)/(ref.peak_pa||1)),offset=4*(j*w+i);
        pixels[offset]=24+z*(p<0?68:231);
        pixels[offset+1]=37+z*(p<0?146:115);
        pixels[offset+2]=52+z*(p<0?203:74);
        pixels[offset+3]=255;
      }
    }
    g.putImageData(image,Math.round(x*dpr),Math.round(y*dpr));
  }
  // Only the cursor moves between user actions. Rebuild the map and
  // traces on a new profile, probe, window or canvas size.
  function drawPlot() {
    const {w,h}=fit(map),dpr=Math.min(2,devicePixelRatio||1);
    const left=54, right=w-22, top=10, bottom=h-24, heat=Math.round(h*.32);
    const minR=field.probes[0].radius_m,maxR=field.shell_m;
    const X=t=>left+(right-left)*t/duration;
    const Y=r=>top+heat*(maxR-r)/(maxR-minR);
    const timeSteps=w<440?4:8;
    const rowHeight=(bottom-top-heat)/2;
    g.clearRect(0,0,w,h);
    paintPressure(left,top,right-left,heat,minR,maxR,dpr);
    g.font='11px ui-monospace,monospace';
    g.textAlign='right';
    for(const p of field.probes) {
      const y=Y(p.radius_m);
      g.fillStyle=p===probe?'#ffdf8e':'#a1b4c7';
      g.fillText(mm(p.radius_m),left-6,y+4);
      if(p===probe) {
        g.setLineDash([4,4]);g.strokeStyle='#ffdf8eaa';
        g.beginPath();g.moveTo(left,y);g.lineTo(right,y);g.stroke();g.setLineDash([]);
      }
    }
    for(let i=0;i<=timeSteps;i++) {
      const t=duration*i/timeSteps,x=X(t);
      g.fillStyle='#a1b4c7';g.textAlign='center';
      g.fillText(fmt(t,full&&i?1:0),x,h-5);
      g.strokeStyle='#97c5ff26';
      g.beginPath();g.moveTo(x,top);g.lineTo(x,top+heat);g.stroke();
    }
    function waveform(row,index,label,peak,color) {
      const base=top+heat+row*rowHeight, y0=base+32, y1=base+rowHeight;
      const Y=v=>(y0+y1)/2-(y1-y0)*.5*v/(peak||1);
      g.textAlign='left';g.fillStyle=color;g.fillText(label,left,base+22);
      g.textAlign='right';g.fillStyle='#a1b4c7';
      for(const v of [-peak,0,peak]) {
        const y=Y(v);
        g.fillText(tick(v),left-6,y+4);
        g.strokeStyle=v===0?'#52667d':'#304051';
        g.beginPath();g.moveTo(left,y);g.lineTo(right,y);g.stroke();
      }
      g.save();g.beginPath();g.rect(left,y0-1,right-left,y1-y0+2);g.clip();
      g.beginPath();g.moveTo(left,Y(0));g.lineTo(X(probe.delay_s*1e6),Y(0));
      for(const point of probe.samples) {
        g.lineTo(X(point[0]*1e6),Y(point[index]));
        if(point[0]*1e6>=duration)break;
      }
      g.strokeStyle=color;g.lineWidth=1.8;g.stroke();g.restore();
      return Y;
    }
    const pressureY=waveform(0,1,'Pressure · Pa',probe.peak_pa,pressureColor);
    const fluxY=waveform(1,3,'Signed local flux · W/m²',probe.peak_intensity_w_m2,fluxColor);
    cursor.style.top=top+'px';cursor.style.height=bottom-top+'px';
    cursor.style.setProperty('--heat',heat+'px');
    cursor.style.setProperty('--pressure',heat+rowHeight+'px');
    plot={w,h,dpr,left,right,top,heat,X,Y,pressureY,fluxY};
    lastTime=-1;
  }
  function updateCursor() {
    if(!field||map.clientWidth<80||map.clientHeight<100)return;
    if(!plot||plot.w!==map.clientWidth||plot.h!==map.clientHeight||
       plot.dpr!==Math.min(2,devicePixelRatio||1))drawPlot();
    if(following)at=eventMicros();
    if(lastTime===at)return;
    lastTime=at;
    const [,p,u,flux,density]=sample(at*1e-6);
    cursor.style.left=plot.X(at)+'px';
    const heights=[plot.Y(probe.radius_m),plot.pressureY(p),plot.fluxY(flux)];
    for(let i=0;i<3;i++)cursor.children[i].style.top=heights[i]-plot.top+'px';
    $('fieldPressure').textContent=value(p,'Pa');
    $('fieldFlux').textContent=value(flux,'W/m²');
    $('fieldVelocity').textContent=value(u*1000,'mm/s');
    $('fieldDensity').textContent=value(density*1000,'mJ/m³');
    $('fieldAt').textContent=fmt(at,2)+' µs';
    slider.value=at;
  }
  function follow(enabled,time=at) {
    following=enabled;
    at=time;
    $('fieldFollow').setAttribute('aria-pressed',String(enabled));
    $('fieldStatus').textContent=enabled?'Following event':'Sample held';
    updateCursor();
  }
  function setWindow(showAll) {
    full=showAll;
    $('fieldFull').setAttribute('aria-pressed',String(full));
    $('fieldZoom').setAttribute('aria-pressed',String(!full));
    choose(probe);
  }
  function inspectPeak(rank) {
    const peak=probe.samples.reduce((best,row)=>rank(row)>rank(best)?row:best);
    const t=peak[0]*1e6;
    if(t>duration)setWindow(true);
    follow(false,t);
  }
  function scrub(event) {
    const rect=map.getBoundingClientRect(),y=event.clientY-rect.top;
    if(y>=plot.top&&y<=plot.top+plot.heat) {
      const distance=p=>Math.abs(y-plot.Y(p.radius_m));
      const closest=field.probes.reduce((a,b)=>distance(a)<=distance(b)?a:b);
      if(closest!==probe){choose(closest);drawPlot();}
    }
    const fraction=(event.clientX-rect.left-plot.left)/(plot.right-plot.left);
    follow(false,Math.min(1,Math.max(0,fraction))*duration);
  }
  select.addEventListener('change',()=>choose(field.probes[select.selectedIndex]));
  $('fieldZoom').addEventListener('click',()=>setWindow(false));
  $('fieldFull').addEventListener('click',()=>setWindow(true));
  $('fieldFollow').addEventListener('click',()=>follow(!following));
  $('fieldPeakTime').addEventListener('click',()=>inspectPeak(row=>Math.abs(row[1])));
  $('fieldInward').addEventListener('click',()=>inspectPeak(row=>-row[3]));
  slider.addEventListener('input',()=>follow(false,Number(slider.value)));
  map.addEventListener('pointerdown',event=>{
    if(!plot)return;
    dragging=true;map.setPointerCapture(event.pointerId);scrub(event);
  });
  map.addEventListener('pointermove',event=>{if(dragging&&plot)scrub(event);});
  map.addEventListener('lostpointercapture',()=>{dragging=false;});
  return {load,updateCursor};
})();

function render(t) {
  if(lastFrameMs!==null&&state?.running)visualClockMs+=Math.min(100,Math.max(0,t-lastFrameMs))*state.speed;
  lastFrameMs=t;box=fit(canvas);const {w,h}=box;
  size=Math.min(1.25,proj([0,0,0]).scale/49);
  ctx.clearRect(0,0,w,h);
  const bg=ctx.createRadialGradient(w*.5,h*.45,0,w*.5,h*.5,w*.62);
  bg.addColorStop(0,'#1c3247');bg.addColorStop(1,'#17212e');ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);
  for(let x=-6;x<=6;x++)line(proj([x,-2.2,-3]),proj([x,-2.2,3]),'#304051',.7);
  for(let z=-3;z<=3;z++)line(proj([-6,-2.2,z]),proj([6,-2.2,z]),'#304051',.7);
  transfers();drawActiveWaves(t);
  const ordered=[...nodes].sort((a,b)=>proj(a.pos).z-proj(b.pos).z);
  hit=ordered.map(n=>n.id==='CELL1'?drawBubble(proj(n.pos),t):module(n,proj(n.pos)));
  trace();
  acousticView.updateCursor();
  requestAnimationFrame(render);
}
// Local sensitivity study only. Mirror Feeder.solve's high-voltage root
// for the constant-power bus. The monitor draws bias before the copper pairs.
function feederLoss(volts,watts,common,parallel,bias) {
  let fused=volts;
  for(let i=0;i<50;i++) {
    const headroom=fused*fused-4*parallel*watts;
    if(fused<=0 || headroom<=0)return NaN;
    const load=2*watts/(fused+Math.sqrt(headroom));
    const source=load+bias/fused;
    const next=volts-common*source;
    if(Math.abs(next-fused)<1e-13)return common*source**2+parallel*load**2+bias;
    fused=next;
  }
  return NaN;
}
function updateStudy() {
  const feed=state?.distribution;
  if(!feed)return;
  const common=Number($('commonR').value);
  const loss=feederLoss(state.reference_circuit.vbus_V,state.converter_output_W,common/1000,feed.parallel_ohm,feed.bias_W);
  const deficit=loss-state.array_net_W;
  const label=fmt(common,2)+' mΩ';
  $('commonValue').textContent=label;
  $('commonR').setAttribute('aria-valuetext',label);
  $('feedDeficit').textContent=Number.isFinite(deficit)?milli(deficit):'Out of range';
  $('sweepNote').textContent='Steady loss at '+state.converter_output_W+' W with the selected pulse. This study leaves the ledger unchanged.';
}
function updateFeed(feed) {
  const panel=$('feedStudy');
  panel.hidden=!feed;
  if(!feed)return;
  const map=$('pairMap');
  if(map.childElementCount!==2*(feed.pairs+1)) {
    $('commonR').value=feed.common_ohm*1000;
    $('pairCount').textContent=feed.pairs+' pairs';
    map.replaceChildren();
    map.style.gridTemplateColumns='auto repeat('+feed.pairs+',minmax(0,1fr))';
    for(const [prefix,direction] of [['SUP','→'],['RET','←']]) {
      const name=document.createElement('span');
      name.textContent=prefix+' '+direction;
      map.append(name);
      for(let i=1;i<=feed.pairs;i++) {
        const link=document.createElement('a');
        const net=prefix+i;
        link.href='/wiring#net='+net;
        link.target='_blank';
        link.rel='noopener';
        link.className=prefix==='SUP'?'supply':'return';
        link.title=net+' · '+(prefix==='SUP'?'FAN1 to HUB1':'HUB1 to FAN1');
        link.setAttribute('aria-label','Inspect '+net);
        link.textContent=i;
        map.append(link);
      }
    }
  }
  $('sharedR').textContent=fmt(feed.common_ohm*1000,3)+' mΩ';
  $('copperR').textContent=fmt(feed.parallel_ohm*1000,3)+' mΩ';
  $('sharedLoss').textContent=milli(feed.common_W);
  $('copperLoss').textContent=milli(feed.parallel_W);
  $('biasLoss').textContent=milli(feed.bias_W);
  $('laneCurrent').textContent=fmt(feed.lane_A,4)+' A per pair';
  $('barGeometry').textContent=feed.length_mm+' mm × '+feed.area_mm2+' mm² per bar at '+feed.copper_degC+' °C';
  updateStudy();
}
$('commonR').addEventListener('input',updateStudy);
$('fuseExample').addEventListener('click',()=>{
  $('commonR').value=23.2;
  updateStudy();
});
$('resetFeed').addEventListener('click',()=>{
  $('commonR').value=state.distribution.common_ohm*1000;
  updateStudy();
});
function update(s) {
  if(!s?.model_valid)throw Error('Invalid computed model');
  if(state && s.revision<state.revision)return;
  // A smaller tick response can arrive before the optimizer's detailed
  // profile at the same revision. Keep its field without rewinding the run.
  if(s.acoustic_field)acousticView.load(s.acoustic_field);
  if(state && s.simulation_time_s<state.simulation_time_s)return;
  state=s;
  $('radius').textContent=fmt(s.bubble.min_radius_um,1)+' – '+fmt(s.bubble.max_radius_um,1)+' µm';
  $('depth').textContent=fmt(s.compression_depth_pct)+'% contraction';
  $('recovery').textContent=micro(s.current_steady_useful_recovery_W);
  $('verdict').textContent=fmt(s.array_return_pct)+'% of array draw · '+fmt(s.bubble_recovery_fraction_pct)+'% of pulses';
  $('returnBar').style.width=s.array_return_pct+'%';
  $('source').textContent=fmt(s.source_W,6)+' W';
  $('mainLoad').textContent=fmt(s.main_load_W,6)+' W';
  $('feedLoss').textContent=milli(s.current_converter_loss_W);
  updateFeed(s.distribution);
  $('draw').textContent=milli(s.array_draw_W);
  $('piezo').textContent=micro(s.receiver_raw_W);
  const deficit=-s.current_net_balance_W;
  $('net').textContent=milli(deficit);
  $('lossTarget').textContent=milli(Math.abs(deficit-.001))+(deficit<.001?' below':' above')+' the 1 mW target';
  $('lossTarget').classList.toggle('met',deficit<.001);
  $('breakEven').textContent=fmt(s.instantaneous_loss_pct,5)+'% of DC input lost. Even perfect pulse recovery leaves a '+milli(s.current_ideal_full_pulse_return_gap_W)+' gap.';
  $('clock').textContent=elapsed(s.simulation_time_s);
  $('useful').textContent=energy(s.cumulative_useful_recovery_J);
  $('battery').textContent=energy(s.battery_delta_J);
  $('cumulativeDeficit').textContent=energy(-s.cumulative_net_balance_J);
  $('splitLoss').textContent='Feed '+energy(s.cumulative_converter_loss_energy_J)+' + array '+energy(s.cumulative_array_loss_J);
  $('startup').textContent=s.startup_status==='blocked'?'Startup blocked':s.startup_status==='charging'
    ?'Starting · '+fmt(s.startup_remaining_s,1)+' s':s.battery_full?'Auxiliary load'
    :s.current_storage_or_aux_delivery_W>0?'Battery charging':'Buffer filling';
  $('playPause').disabled=changingRun;
  $('playPause').textContent=s.running?'Pause':'Play';
  $('playPause').setAttribute('aria-pressed',String(!s.running));
  $('dumpProfiles').disabled=false;
  $('optimize').disabled=$('lowLoss').disabled=optimizing;
  $('lowLoss').setAttribute('aria-pressed',String(s.profile_mode==='low_loss'));
  $('optimize').setAttribute('aria-pressed',String(s.profile_mode==='high_return'));
  const high=s.profile_mode==='high_return';
  $('pulse').textContent=fmt(s.event_budget.input_J*1e6,3)+' µJ per shot';
  const watts=s.converter_output_W;
  const suffix=(rate===256?'256':'')+(high?'High':'')+(watts===24?'':'-'+watts+'W')+'.svg';
  $('flow').hidden=$('feedDiagram').hidden=s.profile_mode==='baseline';
  $('flow').href='/docs/Energy'+suffix;
  $('flow').textContent=watts+' W · '+rate+' Hz · '+(high?'High return':'Low loss')+' diagram ↗';
  $('feedDiagram').href='/docs/Feed'+suffix;
  $('feedDiagram').textContent=watts+' W · '+rate+' Hz · Feed diagram ↗';
  inspect(selected);notice(s.running?'Simulating':'Paused');
}
async function api(path,data){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});let json;try{json=await response.json()}catch{throw Error('Python backend returned invalid JSON')}if(!response.ok)throw Error(json.error||`HTTP ${response.status}`);return json;}
async function tick(){if(!session||polling||changingRun)return;polling=true;try{const s=await api('/api/live/tick',{session,speed:Number($('speed').value)});update(s);}catch(e){notice('Model unavailable',false);$('optimizerNote').textContent=e.message;}finally{polling=false;}}
async function init(){try{const s=await api('/api/live/init',{rate_hz:rate,load_w:loadW,baseline});session=s.session;update(s);setInterval(tick,350);}catch(e){notice('Start python3 server.py to run',false);$('optimizerNote').textContent=e.message;}}
$('speed').addEventListener('input',()=>{$('speedValue').textContent=fmt(Number($('speed').value),1)+'×';});
async function chooseMode(objective){
 if(!session||optimizing)return;
 const high=objective==='return';
 if(state.profile_mode===(high?'high_return':'low_loss'))return;
 optimizing=true;$('lowLoss').disabled=$('optimize').disabled=true;
 $('optimizerNote').textContent=high?'Solving the high-return profile at 1.65 µJ per shot…':'Solving the lower-drive profile…';
 try{
  const res=await api('/api/live/optimize',{session,objective});update(res.simulation);
  $('optimizerNote').textContent=high?
    'Faster charging increases system losses.':'Smaller pulses reduce system losses and slow charging.';
 }catch(e){$('optimizerNote').textContent='Optimization unavailable: '+e.message;}
 finally{optimizing=false;$('lowLoss').disabled=$('optimize').disabled=false;}
}
$('optimize').addEventListener('click',()=>chooseMode('return'));
$('lowLoss').addEventListener('click',()=>chooseMode('loss'));
$('playPause').addEventListener('click',async()=>{if(!session||changingRun)return;
 changingRun=true;const btn=$('playPause');btn.disabled=true;
 try{const s=await api('/api/live/run',{session,running:!state?.running});update(s);}
 catch(e){notice('Could not change playback',false);$('optimizerNote').textContent=e.message;}
 finally{changingRun=false;btn.disabled=!session;}});
$('dumpProfiles').addEventListener('click',async()=>{if(!session)return;
 const btn=$('dumpProfiles');btn.disabled=true;
 try{
  const data=await api('/api/live/profiles',{session});const blob=new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'});
  const url=URL.createObjectURL(blob),anchor=document.createElement('a');
  anchor.href=url;anchor.download='bubbleforge-profiles-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';
  document.body.appendChild(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  $('optimizerNote').textContent=`Exported ${data.profile_history.length} operating profile(s), ${data.optimization_attempts.length} optimizer attempt(s), and the cumulative energy audit.`;
 }catch(e){$('optimizerNote').textContent='Profile export failed: '+e.message;}
 finally{btn.disabled=!session;}
});
canvas.addEventListener('pointerdown',e=>{drag=true;startedX=e.clientX;startedAngle=angle;canvas.setPointerCapture(e.pointerId)});
canvas.addEventListener('pointermove',e=>{if(drag)angle=startedAngle+(e.clientX-startedX)*.009});
canvas.addEventListener('pointerup',e=>{if(!drag)return;drag=false;if(Math.abs(e.clientX-startedX)>8)return;const rect=canvas.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;const near=[...hit].sort((a,b)=>Math.hypot(x-a.x,y-a.y)-Math.hypot(x-b.x,y-b.y))[0];if(near&&Math.hypot(x-near.x,y-near.y)<near.r+8)inspect(near.id)});
canvas.addEventListener('pointercancel',()=>drag=false);
canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.65,Math.min(1.6,zoom*(e.deltaY>0?.93:1.07)))},{passive:false});
inspect(selected);
requestAnimationFrame(render);init();})();

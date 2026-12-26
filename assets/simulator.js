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
  if(state && (s.revision<state.revision || s.simulation_time_s<state.simulation_time_s))return;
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

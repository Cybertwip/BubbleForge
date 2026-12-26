(() => {
'use strict';
const $ = id => document.getElementById('return5' + id);
const set = (id, value) => { $(id).textContent = value; };
const ring = (id,portion) => {
  $(id+'Bar').setAttribute('stroke-dasharray',100*clamp(portion)+' 100');
  set(id+'Share',(portion*100).toFixed(1)+'%');
};
const clamp = x => Math.min(1, Math.max(0, x));
const energy = j => Math.abs(j)>0 && Math.abs(j)<1e-7 ?
  (Math.abs(j)<1e-12 ? '<0.001 nJ' : (1e9*j).toFixed(3)+' nJ') : (1e6*j).toFixed(3)+' µJ';
const percent = f => (100 * f).toFixed(2) + '%';
const micro = n => Number((1e6 * n).toFixed(3));
const duration = t => t < .001 ? micro(t) + ' µs' : t < 1 ? micro(t)/1000 + ' ms' : t + ' s';
const elapsed = t => t < .001 ? (1e6*t).toFixed(2)+' µs' : t < 1 ? (1000*t).toFixed(5)+' ms' : t.toFixed(8)+' s';
const fill = (id, portion) => { $(id).style.width = 100 * clamp(portion) + '%'; };
const chart = $('Chart'), ctx = chart.getContext('2d');
const inks = ['#87c1ff', '#61e7be', '#ffcf83'];
const labels = ['Send', 'Hold', 'Reclaim', 'Reset'];
const coil = document.getElementById('coil').getAttribute('d');
const selector = document.getElementById('contact');
const wiring = document.getElementById('wiring');
let singles, trains, loops, components, mode, loop, train, run, event, cycle, shot, count, settled;
let remaining, idle, speed=1;
let half, resume, end, total, phases, samples, plot, position, cursor, animation = null;
let sendPeak, reclaimPeak, maxV, maxI;
const caseIndex = () => Number($(mode==='loop' ? 'Loop' : mode==='train' ? 'Train' : 'Case').value);

// Evaluate the same damped half-cycle as tools/return5.py between trace
// samples. Clamping forward drive lets a depleted pulse leave D2 off.
function transfer(v1, v2, direction, t) {
  const {tank_f:c1, load_f:c2, inductance_h:l, diode_v:vf, resistance_ohm:r} = cycle;
  const drive = direction * Math.max(0, direction*(v1-v2)-vf);
  const series = c1*c2/(c1+c2), alpha = r/(2*l);
  const w = Math.sqrt(1/(series*l)-alpha*alpha);
  const decay = Math.exp(-alpha*t), sine = Math.sin(w*t);
  const q = series*drive*(1-decay*(Math.cos(w*t) + alpha/w*sine));
  return [v1-q/c1, v2+q/c2, t >= half ? 0 : drive*decay*sine/(l*w)];
}

function sample(t) {
  const c = cycle;
  if (t <= half) return transfer(c.trace[0][1], 0, 1, t);
  const [tank,load] = transfer(c.trace[0][1], 0, 1, half);
  const held = Math.min(c.hold_s, t-half);
  // The lossless study uses an open leakage branch.
  const v1 = loop?.ideal ? tank : tank * Math.exp(-held/(c.tank_f*c.leakage_ohm));
  const v2 = loop?.ideal ? load : load * Math.exp(-held/(c.load_f*c.leakage_ohm));
  if (t <= resume) return [v1,v2,0];
  if (t < end) return transfer(v1,v2,-1,t-resume);
  // Single pulses book the C2 residual immediately. Trains include both
  // capacitor decays until the end of the reset interval.
  const [a,b] = transfer(v1,v2,-1,half);
  return [loop?.ideal ? a : a*Math.exp(-(t-end)/(c.tank_f*c.leakage_ohm)),
    t >= total ? 0 : b*Math.exp(-(t-end)/c.reset_tau_s), 0];
}

// A separate linear time scale per phase keeps microsecond transfers
// readable even with multi-second holds. All cursor readings use SI time.
function atTime(t) {
  const p = phases.find(p => t <= p.stop) || phases.at(-1);
  return p.left + (p.right-p.left)*clamp((t-p.start)/(p.stop-p.start));
}
function atPosition(x) {
  if (x >= 1) return total;
  const p = phases.find(p => x < p.right);
  return p.start + (p.stop-p.start)*clamp((x-p.left)/(p.right-p.left));
}

function prepareScope() {
  half = cycle.half_s;
  resume = half + cycle.hold_s;
  end = resume + half;
  total = end + (run?.reset_s || 0);
  const boundaries = [0,half,resume,end,total];
  const widths = run ? [0,.25,.50,.75,1] : [0,1/3,2/3,1];
  phases = widths.slice(1).map((right,i) => ({
    left:widths[i], right, start:boundaries[i], stop:boundaries[i+1], name:labels[i]
  }));
  const trace = cycle.trace;
  sendPeak = trace.reduce((a,b)=>a[3]>b[3]?a:b);
  reclaimPeak = trace.reduce((a,b)=>a[3]<b[3]?a:b);
  $('Reclaim').disabled = reclaimPeak[3] >= 0;
  set('Reclaim', $('Reclaim').disabled && !loop ? 'D2 off' : 'Reclaim peak');
  // The scope stays on the original range as the tank runs down.
  const source = loop?.cycle || cycle;
  maxV = Math.ceil(Math.max(...source.trace.map(row=>Math.max(row[1],row[2]))));
  maxI = Math.max(.01,Math.ceil(100*source.peak_a)/100);
  samples = phases.flatMap(p => Array.from({length:129}, (_,k) => {
    const x = p.left+(p.right-p.left)*k/128;
    return [x,...sample(atPosition(x))];
  }));
  // Show the residual immediately before C2 clears at the accounting
  // boundary, rather than drawing a fictitious ramp during reclaim.
  if (!run) samples.splice(-1,0,[1,...trace.at(-1).slice(1)]);
}

function draw() {
  const width=chart.clientWidth, height=chart.clientHeight;
  if (!width || !height || !cursor) return;
  const dpr=Math.min(window.devicePixelRatio || 1,3);
  if (chart.width!==Math.round(width*dpr) || chart.height!==Math.round(height*dpr)) {
    chart.width=Math.round(width*dpr);
    chart.height=Math.round(height*dpr);
  }
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,width,height);
  const narrow = width < 500;
  const top=28, bottom=height-23, voltageBase=top+(bottom-top)*.52;
  const mid=(bottom+voltageBase+18)/2;
  const scales = [v=>voltageBase-v/maxV*(voltageBase-top), null,
    a=>mid-(bottom-mid)*a/maxI];
  scales[1]=scales[0];
  plot={left:52,width:width-64};
  const x = f => plot.left + f*plot.width;
  const line = (x1,y1,x2,y2,color) => {
    ctx.beginPath(); ctx.moveTo(x1,y1); ctx.lineTo(x2,y2);
    ctx.strokeStyle=color; ctx.stroke();
  };
  ctx.font=(narrow?'10':'11')+'px system-ui, sans-serif';
  ctx.textBaseline='middle';
  ctx.textAlign='center';
  ctx.lineWidth=1;
  for (const [i,p] of phases.entries()) {
    const tint=[inks[0],'#a1b4c7',inks[1],'#ffad87'][i];
    ctx.fillStyle=tint+(cursor.phase===p.name?'19':'08');
    ctx.fillRect(x(p.left),top,x(p.right)-x(p.left),bottom-top);
    line(x(p.left),top,x(p.left),bottom,'#354859');
    const center=x((p.left+p.right)/2);
    ctx.fillStyle=tint;
    const size=x(p.right)-x(p.left)-2;
    ctx.fillText(p.name.toUpperCase(),center,top-14,size);
    ctx.fillStyle='#b0c2d4';
    ctx.fillText(p.name==='Hold' ? duration(cycle.hold_s) :
      p.name==='Reset' ? duration(run.reset_s) : (half*1e6).toFixed(2)+' µs',center,bottom+14,size);
  }
  ctx.textAlign='right';
  for (const f of [0,.5,1]) {
    for (const [y,text] of [[scales[0](maxV*f),maxV*f+' V'],
      [scales[2](maxI*(2*f-1)),Math.round(maxI*1000*(2*f-1))+' mA']]) {
      line(x(0),y,x(1),y,'#304051');
      ctx.fillStyle='#a1b4c7';
      ctx.fillText(text,x(0)-6,y,45);
    }
  }
  ctx.lineWidth=2;
  ctx.lineJoin='round';
  ctx.shadowBlur=5;
  scales.forEach((scale,i)=>{
    ctx.beginPath();
    for (const row of samples) ctx.lineTo(x(row[0]),scale(row[i+1]));
    ctx.shadowColor=inks[i]+'40'; ctx.strokeStyle=inks[i]; ctx.stroke();
  });
  ctx.shadowBlur=0;
  ctx.lineWidth=1;
  line(x(position),top,x(position),bottom,'#e7f0f7ce');
  [cursor.tank_v,cursor.load_v,cursor.current_a].forEach((v,i)=>{
    ctx.beginPath(); ctx.arc(x(position),scales[i](v),4,0,2*Math.PI);
    ctx.fillStyle=inks[i]; ctx.fill();
    ctx.strokeStyle='#101924'; ctx.stroke();
  });
}

function seek(x) {
  position=clamp(x);
  const t=atPosition(position);
  const phase=phases.find(p=>t<p.stop)?.name || 'Complete';
  const [v1,v2,a]=sample(t);
  const tank=t===0 ? cycle.initial_j : t>=total ? settled.remaining_j : .5*cycle.tank_f*v1*v1;
  const load=.5*cycle.load_f*v2*v2, magnetic=.5*cycle.inductance_h*a*a;
  remaining=loop?.ideal ? settled.initial_j : tank+load+magnetic;
  cursor={time_s:t,elapsed_s:(shot-1)*total+t,duration_s:total,total_duration_s:loop?null:count*total,
    phase,finished:!loop && shot===count && position>=1,tank_v:v1,load_v:v2,current_a:a,
    tank_j:tank,load_j:load,inductor_j:magnetic};
  const send=phase==='Send', reclaim=phase==='Reclaim';
  $('Time').value=String(Math.round(position*10000));
  $('Time').setAttribute('aria-valuetext',phase+' · '+elapsed(t));
  set('Reading',elapsed(t));
  set('Period',run ? 'Elapsed '+elapsed(cursor.elapsed_s) : 'At cursor');
  set('Phase',idle?'Idle':phase);
  const flow=$('Motion');
  $('Circuit').dataset.phase=idle?'Idle':phase;
  if (loop) {
    const closed=!idle && (send || reclaim);
    set('Path', idle ? 'Tank depleted' : send ? 'C1 → L1 → C2' : reclaim ? 'C2 → L1 → C1'
      : phase==='Hold' ? 'Charge held' : phase==='Reset' ? 'C2 reset' : 'Pulse complete');
    document.getElementById('switch').setAttribute('d',closed?'M206 53H510':'M206 53H305L354 32 M360 53H510');
    set('Contact', closed ? 'Closed' : 'Open');
    flow.setAttribute('d', closed && Math.abs(a)>1e-8 ? coil+'H510' : '');
  } else {
    set('Path',send ? 'C1 → L1 → D1 → C2' : reclaim ?
      ($('Reclaim').disabled ? 'D2 off · no current' : 'C2 → D2 → L1 → C1') :
      phase==='Reset' ? 'J3 closed · C2 → R1' : phase==='Complete' ? 'Open · C2 cleared' : 'Both throws open');
    selector.setAttribute('d','M206 53L'+(send?'255 23':reclaim?'255 83':'252 53'));
    flow.setAttribute('d', Math.abs(a)<1e-8 ? '' : coil+(send?'L255 23H456V53H510':'L255 83H456V53H510'));
  }
  flow.style.strokeDashoffset=String((send?-1:1)*position*1050);
  set('Tank',v1.toFixed(3)+' V');
  set('Load',v2.toFixed(3)+' V');
  set('Current',(Math.abs(a)<1e-8?0:a*1000).toFixed(1)+' mA');
  ring('Tank',tank/settled.initial_j); ring('Load',load/settled.initial_j);
  for (const [id,j] of [['TankJ',tank],['LoadJ',load],['FieldJ',magnetic],
    ['Cumulative',Math.max(0,settled.initial_j-remaining)]]) set(id,energy(j));
  set('Remaining',percent(remaining/settled.initial_j));
  fill('StoreBar',remaining/settled.initial_j);
  $('Play').disabled=cursor.finished && animation===null;
  $('Step').disabled=cursor.finished;
  $('State').parentElement.classList.toggle('ready',animation!==null && !idle);
  set('State',idle?'Idle':animation!==null?'Running':cursor.finished?'Complete':cursor.elapsed_s===0?'Ready':'Paused');
  draw();
}

function showSummary() {
  const c=cycle;
  const left=loop ? c.initial_j*loop.retention : event?.remaining_j ?? c.final_j;
  const initial=loop ? loop.cycle.initial_j : run?.initial_j ?? c.initial_j;
  const loss=loop ? c.initial_j*(1-loop.retention) : event?.loss_j ?? c.loss_j;
  const returned=loop ? c.sent_j-loss : event?.net_regained_j ?? c.returned_j;
  settled={initial_j:initial,sent_j:c.sent_j,returned_j:returned,loss_j:loss,
    fraction:loop?.fraction ?? event?.fraction ?? c.fraction, remaining_j:left,cumulative_loss_j:initial-left};
  const ratio=settled.fraction;
  document.querySelector('.summary').classList.toggle('low',ratio<=.5 || idle);
  set('Fraction',idle?'Idle':percent(ratio));
  set('Comparison',idle?'Tank depleted':loop?.ideal?'100% · Ideal limit':ratio<=0?'Leakage exceeds reclaim':
    'Target 100%');
  fill('Bar',idle?0:ratio);
  for (const [id,j] of [['Sent',c.sent_j],['Returned',returned],['Loss',loss],
    ['End',left],['Start',initial],['Total',loss]]) set(id,energy(j));
  set('C1','C1 · '+micro(c.tank_f)+' µF');
  set('C2','C2 · '+micro(c.load_f)+' µF');
  set('L1','L1 · '+micro(c.inductance_h)+' µH');
  set('Conditions',c.resistance_ohm.toFixed(2)+' Ω loop · '+
    (loop ? 'Bidirectional switch' : c.diode_v.toFixed(2)+' V diode')+' · '+duration(c.hold_s)+' hold');
  $('Breakdown').replaceChildren();
  $('ResetRow').hidden=!run;
  $('Diode').parentElement.hidden=Boolean(loop);
  const losses=[['Series',c.conduction_j,inks[2]],
    ['Leak',c.hold_loss_j,inks[1]],['Residual',c.reset_j,inks[0]]];
  if (!loop) losses.unshift(['Diode',c.diode_j,'#ffad87']);
  if (run) losses.push(['ResetLoss',c.final_j-left,'#c3aaff']);
  for (const [id,j,color] of losses) {
    const segment=document.createElement('span');
    segment.style.background=color;
    segment.style.width=(loss>0?100*clamp(j/loss):0)+'%';
    $('Breakdown').append(segment);
    $(id).parentElement.style.setProperty('--dot',color);
    set(id,energy(j));
  }
  set('Boundary',loop ? loop.ideal
    ? 'Theoretical limit. No resistance, leakage or switch losses. One precharge runs indefinitely.'
    : 'Simulated switch with resistance and leakage. C1 drains on every pulse, with no top-up.'
    : train ? 'Rev A diodes. Each pulse starts with the charge left after the '+duration(run.reset_s)+' reset.'
    : 'Rev A diodes. The pulse totals include clearing C2 at the end of reclaim.');
}

function updateURL() {
  const url=new URL(location.href);
  for (const key of ['case','delay','train','pulse','loop']) url.searchParams.delete(key);
  if (loop) {
    if (caseIndex() || new URLSearchParams(location.search).has('loop')) url.searchParams.set('loop',caseIndex());
  } else if (train) {
    url.searchParams.set('train',caseIndex());
    url.searchParams.set('pulse',shot);
  } else if (caseIndex()>=components && new URLSearchParams(location.search).has('delay')) {
    url.searchParams.set('delay',caseIndex()-components);
  } else url.searchParams.set('case',caseIndex());
  if (['#return5Sequence','#return5Delays'].includes(url.hash)) url.hash='';
  if (url.href!==location.href) history.replaceState(null,'',url);
}

// Zero diode drop makes the map for one complete cycle homogeneous.
// Fast-forward directly from the first waveform, with no periodic precharge.
function loopCycle(n) {
  const c=loop.cycle;
  if (loop.ideal || n===1) return c;
  const scale=loop.retention**((n-1)/2);
  const next={...c,peak_a:c.peak_a*scale,tank_final_v:c.tank_final_v*scale};
  for (const key of ['initial_j','final_j','sent_j','returned_j','loss_j','conduction_j','diode_j','hold_loss_j','reset_j']) {
    next[key]*=scale*scale;
  }
  next.trace=c.trace.map(([t,v1,v2,a])=>[t,v1*scale,v2*scale,a*scale]);
  return next;
}

function selectShot(n) {
  shot=n;
  event=train ? run.events[n-1] : null;
  cycle=loop ? loopCycle(n) : event?.cycle ?? singles[caseIndex()];
  idle=loop && cycle.sent_j<1e-12;
  set('Pulse',String(n));
  if (train) {
    $('Shot').value=String(n);
    set('ShotText',n+' / '+count);
  }
  prepareScope();
  showSummary();
  seek(0);
  if (!loop) updateURL();
}

function selectMode(next,n=1) {
  pause();
  mode=next;
  train=mode==='train';
  loop=mode==='loop' ? loops[caseIndex()] : null;
  run=loop || (train?trains[caseIndex()]:null);
  count=loop ? null : train ? run.events.length : 1;
  $('Study').classList.toggle('loop',Boolean(loop));
  $('Study').classList.toggle('ideal',Boolean(loop?.ideal));
  $('Study').classList.toggle('train',train);
  $('Continuous').setAttribute('aria-pressed',String(Boolean(loop)));
  $('Single').setAttribute('aria-pressed',String(mode==='single'));
  $('Sequence').setAttribute('aria-pressed',String(train));
  for (const id of ['Loop','LoopLabel']) $(id).hidden=!loop;
  for (const id of ['Case','CaseLabel']) $(id).hidden=mode!=='single';
  for (const id of ['Train','TrainLabel','TrainControls']) $(id).hidden=!train;
  $('Replay').hidden=Boolean(loop);
  $('Shot').max=String(count || 1);
  $('Step').title=run?'Advance to the next pulse':'Advance one twentieth of the displayed scope';
  if (train) set('Stop','First return ≤ 50% at pulse '+run.first_missed_target+' · Stops at nonpositive net return');
  selectShot(n);
  if (loop) {
    updateURL();
    play();
  }
}

function pause() {
  cancelAnimationFrame(animation);
  animation=null;
  $('Play').setAttribute('aria-pressed','false');
  set('Play','Run');
  if (cursor) seek(position);
}

function play(replay=false) {
  if (animation!==null) {
    pause();
    if (!replay) return;
  }
  if (replay) seek(0);
  if (cursor.finished) return;
  let previous=performance.now();
  const last=replay ? shot : count ?? Infinity;
  function next(now) {
    const progress=position+Math.max(0,now-previous)*speed/(run&&!replay?1920:4800);
    previous=now;
    const advance=Math.min(last-shot,Math.floor(progress));
    if (advance) selectShot(shot+advance);
    seek(progress-advance);
    if (position>=1 && shot===last) pause();
    else animation=requestAnimationFrame(next);
  }
  $('Play').setAttribute('aria-pressed','true');
  set('Play','Pause');
  animation=requestAnimationFrame(next);
}

function jump(x) { pause(); seek(x); }

function exportJSON() {
  const clean=event ? {...event} : null;
  if (clean) delete clean.cycle;
  const data={version:'0.37.0',model:'return5',mode,target_fraction:1,
    loop:loop ? {name:loop.name,ideal:loop.ideal,retention:loop.retention} : null,
    case_index:caseIndex(),pulse:shot,pulse_count:count,cycle,event:clean,settled_pulse:settled,
    initial_j:settled.initial_j,remaining_j:remaining,cumulative_loss_j:Math.max(0,settled.initial_j-remaining),
    external_replenishment_j:0,hardware_validated:false,cursor};
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  a.download='Return5-'+data.mode+'-'+data.case_index+'-'+shot+'.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

async function pins() {
  const response=await fetch('/hardware/return5/connections.csv');
  if (!response.ok) throw new Error('Pin map unavailable');
  const lines=(await response.text()).trim().split(/\r?\n/);
  if (lines.shift()!=='reference,model,value,pin,function,type,net' || lines.length!==22)
    throw new Error('Unexpected pin map');
  const nets=new Map();
  for (const line of lines) {
    const [ref,,,pin,role,,net]=line.split(',');
    if (!nets.has(net)) nets.set(net,[]);
    nets.get(net).push(ref+'.'+pin+(['A','K'].includes(role)?'('+role+')':''));
  }
  for (const [net,refs] of nets) {
    const row=document.createElement('div');
    const dt=document.createElement('dt'), dd=document.createElement('dd');
    dt.textContent=net; dd.textContent=refs.join('  ');
    row.append(dt,dd);
    $('Nets').append(row);
  }
}

async function init() {
  const [study,sequences]=await Promise.all(['/assets/return5.json','/research/return5_sequence.json']
    .map(async url=>{
      const response=await fetch(url);
      if (!response.ok) throw new Error('Missing transfer data');
      return response.json();
    }));
  components=study.cases.length;
  singles=study.cases.concat(study.delay_sweep);
  trains=sequences.cases;
  loops=study.loops;
  loops.forEach((entry,i)=>$('Loop').add(new Option(entry.name,String(i))));
  singles.forEach((c,i)=>$('Case').add(new Option(i<components?c.name:'Hold · '+duration(c.hold_s),String(i))));
  trains.forEach((run,i)=>$('Train').add(new Option(duration(run.hold_s),String(i))));
  // On the ideal run a zero-loss breakdown has no information. Offer
  // the first-pulse fractions of the other circuit models in its place.
  for (const [name,fraction,color,source,i] of [
    [loops[1].name,loops[1].fraction,inks[1],'loop',1],
    [loops[2].name,loops[2].fraction,inks[0],'loop',2],
    ['Rev A · Single pulse',singles[0].fraction,inks[2],'single',0]
  ]) {
    const button=document.createElement('button');
    button.type='button';
    button.textContent=name;
    button.title='Start '+name+' with one precharge';
    button.style.setProperty('--fraction',percent(fraction));
    button.style.setProperty('--tint',color);
    const output=document.createElement('output');
    output.textContent=percent(fraction);
    button.append(output);
    button.onclick=()=>{
      $(source==='loop'?'Loop':'Case').value=String(i);
      selectMode(source);
    };
    $('Models').append(button);
  }
  const params=new URLSearchParams(location.search);
  function selection(key,count,first=0) {
    const raw=params.get(key);
    return raw && /^\d+$/.test(raw) && +raw>=first && +raw<first+count ? +raw : first;
  }
  $('Case').value=String(params.has('delay') ? components+selection('delay',study.delay_sweep.length)
    : selection('case',singles.length));
  $('Train').value=String(selection('train',trains.length));
  $('Loop').value=String(selection('loop',loops.length));
  const initialMode=params.has('train') || location.hash==='#return5Sequence' ? 'train'
    : params.has('case') || params.has('delay') || location.hash==='#return5Delays' ? 'single' : 'loop';
  const initialShot=initialMode==='train' ? selection('pulse',trains[+$('Train').value].events.length,1)
    : initialMode==='loop' ? selection('pulse',Number.MAX_SAFE_INTEGER,1) : 1;
  $('Status').hidden=true;
  $('Study').hidden=false;
  selectMode(initialMode,initialShot);
  for (const [tab,field,name] of [['Continuous','Loop','loop'],['Single','Case','single'],['Sequence','Train','train']]) {
    $(tab).onclick=()=>{if (mode!==name) selectMode(name);};
    $(field).onchange=()=>selectMode(name);
  }
  $('Speed').onchange=()=>{speed=Number($('Speed').value);};
  $('Shot').oninput=()=>{pause();selectShot(+$('Shot').value);};
  $('Play').onclick=()=>play();
  document.addEventListener('keydown', e=>{
    if (e.code!=='Space' || e.repeat || e.altKey || e.metaKey || e.ctrlKey ||
        e.target.closest('input, button, select, summary, a') || cursor.finished) return;
    e.preventDefault();
    play();
  });
  $('Replay').onclick=()=>play(true);
  $('Reset').onclick=()=>{pause();selectShot(1);};
  $('Step').onclick=()=>{
    pause();
    if (loop || train && shot<count) selectShot(shot+1);
    else seek(train?1:position+.05);
  };
  $('Send').onclick=()=>jump(atTime(sendPeak[0]));
  $('Hold').onclick=()=>jump(atTime(half+cycle.hold_s/2));
  $('Reclaim').onclick=()=>jump(atTime(reclaimPeak[0]));
  $('Time').oninput=()=>jump(Number($('Time').value)/10000);
  $('Export').disabled=false;
  $('Export').onclick=exportJSON;
  $('Wiring').onclick=()=>{wiring.open=true;};
  if (location.hash==='#wiring') {wiring.open=true; wiring.scrollIntoView();}
  function inspect(e) {jump((e.clientX-chart.getBoundingClientRect().left-plot.left)/plot.width);}
  chart.onpointerdown=e=>{chart.setPointerCapture(e.pointerId);inspect(e);};
  chart.onpointermove=e=>{if(chart.hasPointerCapture(e.pointerId)) inspect(e);};
  new ResizeObserver(draw).observe(chart);
  pins().catch(()=>set('Nets','Pin map unavailable. Check the schematic for connections.'));
}

init().catch(error=>{
  console.error(error);
  $('Study').hidden=true;
  $('Status').hidden=false;
  set('Status','Transfer data unavailable. Reload the page to try again.');
});
})();

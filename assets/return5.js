(() => {
'use strict';

const $ = id => document.getElementById('return5' + id);
const chart = $('Chart'), ctx = chart.getContext('2d');
const colors = ['#87c1ff', '#61e7be', '#ffcf83'];
const energy = j => (j * 1e6).toFixed(3) + ' µJ';
const percent = f => (100*f).toFixed(2) + '%';
const us = t => (1e6*t).toFixed(2) + ' µs';
const micro = n => Number((1e6*n).toFixed(3));
const duration = t => t < .001 ? us(t) : t < 1 ? (t*1000)+' ms' : t+' s';
const set = (id, value) => { $(id).textContent = value; };
let study, active, time, end, animation = null, xPad;
const slider = $('Time');

// The source traces have a timestamp on each side of the hold. Interpolate
// the plotted readings only. All cycle totals come from the solved ledger.
function sample(t) {
  const trace = active.trace;
  const i = trace.findIndex(row => row[0] >= t);
  if (i < 0) return trace.at(-1);
  if (i === 0) return trace[0];
  const a = trace[i-1], b = trace[i];
  const f = (t-a[0]) / (b[0]-a[0]);
  return a.map((v,k) => v+(b[k]-v)*f);
}

function draw(reading) {
  const width = chart.clientWidth, height = chart.clientHeight;
  if (!width || !height) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 3);
  if (chart.width !== Math.round(width*dpr) || chart.height !== Math.round(height*dpr)) {
    chart.width = Math.round(width*dpr);
    chart.height = Math.round(height*dpr);
  }
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,width,height);
  const narrow = width < 460;
  xPad = narrow ? 40 : 52;
  const right = width-12, top = 32, bottom = height-26;
  const x = t => xPad + t/end*(right-xPad);
  const heightV = (bottom-top-20)*.56;
  const voltageCeiling = Math.ceil(Math.max(...active.trace.map(r => Math.max(r[1],r[2]))));
  const iCeiling = Math.ceil(active.peak_a*10)/10;
  const currentTop = top+heightV+20;
  const voltage = v => top + heightV*(1-v/voltageCeiling);
  const current = a => currentTop + (bottom-currentTop)*(1-a/iCeiling)/2;
  const axes = [voltage, voltage, current];
  const line = (x0,y0,x1,y1,color) => {
    ctx.strokeStyle=color;
    ctx.beginPath(); ctx.moveTo(x0,y0); ctx.lineTo(x1,y1); ctx.stroke();
  };
  ctx.font='11px system-ui, sans-serif';
  ctx.textBaseline='middle';
  ctx.textAlign='center';
  const split = active.half_s, resume = split+active.hold_s;
  for (const [phase,start,stop,tint] of [
    ['SEND',0,split,colors[0]],['HOLD',split,resume,'#a1b4c7'],['RECLAIM',resume,end,colors[1]]
  ]) {
    ctx.fillStyle=tint+'0b'; ctx.fillRect(x(start),top,x(stop)-x(start),bottom-top);
    ctx.fillStyle=tint; ctx.fillText(phase, (x(start)+x(stop))/2,top-14);
  }
  for (const t of [0,split,resume,end]) {
    const px=x(t);
    line(px,top,px,bottom,'#304051');
    ctx.textAlign=t===0?'left':t===end?'right':'center';
    ctx.fillStyle='#a1b4c7';
    ctx.fillText(narrow ? Math.round(t*1e6)+' µs' : us(t),px,bottom+15);
  }
  ctx.textAlign='right';
  for (const f of [0,.5,1]) {
    for (const [y,label] of [
      [voltage(f*voltageCeiling),f*voltageCeiling+' V'],
      [current((2*f-1)*iCeiling),((2*f-1)*iCeiling).toFixed(1)+' A']
    ]) {
      line(xPad,y,right,y,'#304051');
      ctx.fillStyle='#a1b4c7'; ctx.fillText(label,xPad-6,y);
    }
  }
  ctx.lineWidth=2;
  axes.forEach((scale, i) => {
    ctx.beginPath();
    for (const row of active.trace) ctx.lineTo(x(row[0]),scale(row[i+1]));
    ctx.strokeStyle = colors[i]; ctx.stroke();
  });
  ctx.lineWidth=1;
  line(x(time),top,x(time),bottom,'#e7f0f7b0');
  axes.forEach((scale,i) => {
    ctx.beginPath(); ctx.arc(x(time),scale(reading[i+1]),4.5,0,2*Math.PI);
    ctx.fillStyle=colors[i]; ctx.fill();
    ctx.strokeStyle='#101924'; ctx.stroke();
  });
}

function seek(t) {
  time = Math.min(end, Math.max(0,t));
  const point = sample(time);
  const [, v1,v2,a] = point;
  const send = time < active.half_s;
  const reclaim = time >= active.half_s + active.hold_s;
  slider.value = String(Math.round(time/end * Number(slider.max)));
  slider.setAttribute('aria-valuetext', us(time));
  set('Reading',us(time));
  set('Phase',send?'Send':reclaim?'Reclaim':'Hold');
  set('Path',send?'C1 → L1 → D1 → C2':reclaim?'C2 → D2 → L1 → C1':'Both paths open');
  $('Path').style.color = send?colors[0]:reclaim?colors[1]:'#a1b4c7';
  document.getElementById('arrowSend').style.display=send?'':'none';
  document.getElementById('arrowReclaim').style.display=reclaim?'':'none';
  set('Tank',v1.toFixed(3)+' V');
  set('Load',v2.toFixed(3)+' V');
  set('Current',(Math.abs(a)<1e-8?0:a*1000).toFixed(1)+' mA');
  draw(point);
}

function pause() {
  cancelAnimationFrame(animation);
  animation=null;
  $('Play').setAttribute('aria-pressed','false');
  set('Play',time>0 && time<end?'Play':'Replay');
}

function play() {
  if (animation !== null) { pause(); return; }
  const offset = slider.value === slider.max ? 0 : time;
  const start=performance.now();
  function next(now) {
    seek(offset+Math.max(0,now-start)/5500*end);
    if (time>=end) pause();
    else animation=requestAnimationFrame(next);
  }
  $('Play').setAttribute('aria-pressed','true');
  set('Play','Pause');
  animation=requestAnimationFrame(next);
}

function jump(t) { seek(t); pause(); }
function peak(sign) {
  return active.trace.reduce((best,row)=>sign*row[3]>sign*best[3]?row:best)[0];
}

function choose(i) {
  const c=active=study.cases[i];
  end=c.trace.at(-1)[0];
  $('Case').value=String(i);
  for (const [k,row] of Array.from($('Cases').rows).entries()) {
    row.setAttribute('aria-current',String(k===i));
    row.querySelector('button').setAttribute('aria-pressed',String(k===i));
  }
  set('C1','C1 · '+micro(c.tank_f)+' µF');
  set('C2','C2 · '+micro(c.load_f)+' µF');
  set('L1','L1 · '+micro(c.inductance_h)+' µH');
  set('Fraction',percent(c.fraction));
  $('Bar').style.width=100*c.fraction+'%';
  for (const [id,key] of Object.entries({
    Sent:'sent_j',Returned:'returned_j',Loss:'loss_j',Series:'conduction_j',
    Diode:'diode_j',Residual:'reset_j',Start:'initial_j',End:'final_j'
  })) set(id,energy(c[key]));
  set('Leak',(c.hold_loss_j*1e9).toFixed(3)+' nJ');
  set('Low',energy(c.initial_j-c.sent_j));
  set('Peak','Peak current '+(c.peak_a*1000).toFixed(2)+' mA · Final C1 voltage '+c.tank_final_v.toFixed(3)+' V');
  set('Conditions',c.resistance_ohm+' Ω loop · '+c.diode_v.toFixed(2)+' V per diode · '+us(c.hold_s)+' hold · '+(c.reset_tau_s*1000).toFixed(2)+' ms reset time constant');
  jump(peak(1));
}

function delay(i) {
  const row = study.delay_sweep[i];
  $('Delay').value=String(i);
  set('Delayed',energy(row.returned_j));
  set('DelayFraction',percent(row.fraction));
  set('DelayBalance','Sent '+energy(row.sent_j)+' · Lost '+energy(row.loss_j)+' · C1 remaining '+energy(row.final_j));
  $('Delay').closest('section').classList.toggle('negative',row.returned_j<0);
  set('DelayNote',row.returned_j<0
    ? 'Leakage costs C1 more than it gets back. The tank finishes below its energy at the end of send.'
    : 'Both capacitors leak during the hold. A longer delay leaves less charge for reclaim.');
}

async function init() {
  const response=await fetch('/assets/return5.json');
  if (!response.ok) throw new Error('Missing transfer data');
  study=await response.json();
  if (!study.cases?.length || !study.delay_sweep?.length) throw new Error('Empty study');
  study.cases.forEach((c,i)=>{
    $('Case').add(new Option(c.name,String(i)));
    const row=$('Cases').insertRow();
    const button=document.createElement('button');
    button.type='button'; button.textContent=c.name;
    row.insertCell().append(button);
    for (const text of [c.resistance_ohm.toFixed(2)+' Ω',c.diode_v.toFixed(2)+' V',
        energy(c.returned_j),energy(c.loss_j),percent(c.fraction)]) row.insertCell().textContent=text;
    row.style.setProperty('--share',100*c.fraction+'%');
    row.addEventListener('click',()=>choose(i));
  });
  study.delay_sweep.forEach((s,i)=>$('Delay').add(new Option(duration(s.hold_s),String(i))));
  const trains=await (await fetch('/research/return5_sequence.json')).json();
  trains.cases.forEach((c,i)=>$('Train').add(new Option(duration(c.hold_s),String(i))));
  function pulse() {
    const run=trains.cases[Number($('Train').value)], slider=$('Shot');
    slider.max=String(run.events.length);
    const e=run.events[Number(slider.value)-1];
    $('Remaining').style.width=percent(e.remaining_j/run.initial_j);
    set('ShotText',slider.value+' / '+slider.max+' · '+percent(e.fraction)+' net return');
    set('PulseBalance','Sent '+energy(e.sent_j)+' · Net returned '+energy(e.net_regained_j)+' · Pulse loss '+energy(e.loss_j));
    set('Balance','C1 remaining '+energy(e.remaining_j)+' · Total loss '+energy(run.initial_j-e.remaining_j));
    set('Stop','Return first falls to half or less on pulse '+run.first_missed_target+'. The series ends at nonpositive return.');
  }
  $('Train').addEventListener('change',()=>{$('Shot').value='1';pulse();});
  $('Shot').addEventListener('input',pulse);
  pulse();
  $('Status').hidden=true;
  $('Study').hidden=false;
  $('Case').disabled=false;
  $('Case').addEventListener('change',e=>choose(Number(e.target.value)));
  $('Delay').addEventListener('change',e=>delay(Number(e.target.value)));
  $('Reset').addEventListener('click',()=>{choose(0);delay(0);$('Train').value='0';$('Shot').value='1';pulse();});
  $('Send').addEventListener('click',()=>jump(peak(1)));
  $('Hold').addEventListener('click',()=>jump(active.half_s + active.hold_s/2));
  $('Reclaim').addEventListener('click',()=>jump(peak(-1)));
  $('Play').addEventListener('click',play);
  slider.addEventListener('input',()=>jump(end*(Number(slider.value)/Number(slider.max))));
  function inspect(e) {
    const rect=chart.getBoundingClientRect();
    jump(end*(e.clientX-rect.left-xPad)/(rect.width-xPad-12));
  }
  chart.addEventListener('pointerdown',e=>{chart.setPointerCapture(e.pointerId); inspect(e);});
  chart.addEventListener('pointermove',e=>{if(chart.hasPointerCapture(e.pointerId))inspect(e);});
  // Dashboard links carry only indices into the same read-only study files.
  const params=new URLSearchParams(location.search);
  function selection(name, count, first=0) {
    const raw=params.get(name);
    if(!raw || !/^\d+$/.test(raw))return first;
    const n=Number(raw);
    return n>=first && n<first+count ? n : first;
  }
  choose(selection('case',study.cases.length));
  delay(selection('delay',study.delay_sweep.length));
  const train=selection('train',trains.cases.length);
  $('Train').value=String(train);
  $('Shot').max=String(trains.cases[train].events.length);
  $('Shot').value=String(selection('pulse',trains.cases[train].events.length,1));
  pulse();
  if(location.hash==='#return5Sequence' || location.hash==='#return5Delays') {
    document.getElementById(location.hash.slice(1)).scrollIntoView({block:'center'});
  }
  new ResizeObserver(()=>draw(sample(time))).observe(chart);
}

init().catch(()=>{
  $('Study').hidden=true;
  $('Status').hidden=false;
  set('Status','Transfer data unavailable. Reload the page to try again.');
});
})();

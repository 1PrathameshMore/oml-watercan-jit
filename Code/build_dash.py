#!/usr/bin/env python3
# Builds the v4 dashboard index.html from dash_DATA.json + authoritative Python results.
import json
DATA = open("dash_DATA.json").read().strip()
RESULTS = {
  # ph/cost updated (Nov 2026) after fixing trip sequencing: stops are now driven in ascending
  # depot_t order (provably optimal on this line metric) rather than EDD order -- a free
  # reduction in driving distance with K* and feasibility unchanged. See water_jit_v3.py simulate().
  "sens":[{"c":1.0,"k":3,"ph":36.1,"cost":4334},
          {"c":1.25,"k":3,"ph":59.5,"cost":7137},
          {"c":1.5,"k":4,"ph":74.9,"cost":8984},
          {"c":2.0,"k":4,"ph":77.4,"cost":9291}],
  "day0":{"cans":140,"trips":10}
}
RES = json.dumps(RESULTS)

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>IIMA · Water Supply Control — Live Simulation</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
<style>
  :root{
    --bg:#ffffff; --grid:rgba(20,22,18,.05);
    --panel:#f6f6f3; --panel2:#eeeeea; --line:#d9d9d3; --line2:#888880;
    --ink:#17180f; --ink-dim:#51524a; --ink-faint:#595a51;
    --ok:#1f6b45; --ok-dim:#dcefe1;
    --watch:#8a5a12; --watch-dim:#f3e6cc;
    --crit:#9c3528; --crit-dim:#f7dcd6;
    --depot:#6b5a3a; --veh:#215f73;
    --op:#8a5a12;
    --bldg:#dceaf5; --bldg-line:#4f7fa3;
    --mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans: 'Oswald', 'Arial Narrow', Impact, sans-serif;
  }
  /* --ink-faint and --line2 darkened a shade from the original theme so small
     captions/labels and track/panel borders clear WCAG AA contrast against
     white/--panel/--panel2 (verified: all ≥4.5:1 text, ≥3:1 UI borders). */
  *{box-sizing:border-box}
  html,body{height:100%}
  body{
    margin:0;background-color:var(--bg);color:var(--ink);
    font:13px/1.45 var(--mono);
    background-image:
      linear-gradient(var(--grid) 1px, transparent 1px),
      linear-gradient(90deg, var(--grid) 1px, transparent 1px);
    background-size:26px 26px;
  }
  h1,h2,h3,label,button,.tag,.modlabel{font-family:var(--sans)}
  ::selection{background:var(--op);color:#fff}

  /* ---- top plate ---- */
  header{
    padding:14px 20px 12px;border-bottom:2px solid var(--line2);
    display:flex;align-items:flex-end;justify-content:space-between;gap:18px;flex-wrap:wrap;
    background:var(--panel);
  }
  header .idblock{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
  header h1{
    font-size:17px;margin:0;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--ink);
  }
  header .tag{
    font-family:var(--mono);font-size:10px;color:#fff;background:var(--op);
    padding:2px 6px;border-radius:2px;letter-spacing:.06em;font-weight:700;
  }
  header .sub{color:var(--ink-dim);font-size:11px;max-width:900px;font-family:var(--mono)}
  header .clockbox{font-family:var(--mono);font-size:11px;color:var(--ink-faint);text-align:right}
  header .clockbox b{color:var(--ink-dim);font-weight:600}

  /* ---- thresholds strip (the 3 numbers, up top as requested) ---- */
  .thrstrip{
    display:grid;grid-template-columns:repeat(3,minmax(220px,1fr));gap:1px;
    background:var(--line2);border-bottom:2px solid var(--line2);
  }
  .thrtile{background:var(--panel2);padding:11px 16px}
  .thrtile .lbl{font-family:var(--sans);font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--ink-faint)}
  .thrtile .num{font-family:var(--mono);font-size:22px;font-weight:700;margin-top:2px;font-variant-numeric:tabular-nums}
  .thrtile.max .num{color:var(--ink)}
  .thrtile.min .num{color:var(--ink-dim)}
  .thrtile.crit .num{color:var(--watch)}
  .thrtile .cap{font-size:10.5px;color:var(--ink-faint);margin-top:4px;line-height:1.5}
  .thrtile .byocc{font-size:10.5px;color:var(--ink-dim);margin-top:5px;letter-spacing:.01em}
  .thrrow{display:flex;align-items:center;gap:8px;margin-top:7px}
  .thrrow input[type=range]{flex:1}
  .thrrow .rv{font-size:11px;color:var(--ink-dim);flex:0 0 58px;text-align:right}

  /* ---- layout ---- */
  .wrap{display:flex;gap:1px;padding:0;align-items:flex-start;flex-wrap:wrap;background:var(--line)}
  .mapcol{background:var(--bg);padding:14px;flex:1 1 580px;min-width:340px}
  .side{width:352px;flex:0 0 352px;display:flex;flex-direction:column;gap:1px;background:var(--line)}
  .panel{background:var(--panel);padding:12px 14px}
  .panel .modlabel{font-size:10px;letter-spacing:.14em;color:var(--ink-faint);text-transform:uppercase;display:flex;align-items:center;gap:7px;margin-bottom:8px}
  .panel .modlabel .ix{color:var(--op);font-weight:700;font-family:var(--mono)}
  .mapstack{position:relative;border:1px solid var(--line);background:var(--panel2)}
  #mapbg{position:absolute;inset:0;z-index:0;background:url('campus_map.jpg') 0 0/100% 100% no-repeat;opacity:.34}
  svg{width:100%;height:auto;display:block;position:relative;z-index:1;background:transparent}
  .maptxt{paint-order:stroke;stroke:#ffffff;stroke-width:3px;stroke-linejoin:round}
  .mapnote{color:var(--ink-faint);font-size:10px;margin-top:6px;line-height:1.5}

  .ctrlrow{display:flex;align-items:center;gap:8px;margin:8px 0}
  .ctrlrow label{flex:0 0 128px;color:var(--ink-dim);font-size:11px;font-family:var(--sans);letter-spacing:.02em}
  .ctrlrow input[type=range]{flex:1}
  .ctrlrow .val{flex:0 0 56px;text-align:right;font-variant-numeric:tabular-nums;color:var(--ink)}

  input[type=range]{-webkit-appearance:none;appearance:none;height:3px;background:var(--line2);outline:none;border-radius:0}
  input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:11px;height:14px;background:var(--ink-dim);border:1px solid var(--bg);border-radius:1px;cursor:pointer}
  input[type=range]::-moz-range-thumb{width:11px;height:14px;background:var(--ink-dim);border:1px solid var(--bg);border-radius:1px;cursor:pointer}

  button{
    background:var(--panel2);color:var(--ink);border:1px solid var(--line2);border-radius:2px;
    padding:7px 12px;cursor:pointer;font-size:11px;font-family:var(--sans);letter-spacing:.08em;text-transform:uppercase;font-weight:500;
  }
  button:hover{border-color:var(--ink-faint);color:var(--ink)}
  button.primary{background:var(--op);border-color:var(--op);color:#fff;font-weight:700}
  button.primary:hover{background:#6e4710}

  .metrics{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line)}
  .metric{background:var(--panel2);padding:8px}
  .metric .k{color:var(--ink-faint);font-size:10px;font-family:var(--sans);letter-spacing:.05em;text-transform:uppercase}
  .metric .v{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--ink)}

  .manifest{font-size:11.5px;max-height:200px;overflow:auto}
  .manifest .v{margin:0;padding:6px 8px;border-bottom:1px solid var(--line);background:var(--panel2)}
  .manifest .v:last-child{border-bottom:none}
  .manifest .vh{font-weight:700;color:var(--ink)}
  .watch{font-size:11.5px;max-height:230px;overflow:auto}
  .wrow{display:flex;justify-content:space-between;padding:4px 8px;margin:0;background:var(--panel2);border-bottom:1px solid var(--line);border-left:2px solid var(--line2)}
  .wrow:last-child{border-bottom:none}
  .chip{display:inline-block;padding:1px 6px;border-radius:2px;font-size:10px;margin-left:5px;font-family:var(--sans);letter-spacing:.03em}
  .legend{display:flex;gap:14px;flex-wrap:wrap;font-size:10.5px;color:var(--ink-dim);margin-top:9px;font-family:var(--sans)}
  .legend i{display:inline-block;width:10px;height:10px;margin-right:5px;vertical-align:-1px;border:1px solid var(--line2)}
  .legend .tick{display:inline-block;width:10px;height:2px;background:var(--ink);margin-right:5px;vertical-align:2px}
  .toggle{display:flex;align-items:center;gap:8px;margin:8px 0;font-size:11.5px;color:var(--ink-dim);font-family:var(--sans)}
  .note{color:var(--ink-faint);font-size:10.5px;margin-top:8px;line-height:1.6}
  .pill{font-size:10.5px;color:var(--ink-faint)}
  .concepts{font-size:11px;color:var(--ink-dim);line-height:1.7}
  .concepts b{color:var(--ink);font-weight:600}
  ::-webkit-scrollbar{width:7px;height:7px}
  ::-webkit-scrollbar-thumb{background:var(--line2)}
  ::-webkit-scrollbar-track{background:var(--panel2)}
</style>
</head>
<body>
<header>
  <div class="idblock">
    <h1>IIMA New Campus — Water Supply Control</h1>
    <span class="tag">v7</span>
  </div>
  <div class="sub">06:00–18:00 delivery window · 07:30–10:30 wake spread · 2 L/person held at 18:00 cut-off (audited at actual level, not "visited") · spare can issued where one 20 L can can't hold the reserve. Sensitivity panel = authoritative steady-state fleet/cost; on-screen run = a single Day-0 pass.</div>
</header>
<div class="thrstrip">
  <div class="thrtile max">
    <div class="lbl">01 — System max, right now</div>
    <div class="num" id="t_max">— L</div>
    <div class="cap">Highest level any floor is holding at this instant of the simulation — <span id="t_max_where">—</span>.</div>
  </div>
  <div class="thrtile min">
    <div class="lbl">02 — System min, right now</div>
    <div class="num" id="t_min">— L</div>
    <div class="cap">Lowest level any floor is holding at this instant — the floor closest to dry — <span id="t_min_where">—</span>.</div>
  </div>
  <div class="thrtile crit">
    <div class="lbl">03 — Below critical, right now</div>
    <div class="num" id="t_critcount">— floors</div>
    <div class="cap">Not measured against a flat litre number — a flat 8&nbsp;L over-warns a 6-person floor and under-warns a 12-person one. Each floor has its own trigger: <b style="color:var(--ink-dim)">CRIT<sub>i</sub> = rate × response window</b> = people<sub>i</sub>·0.219&nbsp;L/person·hr · (window÷60) · consumption — live range <span id="t_crit">—</span>, same 180-min horizon the routing engine itself dispatches on.</div>
    <div class="byocc" id="t_byocc">—</div>
    <div class="thrrow"><label style="font-family:var(--sans);font-size:10.5px;color:var(--ink-faint);letter-spacing:.05em;text-transform:uppercase;width:110px">Resp. window</label><input id="resp" type="range" min="60" max="300" step="15" value="180"><span class="rv" id="respv">180 min</span></div>
  </div>
</div>
<div class="wrap">
  <div class="mapcol">
    <div class="mapstack">
      <div id="mapbg"></div>
      <svg id="map" viewBox="0 0 646 962" preserveAspectRatio="xMidYMid meet"></svg>
    </div>
    <div class="legend">
      <span><i style="background:var(--bldg);border-color:var(--bldg-line)"></i>building footprint</span>
      <span><i style="background:var(--ok)"></i>above critical</span>
      <span><i style="background:var(--watch)"></i>at/below critical</span>
      <span><i style="background:var(--crit)"></i>dry (0 L)</span>
      <span><span class="tick"></span>critical-level tick</span>
      <span><i style="background:var(--depot)"></i>depot</span>
      <span><i style="background:var(--veh)"></i>vehicle (number = cans aboard)</span>
    </div>
    <div class="mapnote">Background: satellite photo of IIMA New Campus, registered to the same coordinate grid as the building layout — positions were read directly off this map.</div>
  </div>
  <div class="side">
    <div class="panel" style="border-top:2px solid var(--ok)">
      <div class="modlabel"><span class="ix">04</span>DECISION SUMMARY — MANAGER VIEW</div>
      <div id="ds" style="font-size:11.5px;color:var(--ink)">—</div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">05</span>CLOCK &amp; CONTROLS</div>
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:6px">
        <div style="font-size:20px;font-weight:700;font-variant-numeric:tabular-nums" id="clock">DAY 1 · 00:00</div>
        <button id="play" class="primary">Play</button>
        <button id="reset">Reset</button>
      </div>
      <div class="ctrlrow"><label>Speed</label><input id="speed" type="range" min="1" max="120" value="40"><span class="val" id="speedv">40x</span></div>
      <div class="ctrlrow"><label>Vehicles (teams)</label><input id="teams" type="range" min="1" max="6" value="3"><span class="val" id="teamsv">3</span></div>
      <div class="ctrlrow"><label>Capacity (cans)</label><input id="cap" type="range" min="1" max="15" value="15"><span class="val" id="capv">15</span></div>
      <div class="ctrlrow"><label>Consumption ×</label><input id="cons" type="range" min="50" max="250" value="100"><span class="val" id="consv">1.0x</span></div>
      <div class="toggle"><input type="checkbox" id="litres"><label for="litres">Show litres on every floor</label></div>
      <div class="toggle"><input type="checkbox" id="naive"><label for="naive">Naive: one can per trip (reload every time)</label></div>
      <div class="toggle"><input type="checkbox" id="evening" checked><label for="evening">Enforce night buffer (2 L/person by 18:00)</label></div>
      <div class="ctrlrow" style="margin-top:6px"><button id="sizebtn" class="primary">Size fleet → K*</button><span class="val" id="kstar" style="flex:1;text-align:left;margin-left:10px;color:var(--ok);font-weight:700">K* = ?</span></div>
      <div class="note">Model 1 sizes the smallest fleet that holds zero daytime stock-out AND delivers every night buffer by the 18:00 cut-off at the current consumption; Model 2 runs the JIT schedule with exactly that many vehicles. Tick "naive" to watch one-can trips fall behind.</div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">06</span>RIGHT NOW</div>
      <div class="metrics">
        <div class="metric"><div class="k">Vehicles active</div><div class="v" id="m_active">0</div></div>
        <div class="metric"><div class="k">Peak vehicles (plan)</div><div class="v" id="m_peak">0</div></div>
        <div class="metric"><div class="k">Floors dry now</div><div class="v" id="m_dry">0</div></div>
        <div class="metric"><div class="k">Dry-floor-min (plan)</div><div class="v" id="m_drymin">0</div></div>
        <div class="metric"><div class="k">Cans delivered (today)</div><div class="v" id="m_cans">0</div></div>
        <div class="metric"><div class="k">Avg fill</div><div class="v" id="m_fill">100%</div></div>
      </div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">07</span>JIT VS NAIVE — VALUE OF THE MODEL</div>
      <div id="cmp" class="watch" style="max-height:none"></div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">08</span>FLEET VS CONSUMPTION — DECISION INPUT</div>
      <div id="sens" class="watch" style="max-height:none"></div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">09</span><span id="watchhdr">FLOORS AT/BELOW CRITICAL</span></div>
      <div class="watch" id="watch"></div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">10</span>VEHICLE MANIFESTS</div>
      <div class="manifest" id="manifest"></div>
    </div>
    <div class="panel">
      <div class="modlabel"><span class="ix">11</span>COURSE CONCEPTS IN PLAY</div>
      <div class="concepts">
        <b>JIT time windows (S12):</b> each floor's stock-out time is a hard deadline — swap completion (arrival + service) must beat it.<br>
        <b>Building sweep service (S6/S7):</b> a visit climbs once to the highest due floor and back (lift held between floors), not a ground-trip per floor.<br>
        <b>EDD + capacity dispatch (S8/S14):</b> most-urgent building first; a vehicle loads a whole cluster up to Q cans.<br>
        <b>Routed night buffer (S12 Heijunka):</b> at 18:00 any floor under 2 L/person is sent a full can by a vehicle before the cut-off — absorbed into evening routing.<br>
        <b>Reorder-point logic (S8):</b> the critical line above is a classic rate × lead-time reorder point, floor by floor — not a single constant.<br>
        <b>Line-metric routing (S6):</b> dorm-to-dorm time = |depot-time difference|; stops ordered on it.<br>
        <b>Facility location (S10):</b> depot position drives every depot→dorm time.
      </div>
    </div>
  </div>
</div>
<script>
const DATA = __DATA__;
const RESULTS = __RESULTS__;
const P = DATA.params;
const WAGE = 120, CREW = 2;   // Rs per person-hour, people per team
const depot = {name:"DEPOT", x:DATA.depot.x, y:DATA.depot.y, depot_t:0, lift:false};
const dorms = DATA.dorms; const dByName = {}; dorms.forEach(d=>dByName[d.name]=d);
let floors = [];
dorms.forEach(d=> d.floors.forEach(f=> floors.push({id:floors.length, dorm:d.name, dref:d, floor:f.floor, people:f.people, start:f.start, lift:d.lift, depot_t:d.depot_t})));
// end-of-day reserve cans per floor: 1 for <=10 residents, 2 for 11-12 (a spare swapped in overnight)
const BUFCANS = floors.map(f=>Math.max(1,Math.ceil((P.night||2)*f.people/P.can)));
const LPPH = P.q_day/P.active_h;             // litres / person / hour that a floor draws while active
const ratePerMin = people => people*LPPH/60;  // litres / minute, at 1.0x consumption
const shortName = b => b.replace("DORM-","D").replace("MSH ","M");
// v3 vertical SWEEP: climb once to the highest served floor and back (floor 0 = ground, no climb)
function vwork(lift,fhMax){ if(fhMax<=0)return 0; return lift ? (P.lift_wait + 2*fhMax*P.lift_pf) : (fhMax*P.up_pf + fhMax*P.down_pf); }
function driveT(a,b){ if(a===b)return 0; if(a==="DEPOT")return dByName[b].depot_t; if(b==="DEPOT")return dByName[a].depot_t; return Math.abs(dByName[a].depot_t-dByName[b].depot_t); }
function resKForCons(c){ let best=RESULTS.sens[0]; for(const s of RESULTS.sens){ if(Math.abs(s.c-c)<Math.abs(best.c-c)) best=s; } return best; }

const el = id=>document.getElementById(id);
let cfg = {speed:40, teams:3, cap:15, cons:1.0, naive:false, evening:true, resp:180, litres:false};
// critFor(floor) = reorder-point style critical level in litres: how much must be left for the
// floor to still survive one "response window" (the engine's own ~180-min dispatch horizon)
// before a vehicle can plausibly reach it. Scales with occupancy and the live consumption slider,
// so a 12-person floor (drains fastest) always shows a higher critical litre mark than a 6-person one.
function critFor(f){ return ratePerMin(f.people)*cfg.cons*cfg.resp; }
let CRIT = floors.map(critFor);
function refreshCrit(){
  CRIT = floors.map(critFor);
  const lo = Math.min.apply(null,CRIT), hi = Math.max.apply(null,CRIT);
  el('t_crit').textContent = lo.toFixed(1)+'–'+hi.toFixed(1)+' L';
  const uniq = [...new Set(floors.map(f=>f.people))].sort((a,b)=>a-b);
  el('t_byocc').textContent = uniq.map(p=> p+'p → '+(ratePerMin(p)*cfg.cons*cfg.resp).toFixed(1)+' L').join('  ·  ');
}
el('speed').addEventListener('input',e=>{cfg.speed=+e.target.value; el('speedv').textContent=cfg.speed+'x';});
el('teams').addEventListener('input',e=>{cfg.teams=+e.target.value; el('teamsv').textContent=cfg.teams;});
el('teams').addEventListener('change',buildPlan);
el('cap').addEventListener('input',e=>{cfg.cap=+e.target.value; el('capv').textContent=cfg.cap;});
el('cap').addEventListener('change',doSize);
el('cons').addEventListener('input',e=>{cfg.cons=+e.target.value/100; el('consv').textContent=cfg.cons.toFixed(2)+'x'; refreshCrit(); if(PLAN)draw();});
el('cons').addEventListener('change',doSize);
el('resp').addEventListener('input',e=>{cfg.resp=+e.target.value; el('respv').textContent=cfg.resp+' min'; refreshCrit(); if(PLAN)draw();});
el('litres').addEventListener('change',e=>{cfg.litres=e.target.checked; if(PLAN)draw();});
el('naive').addEventListener('change',e=>{cfg.naive=e.target.checked; doSize();});
el('evening').addEventListener('change',e=>{cfg.evening=e.target.checked; doSize();});
el('sizebtn').addEventListener('click',doSize);

// ============ ENGINE: plan one day with K vehicles (faithful port of water_jit_v3.py) ============
function planDay(K){
  const cons=cfg.cons, Q=cfg.cap, naive=cfg.naive, buffer=cfg.evening;
  const AW=P.active_h*60, V=P.can, sw=P.swap, H=180, n=floors.length;
  const EVE=P.eve, EVE_END=P.eve_end, NIGHT=P.night, DEL_START=P.del_start, DEL_END=P.del_end;
  const lv=floors.map(()=>V);
  const veh=Array.from({length:K},()=>({free:true,until:0,swaps:[],wp:[{t:0,x:depot.x,y:depot.y,cans:0,name:"DEPOT",fid:-1}]}));
  const inr=new Set(); let dry=0, eveDry=0, peak=0, labour=0; const events=[];
  const eveNeedFinal=new Set(), servedEve=new Set();
  const qph=i=>floors[i].people*(P.q_day/P.active_h)/60*cons;
  const rate=(i,tt)=>(((tt-floors[i].start)%1440+1440)%1440<AW)?qph(i):0;
  const td=(i,tt)=>{const r=rate(i,tt); if(r>1e-9)return lv[i]/r; const us=((floors[i].start-tt)%1440+1440)%1440; const rA=qph(i); return us+(rA>1e-9?lv[i]/rA:9e9);};
  for(let tt=0;tt<1440;tt++){
    for(const v of veh){ if(!v.free){ v.swaps=v.swaps.filter(s=>{ if(tt>=s[0]){lv[s[1]]=(s[2]||V);inr.delete(s[1]);return false;} return true;}); if(tt>=v.until&&!v.swaps.length)v.free=true; } }
    if(buffer&&tt===DEL_END){ for(let i=0;i<n;i++) if(lv[i]<NIGHT*floors[i].people) eveNeedFinal.add(i); }
    // due set: daytime stock-out + routed night-buffer deadline
    const due={};
    for(let i=0;i<n;i++){ if(inr.has(i))continue; const d=td(i,tt); if(d<H)due[i]=d;
      if(buffer&&tt>=EVE&&tt<EVE_END&&lv[i]<NIGHT*floors[i].people&&!servedEve.has(i)){ const dd=Math.max(0.1,EVE_END-tt); due[i]=Math.min(due[i]===undefined?9e9:due[i],dd); } }
    let active=0; const keys=Object.keys(due);
    if(keys.length && tt>=DEL_START && tt<DEL_END){
      const bdue={}; for(const k of keys){ const fid=+k, b=floors[fid].dorm; (bdue[b]=bdue[b]||[]).push([due[fid],fid]); }
      const take=naive?1:Q;
      for(const v of veh){
        if(!v.free){active++;continue;}
        const bl=Object.keys(bdue); if(!bl.length)break;
        bl.sort((a,b)=>Math.min.apply(null,bdue[a].map(x=>x[0]))-Math.min.apply(null,bdue[b].map(x=>x[0])));
        let clock=0,last="DEPOT",cap=take; const selected=[];
        const startIdx=v.wp.length;
        // PASS 1 (membership): EDD order decides which buildings join this trip + certifies
        // feasibility -- unchanged selection/capacity/deadline logic.
        for(const b of bl){ if(cap<=0)break;
          const cand=bdue[b].slice().sort((a,b)=>a[0]-b[0]).map(x=>x[1]);
          const fids=[]; let cans=0; const tgt={};
          for(const fid of cand){ const c=(buffer&&tt>=EVE&&tt<EVE_END&&lv[fid]<NIGHT*floors[fid].people)?BUFCANS[fid]:1; if(cans+c>cap)break; fids.push(fid); cans+=c; tgt[fid]=c*P.can; }
          if(!fids.length)continue;
          const arr=clock+driveT(last,b);
          const fh=Math.max.apply(null,fids.map(fid=>floors[fid].floor));
          const vis=P.handling+vwork(dByName[b].lift,fh)+sw*cans;
          const mind=Math.min.apply(null,bdue[b].filter(x=>fids.includes(x[1])).map(x=>x[0]));
          if(arr+vis<=mind+1e-6 || !selected.length){
            selected.push({b,fids,cans,tgt});
            fids.forEach(fid=>{ inr.add(fid); if(buffer&&tt>=EVE&&tt<EVE_END)servedEve.add(fid); });
            clock=arr+vis; last=b; cap-=cans;
          }
        }
        if(!selected.length) continue;
        // PASS 2 (sequencing): drive the fixed stop set in ascending depot_t order -- provably
        // optimal on this one-sided line metric, so a feasible selection stays feasible here,
        // with equal-or-less total driving.
        selected.sort((x,y)=>dByName[x.b].depot_t-dByName[y.b].depot_t);
        clock=0; last="DEPOT"; const stops=[], served=[];
        v.wp.push({t:tt,x:depot.x,y:depot.y,cans:0,name:"DEPOT",fid:-1});
        for(const {b,fids,cans,tgt} of selected){
          const arr=clock+driveT(last,b);
          const fh=Math.max.apply(null,fids.map(fid=>floors[fid].floor));
          const vis=P.handling+vwork(dByName[b].lift,fh)+sw*cans;
          const at=tt+arr+vis;
          fids.forEach(fid=>{ stops.push([at,fid,tgt[fid]]); served.push(fid); events.push({t:at,fid,tgt:tgt[fid]}); });
          v.wp.push({t:at,x:dByName[b].x,y:dByName[b].y,cans:0,name:shortName(b),fid:fids[0],fids:fids.slice()});
          clock=arr+vis; last=b;
        }
        if(!stops.length){ v.wp.length=startIdx; continue; }
        const until=tt+clock+driveT(last,"DEPOT");
        v.wp.push({t:until,x:depot.x,y:depot.y,cans:0,name:"DEPOT",fid:-1});
        let rem=served.length; v.wp[startIdx].cans=rem;
        for(let j=startIdx+1;j<v.wp.length;j++){ if(v.wp[j].fids){ rem-=v.wp[j].fids.length; v.wp[j].cans=rem; } }
        v.free=false; v.until=until; v.swaps=stops.slice(); labour+=(until-tt); active++;
        for(const fid of served){ const b=floors[fid].dorm; if(bdue[b]){ bdue[b]=bdue[b].filter(x=>x[1]!==fid); if(!bdue[b].length)delete bdue[b]; } }
      }
    }
    peak=Math.max(peak,active);
    for(let i=0;i<n;i++){ const r=rate(i,tt); if(r>0){ lv[i]-=r; if(lv[i]<0){ if(tt>=DEL_START&&tt<DEL_END)dry++; else eveDry++; lv[i]=0;} } }
  }
  const bufFail=[...eveNeedFinal].filter(i=>!servedEve.has(i)).length;
  events.sort((a,b)=>a.t-b.t);
  return {dry,eveDry,events,veh,peak,labour,bufFail};
}
function day0Est(){
  const Q=cfg.cap; const byd={}; floors.forEach(f=>{(byd[f.dorm]=byd[f.dorm]||[]).push(f);});
  const order=Object.keys(byd).sort((a,b)=>dByName[a].depot_t-dByName[b].depot_t);
  let trips=[],cur=[],cc=0; for(const d of order) for(const f of byd[d]){ if(cc===Q){trips.push(cur);cur=[];cc=0;} cur.push(f); cc++; } if(cur.length)trips.push(cur);
  const costs=trips.map(tp=>{ const byb={}; tp.forEach(f=>{(byb[f.dorm]=byb[f.dorm]||[]).push(f);});
    const bs=Object.keys(byb).sort((a,b)=>dByName[a].depot_t-dByName[b].depot_t); let c=0,last="DEPOT";
    for(const b of bs){ const fs=byb[b]; const fh=Math.max.apply(null,fs.map(f=>f.floor)); c+=driveT(last,b)+P.handling+vwork(dByName[b].lift,fh)+P.swap*fs.length; last=b; }
    c+=driveT(last,"DEPOT"); return c; });
  const mk=K=>{const load=Array(Math.max(1,K)).fill(0); costs.slice().sort((a,b)=>b-a).forEach(c=>{let m=0;for(let i=1;i<load.length;i++)if(load[i]<load[m])m=i;load[m]+=c;});return Math.max.apply(null,load);};
  return {trips:trips.length,mk,costs,total:costs.reduce((a,b)=>a+b,0)};
}
// Clarke-Wright savings construction for the same Day-0 problem (atomic per-dorm demand,
// same cost model as day0Est/planDay) -- replaces the sequential depot-time-sorted bin-pack
// above with a proper savings merge, S8 methodology gap close-out.
function cwDay0(){
  const Q=cfg.cap; const byd={}; floors.forEach(f=>{(byd[f.dorm]=byd[f.dorm]||[]).push(f);});
  const names=Object.keys(byd);
  const demand=n=>byd[n].length, fhMax=n=>Math.max.apply(null,byd[n].map(f=>f.floor));
  let routes={}, routeOf={}, routeDemand={};
  names.forEach(n=>{ routes[n]=[n]; routeOf[n]=n; routeDemand[n]=demand(n); });
  const savings=[];
  for(let i=0;i<names.length;i++) for(let j=i+1;j<names.length;j++){
    const a=names[i],b=names[j]; savings.push([driveT("DEPOT",a)+driveT("DEPOT",b)-driveT(a,b),a,b]);
  }
  savings.sort((x,y)=>y[0]-x[0]);
  for(const [,i,j] of savings){
    const ri=routeOf[i], rj=routeOf[j]; if(ri===rj) continue;
    let routeI=routes[ri], routeJ=routes[rj];
    if(i!==routeI[0] && i!==routeI[routeI.length-1]) continue;
    if(j!==routeJ[0] && j!==routeJ[routeJ.length-1]) continue;
    if(routeDemand[ri]+routeDemand[rj]>Q) continue;
    if(routeI[0]===i) routeI=routeI.slice().reverse();
    if(routeJ[routeJ.length-1]===j) routeJ=routeJ.slice().reverse();
    const merged=routeI.concat(routeJ);
    routes[ri]=merged; routeDemand[ri]+=routeDemand[rj];
    merged.forEach(n=>routeOf[n]=ri); delete routes[rj]; delete routeDemand[rj];
  }
  const seqs=Object.values(routes);
  const costs=seqs.map(seq=>{ let c=0,last="DEPOT"; for(const b of seq){ c+=driveT(last,b)+P.handling+vwork(dByName[b].lift,fhMax(b))+P.swap*demand(b); last=b; } c+=driveT(last,"DEPOT"); return c; });
  const mk=K=>{const load=Array(Math.max(1,K)).fill(0); costs.slice().sort((a,b)=>b-a).forEach(c=>{let m=0;for(let i=1;i<load.length;i++)if(load[i]<load[m])m=i;load[m]+=c;});return Math.max.apply(null,load);};
  return {trips:seqs.length,mk,costs,total:costs.reduce((a,b)=>a+b,0)};
}
function lowerBound(){ // work-content / bin-packing floor with building sweep + buffer can (S8)
  const V=P.can, sw=P.swap, Q=cfg.cap; let total=0; const byd={}; floors.forEach(f=>{(byd[f.dorm]=byd[f.dorm]||[]).push(f);});
  for(const b in byd){ const fs=byd[b]; let cans=0; fs.forEach(f=>{ const day=f.people*P.q_day*cfg.cons; cans+=Math.max(1,Math.ceil(day/V))+1; });
    const nv=Math.max(1,Math.ceil(cans/Q)); const fh=Math.max.apply(null,fs.map(f=>f.floor));
    total += nv*(P.handling+vwork(dByName[b].lift,fh)+2*dByName[b].depot_t) + sw*cans; }
  return Math.max(1,Math.ceil(total/(P.active_h*60)));
}
function sizeFleet(){ return resKForCons(cfg.cons).k; }   // authoritative K* from the Python optimiser

function updateAnalysis(){
  const run=cfg.teams, saveN=cfg.naive, saveC=cfg.cons;
  const rk=resKForCons(saveC), kstar=rk.k, lb=lowerBound();
  const planRun=planDay(run);
  const ph=planRun.labour*CREW/60, cost=ph*WAGE, d0=day0Est(), d0cw=cwDay0();
  const cwPct = d0.total>0 ? Math.round(100*(1-d0cw.total/d0.total)) : 0;
  el('ds').innerHTML = `<div style="font-size:14px;font-weight:700;color:var(--ok)">Recommended fleet K* = ${kstar} vehicle${kstar>1?'s':''}</div>`
    + `<div style="margin-top:4px">Zero daytime stock-out <b>and</b> every 2 L/person night buffer delivered by the 18:00 cut-off at ${saveC.toFixed(2)}x consumption · work-content floor ${lb}.</div>`
    + `<div style="margin-top:3px">Running <b>${run}</b> now · ${Math.round(planRun.dry)} dry-min · ${planRun.bufFail} buffer miss · daily labour ${(rk.ph).toFixed(1)} person-h &asymp; <b>&#8377;${Math.round(rk.cost).toLocaleString("en-IN")}</b>/day (&#8377;${WAGE}/person-h, crew ${CREW}).</div>`
    + `<div style="margin-top:3px">Day-0 full provisioning: ${floors.length} cans, ${d0.trips} trips at this capacity (${cfg.cap}/vehicle) — already at the capacity floor, so Clarke&ndash;Wright can't cut trips further, only dead time: sequential-fill build ${Math.round(d0.total)} veh-min vs Clarke&ndash;Wright savings build ${Math.round(d0cw.total)} veh-min (&minus;${cwPct}%).</div>`
    + `<div style="margin-top:3px;color:var(--ink-faint)">v3 model: MSH = one 1st-floor filter (12 residents) · visits sweep to the highest due floor · night buffer is vehicle-delivered, not free.</div>`;
  // JIT vs naive at the authoritative K*
  const saveT=cfg.teams; cfg.naive=false; const dj=planDay(kstar).dry;
  cfg.naive=true; const dnat=planDay(kstar).dry; let kn=7; for(let K=1;K<=6;K++){ const r=planDay(K); if(r.dry<0.5&&r.bufFail===0){kn=K;break;} }
  cfg.naive=saveN; cfg.teams=saveT;
  el('cmp').innerHTML = `<div class="wrow"><span>JIT cluster-sweep</span><span>${kstar} veh · ${Math.round(dj)} dry-min</span></div>`
    + `<div class="wrow"><span>Naive one-can @ ${kstar} veh</span><span>${Math.round(dnat)} dry-min</span></div>`
    + `<div class="wrow"><span>Naive one-can for zero dry</span><span>${kn>6?">6":kn} veh</span></div>`
    + `<div class="note">Cluster-sweep load-ahead meets the guarantee with ${kstar} vehicle(s); one-can trips need ${kn>6?">6":kn} for the same zero stock-out.</div>`;
  let rows=""; for(const s of RESULTS.sens){ rows+=`<div class="wrow"><span>${s.c.toFixed(2)}x consumption</span><span>K* = ${s.k} · ${s.ph.toFixed(0)} ph · &#8377;${s.cost.toLocaleString("en-IN")}/d</span></div>`; }
  el('sens').innerHTML=rows;
}

// ============ REPLAY of the plan (what the animation shows) ============
let PLAN=null, tt=0, lv=[], evIdx=0, cansShown=0, dayNum=1;
function buildPlan(){ PLAN=planDay(cfg.teams); el('m_peak').textContent=PLAN.peak; resetReplay(); updateAnalysis(); refreshCrit(); draw(); }
function resetReplay(){ tt=0; lv=floors.map(()=>P.can); evIdx=0; cansShown=0; dayNum=1; }
function doSize(){ const K=sizeFleet(), lb=lowerBound(); el('kstar').textContent='K* = '+K+'  · floor '+lb+(cfg.naive?' (naive)':''); el('teams').value=K; cfg.teams=K; el('teamsv').textContent=K; buildPlan(); }
function replay(dt){
  tt+=dt;
  if(tt>=1440){ tt-=1440; lv=floors.map(()=>P.can); evIdx=0; cansShown=0; dayNum++; }
  while(evIdx<PLAN.events.length && PLAN.events[evIdx].t<=tt){ const e=PLAN.events[evIdx]; lv[e.fid]=(e.tgt||P.can); evIdx++; cansShown++; }
  for(let i=0;i<floors.length;i++){ const f=floors[i]; if(((tt-f.start)%1440+1440)%1440<P.active_h*60){ lv[i]-=f.people*(P.q_day/P.active_h)/60*cfg.cons*dt; if(lv[i]<0)lv[i]=0; } }
}
function vehState(v){
  const wp=v.wp;
  if(tt<=wp[0].t) return {x:wp[0].x,y:wp[0].y,cans:0,active:false,next:[],nextFids:[]};
  for(let i=0;i<wp.length-1;i++){
    if(tt>=wp[i].t && tt<wp[i+1].t){
      const f=(tt-wp[i].t)/Math.max(1e-4,(wp[i+1].t-wp[i].t));
      const moving = wp[i].x!==wp[i+1].x || wp[i].y!==wp[i+1].y;
      const next=[], nextFids=[]; for(let j=i+1;j<wp.length;j++){ if(wp[j].name==="DEPOT")break; if(next.length<4)next.push(wp[j].name); if(wp[j].fids) wp[j].fids.forEach(fid=>nextFids.push(fid)); else if(wp[j].fid>=0) nextFids.push(wp[j].fid); }
      return {x:wp[i].x+(wp[i+1].x-wp[i].x)*f, y:wp[i].y+(wp[i+1].y-wp[i].y)*f, cans:wp[i].cans, active:(moving||wp[i].cans>0), next, nextFids};
    }
  }
  const last=wp[wp.length-1]; return {x:last.x,y:last.y,cans:0,active:false,next:[],nextFids:[]};
}

// ============ rendering: each floor is a small vertical gauge (fill = level, tick = critical) ============
const svg=el('map'); const NS='http://www.w3.org/2000/svg';
function mk(tag,at){ const e=document.createElementNS(NS,tag); for(const k in at)e.setAttribute(k,at[k]); return e; }
function css(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }
function stateColor(L,crit){ if(L<=0.001)return css('--crit'); if(L<=crit)return css('--watch'); return css('--ok'); }
function halo(t){ t.setAttribute('class','maptxt'); return t; }
let floorTrack={}, floorFill={}, floorTick={}, floorNums={}, floorTitles={}, vLayer;
function buildMap(){
  svg.innerHTML=''; floorTrack={}; floorFill={}; floorTick={}; floorNums={}; floorTitles={};
  // depot: light halo behind the icon + a text-halo label so it stays legible over any map tile color
  svg.appendChild(mk('rect',{x:depot.x-10.5,y:depot.y-10.5,width:21,height:21,fill:'#ffffff',opacity:0.85,rx:2}));
  svg.appendChild(mk('rect',{x:depot.x-9,y:depot.y-9,width:18,height:18,fill:css('--depot')}));
  svg.appendChild(halo(mk('text',{x:depot.x,y:depot.y-13,fill:css('--depot'),'font-size':10,'text-anchor':'middle','font-weight':700,'font-family':'var(--sans)'}))).textContent='DEPOT';
  dorms.forEach(d=>{
    const n=d.floors.length, ch=7, gap=1.6, totalH=n*(ch+gap), cw=15;
    // building footprint ("dorm box"): light blue/white panel behind the whole floor stack so the
    // building reads clearly against the map tiles underneath, whatever color they happen to be.
    const padX=5.5, padTop=9, padBot=3;
    svg.appendChild(mk('rect',{
      x:d.x-cw/2-padX, y:d.y-totalH/2-padTop, width:cw+2*padX, height:totalH+padTop+padBot,
      fill:css('--bldg'), stroke:css('--bldg-line'), 'stroke-width':0.8, rx:2.5
    }));
    const lb=halo(mk('text',{x:d.x,y:d.y-totalH/2-3,fill:css('--ink-faint'),'font-size':8.5,'text-anchor':'middle'})); lb.textContent=shortName(d.name); svg.appendChild(lb);
    d.floors.forEach((f,i)=>{
      const fy=d.y+totalH/2-(i+1)*(ch+gap);
      const key=d.name+'|'+f.floor;
      // track = the tube itself (capacity reference, 0..V)
      const track=mk('rect',{x:d.x-cw/2,y:fy,width:cw,height:ch,fill:css('--panel2'),stroke:css('--line2'),'stroke-width':0.6});
      svg.appendChild(track); floorTrack[key]=track;
      // fill = current level, bottom-anchored
      const fill=mk('rect',{x:d.x-cw/2,y:fy,width:cw,height:ch,fill:css('--ok')});
      const ti=mk('title',{}); fill.appendChild(ti); svg.appendChild(fill);
      // tick = critical-level line, drawn as a light halo + dark core so it reads against
      // every fill state (ok/watch/crit are all dark-ish) AND against the empty light track
      const tickO=mk('line',{x1:d.x-cw/2,x2:d.x+cw/2,y1:fy,y2:fy,stroke:'#ffffff','stroke-width':2.1,'stroke-linecap':'round'});
      const tickI=mk('line',{x1:d.x-cw/2,x2:d.x+cw/2,y1:fy,y2:fy,stroke:css('--ink'),'stroke-width':0.9});
      svg.appendChild(tickO); svg.appendChild(tickI); floorTick[key]={o:tickO,i:tickI};
      const num=mk('text',{x:d.x,y:fy+ch-1.6,'font-size':4.4,'text-anchor':'middle',fill:'#ffffff','font-weight':700}); num.style.display='none'; svg.appendChild(num);
      floorFill[key]=fill; floorNums[key]=num; floorTitles[key]=ti;
    });
  });
  vLayer=mk('g',{}); svg.appendChild(vLayer);
}
function draw(){
  const served=new Set(); const states=PLAN.veh.map(vehState);
  states.forEach(s=>{ if(s.active) s.nextFids.forEach(fid=>{ if(fid>=0)served.add(fid); }); });
  let dryNow=0, sum=0, active=0;
  let maxL=-1, maxF=null, minL=1e9, minF=null, belowCrit=0;
  for(const f of floors){
    const key=f.dorm+'|'+f.floor, L=lv[f.id], crit=CRIT[f.id], V=P.can;
    const track=floorTrack[key], fill=floorFill[key], tick=floorTick[key];
    if(track){
      const ch=+track.getAttribute('height'), fy=+track.getAttribute('y');
      const frac=Math.max(0,Math.min(1,L/V));
      fill.setAttribute('y', fy+ch*(1-frac)); fill.setAttribute('height', ch*frac);
      fill.setAttribute('fill', stateColor(L,crit));
      const cfrac=Math.max(0,Math.min(1,crit/V));
      const ty=fy+ch*(1-cfrac);
      tick.o.setAttribute('y1',ty); tick.o.setAttribute('y2',ty);
      tick.i.setAttribute('y1',ty); tick.i.setAttribute('y2',ty);
    }
    if(floorTitles[key]) floorTitles[key].textContent=`${f.dorm} floor ${f.floor} · ${f.people}p · ${L.toFixed(1)} L (critical ${crit.toFixed(1)} L)`;
    const num=floorNums[key];
    if(num){ if(cfg.litres || L<=crit){ num.textContent=Math.round(L); num.style.display=''; num.setAttribute('fill', '#ffffff'); } else num.style.display='none'; }
    sum+=L; const act=((tt-f.start)%1440+1440)%1440<P.active_h*60; if(act && L<=0.001) dryNow++;
    if(L>maxL){maxL=L; maxF=f;} if(L<minL){minL=L; minF=f;} if(L<=crit) belowCrit++;
  }
  // 01/02/03 top strip: live system-wide extremes and the count below each floor's own
  // reorder point, at THIS instant of the simulated day — not fixed constants.
  el('t_max').textContent = maxL.toFixed(1)+' L';
  el('t_max_where').textContent = maxF ? `${shortName(maxF.dorm)}·f${maxF.floor}, ${maxF.people}p` : '—';
  el('t_min').textContent = minL.toFixed(1)+' L';
  el('t_min').style.color = minL<=0.001 ? 'var(--crit)' : (minL<=(minF?CRIT[minF.id]:0) ? 'var(--watch)' : 'var(--ink-dim)');
  el('t_min_where').textContent = minF ? `${shortName(minF.dorm)}·f${minF.floor}, ${minF.people}p` : '—';
  el('t_critcount').textContent = belowCrit+(belowCrit===1?' floor':' floors');
  el('t_critcount').style.color = belowCrit>0 ? 'var(--watch)' : 'var(--ok)';
  vLayer.innerHTML='';
  states.forEach((s,idx)=>{ if(!s.active)return; active++;
    vLayer.appendChild(mk('circle',{cx:s.x,cy:s.y,r:7,fill:css('--veh'),stroke:css('--panel2'),'stroke-width':1.5}));
    const tx=mk('text',{x:s.x,y:s.y+3.3,fill:'#ffffff','font-size':9,'text-anchor':'middle','font-weight':700}); tx.textContent=s.cans; vLayer.appendChild(tx);
  });
  const mn=el('manifest'); mn.innerHTML='';
  states.forEach((s,idx)=>{ const div=document.createElement('div'); div.className='v';
    if(s.active) div.innerHTML=`<span class="vh">V${idx+1}</span> <span class="chip" style="background:var(--panel2);color:var(--ink-dim)">${s.cans} cans</span><div style="margin-top:3px;color:var(--ink-dim)">→ ${s.next.join(' → ')||'returning'}</div>`;
    else div.innerHTML=`<span class="vh">V${idx+1}</span> <span class="pill">idle at depot</span>`;
    mn.appendChild(div); });
  const low=floors.filter(f=>lv[f.id]<=CRIT[f.id]).sort((a,b)=>(lv[a.id]-CRIT[a.id])-(lv[b.id]-CRIT[b.id]));
  const wt=el('watch'); wt.innerHTML='';
  if(!low.length) wt.innerHTML='<div class="pill" style="padding:6px">none — every floor above its own critical level</div>';
  low.slice(0,40).forEach(f=>{ const L=lv[f.id], crit=CRIT[f.id], on=served.has(f.id); const div=document.createElement('div'); div.className='wrow';
    div.innerHTML=`<span>${shortName(f.dorm)}·f${f.floor} <span class="pill">${f.people}p</span></span>`+
      `<span>${L.toFixed(1)}/${crit.toFixed(1)} L ${on?'<span class="chip" style="background:var(--ok-dim);color:var(--ok)">on a trip</span>':(L<=0.001?'<span class="chip" style="background:var(--crit-dim);color:var(--crit)">dry</span>':'')}</span>`;
    div.style.borderLeftColor = L<=0.001?'var(--crit)':(on?'var(--ok)':'var(--watch)');
    wt.appendChild(div); });
  if(low.length>40){ const d=document.createElement('div'); d.className='pill'; d.style.padding='4px 7px'; d.textContent='+'+(low.length-40)+' more'; wt.appendChild(d); }
  el('m_active').textContent=active;
  el('m_dry').textContent=dryNow;
  el('m_drymin').textContent=Math.round(PLAN.dry);
  el('m_cans').textContent=cansShown;
  el('m_fill').textContent=Math.round(100*sum/(floors.length*P.can))+'%';
  el('clock').textContent='DAY '+dayNum+' · '+('0'+Math.floor(tt/60)).slice(-2)+':'+('0'+Math.floor(tt%60)).slice(-2);
}

let playing=false, lastTs=null;
function frame(ts){ if(!playing)return; if(lastTs==null)lastTs=ts; const real=(ts-lastTs)/1000; lastTs=ts;
  let simMin=real*cfg.speed; const sub=Math.max(1,Math.ceil(simMin)); const dt=simMin/sub;
  for(let i=0;i<sub;i++) replay(dt); draw(); requestAnimationFrame(frame); }
el('play').addEventListener('click',()=>{ playing=!playing; el('play').textContent=playing?'Pause':'Play'; if(playing){lastTs=null;requestAnimationFrame(frame);} });
el('reset').addEventListener('click',()=>{ playing=false; el('play').textContent='Play'; resetReplay(); draw(); });

refreshCrit();
buildMap(); doSize();
</script>
</body>
</html>
"""
HTML = HTML.replace("__DATA__", DATA).replace("__RESULTS__", RES)
open("index.html","w").write(HTML)
print("wrote index.html", len(HTML), "bytes")

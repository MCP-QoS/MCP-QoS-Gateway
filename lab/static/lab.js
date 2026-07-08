/* MCP-QoS Research Laboratory — frontend.
   Vanilla JS, no build step. Consumes the /ws/telemetry frame the FastAPI backend
   broadcasts at 2 Hz and renders: a live architecture canvas with animated request dots
   (rate ∝ real per-tier throughput), rolling telemetry charts, control actions, and a
   streamed experiment console. */
'use strict';

const TIERS = ['interactive', 'batch', 'background'];
const TIER_COLOR = { interactive: '#5ad19a', batch: '#5aa8ff', background: '#9aa3b2' };
const css = getComputedStyle(document.documentElement);
const C = k => css.getPropertyValue(k).trim();

let frame = null;                 // latest telemetry frame
const hist = { p99: [], tput: [] };   // rolling series for sparklines
const HIST_N = 90;

/* ------------------------------------------------------------------ helpers */
function post(url, body) {
  return fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' },
    body: body ? JSON.stringify(body) : '{}' }).then(r => r.json()).catch(() => null);
}
const $ = id => document.getElementById(id);
const fmt = (v, d = 0) => (v == null || isNaN(v)) ? '—' : Number(v).toFixed(d);

/* ------------------------------------------------------------------ controls */
let qosOn = true;
function toggleQos() {
  qosOn = !qosOn;
  $('qosSwitch').classList.toggle('on', qosOn);
  post('/api/control/config', { qos_enabled: qosOn });
}
function startStack() {
  post('/api/stack/start', { qos: qosOn, api_concurrency: +$('capSlider').value })
    .then(() => log('· stack starting (stub + server + proxy)…', 'hd'));
}
function stopAll() { post('/api/stack/stop'); post('/api/load/stop'); post('/api/controller/stop'); }
function startLoad() {
  post('/api/load/start', { interactive: +$('lInt').value, batch: +$('lBatch').value,
    background: +$('lBg').value }).then(() => log('· load generator running', 'hd'));
}
function injectCap() {
  const v = +$('capSlider').value;
  post('/api/inject/capacity', { value: v })
    .then(() => log(`⚡ capacity shift: external_api C → ${v}`, 'hd'));
}

/* ------------------------------------------------------------------ experiments */
const EXPERIMENTS = [
  ['e8-engine', 'E8 engine', 'sim vs MVA (no backend, ~5s)'],
  ['sim-sweeps', 'Sim sweeps', 'scale / federation / isolation'],
  ['e6-model', 'E6 · G3', 'queueing-model validation'],
  ['e7-placement', 'E7 · G4', 'controller vs static (~7min)'],
  ['e8-testbed', 'E8 · G5', 'simulator vs real backend'],
  ['e9-shift', 'E9 · G6', 'adaptation under shift'],
];
function buildExpList() {
  $('expList').innerHTML = '';
  for (const [id, name, desc] of EXPERIMENTS) {
    const b = document.createElement('button');
    b.className = 'exp';
    b.innerHTML = `<span>${name}</span><small>${desc}</small>`;
    b.onclick = () => runExperiment(id, name);
    $('expList').appendChild(b);
  }
}
let expWs = null;
function runExperiment(id, name) {
  if (expWs) { log('an experiment is already running', 'fail'); return; }
  clearConsole();
  $('consoleTitle').textContent = `Experiment: ${name}`;
  $('consoleTitle').style.color = C('--accent');
  $('stopExpBtn').style.display = '';
  log(`▶ launching ${id} … (the lab stack is stopped; the experiment owns the ports)`, 'hd');
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  expWs = new WebSocket(`${proto}://${location.host}/ws/experiment/${id}`);
  expWs.onmessage = e => log(e.data);
  expWs.onclose = () => { expWs = null; $('stopExpBtn').style.display = 'none';
    loadNotebook(); };
  expWs.onerror = () => log('experiment socket error', 'fail');
}
function stopExperiment() { if (expWs) expWs.close(); }

/* ------------------------------------------------------------------ console */
function log(line, cls) {
  const pre = $('console');
  const span = document.createElement('span');
  let k = cls;
  if (!k) {
    if (/PASS|✓|✅/.test(line)) k = 'pass';
    else if (/FAIL|✗|❌|error|Error|Traceback|ABORT/.test(line)) k = 'fail';
    else if (/^===|GATE|^\s*===/.test(line)) k = 'hd';
  }
  span.className = k ? 'ln-' + k : '';
  span.textContent = line + '\n';
  pre.appendChild(span);
  pre.scrollTop = pre.scrollHeight;
}
function clearConsole() { $('console').innerHTML = ''; $('consoleTitle').textContent = 'Console';
  $('consoleTitle').style.color = C('--muted'); }

/* ------------------------------------------------------------------ canvas */
/* Fixed node graph; positions are fractions of the stage box so it scales. */
const NODES = {
  agents:   { x: .08, y: .50, w: 120, h: 96, label: 'Agents', kind: 'agents' },
  classify: { x: .34, y: .22, w: 104, h: 40, label: 'Classifier', kind: 'proxy' },
  wfq:      { x: .34, y: .42, w: 104, h: 40, label: 'WFQ', kind: 'proxy' },
  admit:    { x: .34, y: .62, w: 104, h: 40, label: 'Admission', kind: 'proxy' },
  ctrl:     { x: .34, y: .82, w: 104, h: 40, label: 'Controller', kind: 'control' },
  server:   { x: .60, y: .42, w: 104, h: 48, label: 'MCP server', kind: 'server' },
  postgres: { x: .84, y: .24, w: 108, h: 42, label: 'postgres', kind: 'backend' },
  api:      { x: .84, y: .50, w: 108, h: 42, label: 'external_api', kind: 'backend' },
  fs:       { x: .84, y: .74, w: 108, h: 42, label: 'fs', kind: 'backend' },
};
const EDGES = [
  ['agents', 'classify'], ['classify', 'wfq'], ['wfq', 'admit'], ['admit', 'server'],
  ['server', 'postgres'], ['server', 'api'], ['server', 'fs'],
  ['ctrl', 'wfq', true],   // control edges (dashed)
  ['ctrl', 'admit', true],
];
const SVG = 'http://www.w3.org/2000/svg';
let stageBox = { w: 800, h: 500 };
const nodeEls = {};
let dots = [];   // active animated request dots

function px(n) { return { x: n.x * stageBox.w, y: n.y * stageBox.h }; }
function nodeCenter(id) { const n = NODES[id]; const p = px(n); return { x: p.x, y: p.y }; }

function buildCanvas() {
  const svg = $('canvas');
  svg.innerHTML = '';
  stageBox = { w: $('stage').clientWidth, h: $('stage').clientHeight };

  // edges
  const edgeLayer = document.createElementNS(SVG, 'g');
  svg.appendChild(edgeLayer);
  for (const [a, b, ctrl] of EDGES) {
    const pa = nodeCenter(a), pb = nodeCenter(b);
    const path = document.createElementNS(SVG, 'path');
    const mx = (pa.x + pb.x) / 2;
    path.setAttribute('d', `M ${pa.x} ${pa.y} C ${mx} ${pa.y}, ${mx} ${pb.y}, ${pb.x} ${pb.y}`);
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', ctrl ? C('--accent') : C('--line2'));
    path.setAttribute('stroke-width', ctrl ? '1.2' : '1.6');
    if (ctrl) path.setAttribute('stroke-dasharray', '4 4');
    path.setAttribute('opacity', ctrl ? '.5' : '.9');
    path.dataset.edge = a + '>' + b;
    edgeLayer.appendChild(path);
  }
  // dot layer above edges, nodes above that
  const dotLayer = document.createElementNS(SVG, 'g'); dotLayer.id = 'dotLayer';
  svg.appendChild(dotLayer);
  const nodeLayer = document.createElementNS(SVG, 'g');
  svg.appendChild(nodeLayer);

  for (const [id, n] of Object.entries(NODES)) {
    const p = px(n);
    const g = document.createElementNS(SVG, 'g');
    g.setAttribute('transform', `translate(${p.x - n.w / 2},${p.y - n.h / 2})`);
    g.style.cursor = 'pointer';
    const rect = document.createElementNS(SVG, 'rect');
    rect.setAttribute('width', n.w); rect.setAttribute('height', n.h);
    rect.setAttribute('rx', 9);
    rect.setAttribute('fill', kindFill(n.kind));
    rect.setAttribute('stroke', kindStroke(n.kind));
    rect.setAttribute('stroke-width', '1.2');
    g.appendChild(rect);
    const t = document.createElementNS(SVG, 'text');
    t.setAttribute('x', n.w / 2); t.setAttribute('y', n.kind === 'agents' ? 18 : n.h / 2 + 4);
    t.setAttribute('text-anchor', 'middle'); t.setAttribute('fill', C('--ink'));
    t.setAttribute('font-size', '12'); t.setAttribute('font-weight', '600');
    t.textContent = n.label; g.appendChild(t);
    const sub = document.createElementNS(SVG, 'text');
    sub.setAttribute('x', n.w / 2); sub.setAttribute('text-anchor', 'middle');
    sub.setAttribute('fill', C('--muted')); sub.setAttribute('font-size', '10');
    sub.setAttribute('y', n.h - 8); sub.dataset.sub = id;
    g.appendChild(sub);
    g.onclick = ev => showPop(id, ev);
    nodeLayer.appendChild(g);
    nodeEls[id] = { g, rect, sub };
  }
}
function kindFill(k) {
  return { agents: '#141a24', proxy: '#171226', control: '#1c1330',
    server: '#12202a', backend: '#161b12' }[k] || '#141821';
}
function kindStroke(k) {
  return { agents: '#2a3444', proxy: '#4a3a72', control: C('--accent'),
    server: '#2f5568', backend: '#3e5230' }[k] || C('--line2');
}

/* spawn animated dots along the agent→…→backend path, coloured by tier, at a rate
   proportional to that tier's measured throughput. */
const PATH_SEQ = ['agents', 'classify', 'wfq', 'admit', 'server'];
function backendFor(tier) {
  // sample by the live mix if present, else a sensible default
  const mix = frame?.state?.mix?.[tier];
  if (mix) {
    const tot = Object.values(mix).reduce((a, b) => a + b, 0) || 1;
    let r = Math.random() * tot;
    for (const [b, c] of Object.entries(mix)) { r -= c; if (r <= 0) return b; }
  }
  return tier === 'background' ? 'api' : tier === 'batch' ? 'postgres' : 'fs';
}
function spawnDot(tier) {
  const backend = backendFor(tier);
  const seq = PATH_SEQ.concat([backend]);
  dots.push({ tier, seq, i: 0, t: 0,
    speed: 0.9 + Math.random() * 0.3, color: TIER_COLOR[tier] });
}
let dotAccum = { interactive: 0, batch: 0, background: 0 };
function stepDots(dt) {
  // spawn based on rate
  for (const tier of TIERS) {
    const rate = frame?.state?.per_tier?.[tier]?.rate_rps || 0;
    dotAccum[tier] += rate * dt * 0.5;          // 0.5: show ~half the requests as dots
    while (dotAccum[tier] >= 1) { spawnDot(tier); dotAccum[tier] -= 1; }
  }
  const layer = $('dotLayer');
  if (!layer) return;
  const alive = [];
  for (const d of dots) {
    d.t += dt * d.speed * 1.1;
    while (d.t >= 1 && d.i < d.seq.length - 1) { d.t -= 1; d.i++; }
    if (d.i >= d.seq.length - 1 && d.t >= 1) { if (d.el) d.el.remove(); continue; }
    const a = nodeCenter(d.seq[d.i]), b = nodeCenter(d.seq[Math.min(d.i + 1, d.seq.length - 1)]);
    const tt = Math.min(1, d.t);
    const mx = (a.x + b.x) / 2;
    // quadratic-ish along the same curve family
    const x = (1 - tt) * (1 - tt) * a.x + 2 * (1 - tt) * tt * mx + tt * tt * b.x;
    const y = (1 - tt) * (1 - tt) * a.y + 2 * (1 - tt) * tt * (tt < .5 ? a.y : b.y) + tt * tt * b.y;
    if (!d.el) {
      d.el = document.createElementNS(SVG, 'circle');
      d.el.setAttribute('r', 3.2); d.el.setAttribute('fill', d.color);
      d.el.setAttribute('opacity', .95);
      layer.appendChild(d.el);
    }
    d.el.setAttribute('cx', x); d.el.setAttribute('cy', y);
    alive.push(d);
  }
  dots = alive.slice(-400);   // cap
}

/* ------------------------------------------------------------------ node popover */
let popId = null;
function showPop(id, ev) {
  popId = id;
  renderPop();
  const pop = $('pop');
  pop.style.display = 'block';
  const sb = $('stage').getBoundingClientRect();
  const p = px(NODES[id]);
  let left = p.x + 70, top = p.y - 20;
  if (left + 290 > sb.width) left = p.x - 290;
  pop.style.left = Math.max(6, left) + 'px';
  pop.style.top = Math.max(6, Math.min(top, sb.height - 180)) + 'px';
  ev.stopPropagation();
}
document.addEventListener('click', e => {
  if (!e.target.closest('#pop') && !e.target.closest('#canvas g')) $('pop').style.display = 'none';
});
function kv(k, v) { return `<div class="kv"><span>${k}</span><span>${v}</span></div>`; }
function renderPop() {
  if (!popId || $('pop').style.display === 'none') return;
  const st = frame?.state, n = NODES[popId];
  let html = `<h4><span class="swatch" style="background:${kindStroke(n.kind)}"></span>${n.label}</h4>`;
  if (popId === 'agents') {
    for (const t of TIERS) {
      const d = st?.per_tier?.[t];
      html += kv(t, d ? `${fmt(d.rate_rps, 1)} rps` : '—');
    }
  } else if (popId === 'classify') {
    for (const t of TIERS) html += kv(t + ' rate', fmt(st?.per_tier?.[t]?.rate_rps, 1) + ' rps');
    html += kv('backends seen', st ? Object.keys(st.per_backend || {}).length : '—');
  } else if (popId === 'wfq') {
    const w = st?.config?.weights || {};
    for (const t of TIERS) html += kv('w · ' + t, fmt(w[t], 0));
    html += kv('interactive p99', fmt(st?.per_tier?.interactive?.p99_ms, 0) + ' ms');
  } else if (popId === 'admit') {
    const g = st?.config?.gates || {};
    for (const [b, gg] of Object.entries(g))
      html += kv(b, `cap ${gg.capacity} · used ${gg.in_flight} · wait ${gg.waiting}`);
    if (!Object.keys(g).length) html += `<div class="hint">no gates yet — enable QoS &amp; send load</div>`;
  } else if (popId === 'ctrl') {
    const c = frame?.controller;
    if (c) {
      const caps = c.applied?.caps || {};
      html += kv('qos', c.applied?.qos_enabled);
      for (const [b, v] of Object.entries(caps)) html += kv('cap · ' + b, v);
      const probe = c.probe || {};
      for (const [b, p] of Object.entries(probe)) html += kv('probe · ' + b, p.phase + ' @' + p.cap);
      if (c.capacity_shift) html += kv('shift', '⚡ re-identifying');
      if (c.regime_change) html += kv('regime', 'change-point');
    } else html += `<div class="hint">controller not running</div>`;
  } else if (popId === 'server') {
    html += kv('postgres', frame?.server?.postgres ? 'connected' : 'simulated');
    html += kv('api stub', frame?.server?.api_stub ? 'connected' : 'simulated');
    html += kv('tools', (frame?.server?.tools || []).length || '—');
  } else {   // backend node
    const bmap = { postgres: 'postgres', api: 'external_api', fs: 'fs' };
    const bk = bmap[popId];
    const d = st?.per_backend?.[bk];
    const g = st?.config?.gates?.[bk];
    if (popId === 'api' && frame?.stub) {
      html += kv('concurrency C', frame.stub.concurrency);
      html += kv('in use', frame.stub.in_use);
      html += kv('waiting', frame.stub.waiting);
    }
    html += kv('rate', fmt(d?.rate_rps, 1) + ' rps');
    html += kv('mean server', fmt(d?.mean_server_ms, 1) + ' ms');
    if (g) html += kv('admission cap', g.capacity);
  }
  $('pop').innerHTML = html;
}

/* ------------------------------------------------------------------ telemetry render */
function renderFrame() {
  // stack pills
  const s = frame.stack || {};
  const names = { stub: 'stub', server: 'server', proxy: 'proxy', controller: 'controller', load: 'load' };
  $('stackpills').innerHTML = Object.entries(names).map(([k, label]) =>
    `<span class="pill"><span class="dot ${s[k] ? 'on' : 'off'}"></span>${label}</span>`).join('');

  const st = frame.state;
  const it = st?.per_tier?.interactive;
  // interactive p99
  const p99 = it?.p99_ms;
  $('intP99').textContent = p99 != null ? fmt(p99, 0) + ' ms' : '—';
  $('intP99').style.color = p99 == null ? C('--ink') : p99 <= 150 ? C('--ok') : C('--bad');
  push(hist.p99, p99);
  // throughput (sum of tiers)
  let tput = 0;
  if (st?.per_tier) for (const t of TIERS) tput += st.per_tier[t]?.rate_rps || 0;
  $('tput').textContent = st ? fmt(tput, 0) : '—';
  push(hist.tput, st ? tput : null);

  drawSpark('sparkP99', hist.p99, C('--int'), 150);
  drawSpark('sparkTput', hist.tput, C('--batch'));

  // per-tier p99 bars
  $('tierBars').innerHTML = TIERS.map(t => {
    const d = st?.per_tier?.[t];
    const v = d?.p99_ms || 0;
    const w = Math.min(100, v / 8);   // 800ms full-scale
    return `<div class="tierrow"><div class="tag"><span class="swatch" style="background:${TIER_COLOR[t]}"></span>${t.slice(0, 6)}</div>
      <div class="bar"><span style="width:${w}%;background:${TIER_COLOR[t]}"></span><em>${d ? fmt(v, 0) + 'ms' : '—'}</em></div></div>`;
  }).join('');

  // backend gate occupancy
  const gates = st?.config?.gates || {};
  const gk = Object.keys(gates);
  $('gateBars').innerHTML = gk.length ? gk.map(b => {
    const g = gates[b];
    const w = g.capacity ? Math.min(100, 100 * g.in_flight / g.capacity) : 0;
    const wcol = g.waiting > 0 ? C('--warn') : C('--batch');
    return `<div class="tierrow"><div class="tag" style="width:86px">${b}</div>
      <div class="bar"><span style="width:${w}%;background:${wcol}"></span>
      <em>${g.in_flight}/${g.capacity}${g.waiting ? ' +' + g.waiting : ''}</em></div></div>`;
  }).join('') : `<div class="hint">enable QoS &amp; send load to populate gates</div>`;

  // controller badge
  const c = frame.controller;
  const badge = $('ctrlBadge');
  if (c && frame.stack.controller) {
    const caps = c.applied?.caps || {};
    const capStr = Object.entries(caps).map(([b, v]) => `${b}:${v}`).join('  ');
    let action = c.capacity_shift ? '⚡ re-identifying capacity'
      : c.regime_change ? 'regime change → re-identify'
      : c.identifying ? 'identifying capacity…'
      : c.placement_changed ? 'placement changed' : 'holding';
    badge.style.display = 'block';
    badge.innerHTML = `<b>QPC controller</b> · ${action}<br>
      <span style="font-family:var(--mono);font-size:10.5px;color:var(--muted)">${capStr || 'no caps yet'}</span>`;
  } else badge.style.display = 'none';

  // live node sublabels
  setSub('agents', st ? fmt(tput, 0) + ' rps' : '');
  setSub('wfq', it ? 'p99 ' + fmt(it.p99_ms, 0) + 'ms' : '');
  const pg = st?.config?.gates?.postgres, ap = st?.config?.gates?.external_api;
  setSub('postgres', pg ? 'cap ' + pg.capacity : '');
  setSub('api', frame?.stub ? 'C=' + frame.stub.concurrency : '');
  setSub('ctrl', c && frame.stack.controller ? (c.probe?.postgres?.phase || '') : '');

  renderPop();
}
function setSub(id, txt) { const e = nodeEls[id]; if (e) e.sub.textContent = txt; }
function push(arr, v) { arr.push(v == null ? null : v); while (arr.length > HIST_N) arr.shift(); }

function drawSpark(id, data, color, threshold) {
  const cv = $(id); if (!cv) return;
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr;
  const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  const vals = data.filter(v => v != null);
  if (!vals.length) return;
  let max = Math.max(...vals, threshold || 0) * 1.15 || 1;
  const min = 0;
  const X = i => (i / (HIST_N - 1)) * w;
  const Y = v => h - ((v - min) / (max - min)) * (h - 4) - 2;
  if (threshold) {
    ctx.strokeStyle = 'rgba(255,120,120,.35)'; ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(0, Y(threshold)); ctx.lineTo(w, Y(threshold)); ctx.stroke();
    ctx.setLineDash([]);
  }
  // area + line
  ctx.beginPath();
  let started = false;
  data.forEach((v, i) => { if (v == null) return;
    const x = X(i - (HIST_N - data.length)), y = Y(v);
    if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y); });
  ctx.strokeStyle = color; ctx.lineWidth = 1.6; ctx.stroke();
  ctx.lineTo(X(HIST_N - 1), h); ctx.lineTo(X(HIST_N - data.length), h); ctx.closePath();
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, color + '33'); grad.addColorStop(1, color + '00');
  ctx.fillStyle = grad; ctx.fill();
}

/* ------------------------------------------------------------------ notebook */
function loadNotebook() {
  fetch('/api/results').then(r => r.json()).then(d => {
    const box = $('notebook');
    if (!d.results.length) { box.innerHTML = `<div class="hint">Saved experiment results appear here.</div>`; return; }
    box.innerHTML = d.results.slice(0, 12).map(r => {
      const m = r.meta;
      let tag = m.objective_J != null ? `J=${m.objective_J}` :
        (m.policy ? m.policy : (m.regime || ''));
      const when = new Date(r.mtime * 1000).toLocaleTimeString();
      return `<div class="kv" style="padding:2px 0"><span style="color:var(--muted)">${r.file.replace('.meta.json', '')}</span>
        <span style="font-family:var(--mono);font-size:10.5px">${tag} · ${when}</span></div>`;
    }).join('');
  }).catch(() => {});
}

/* ------------------------------------------------------------------ websocket + loop */
function connect() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws/telemetry`);
  ws.onopen = () => { $('conn').textContent = '● live'; $('conn').style.color = C('--ok'); };
  ws.onclose = () => { $('conn').textContent = '○ disconnected'; $('conn').style.color = C('--bad');
    setTimeout(connect, 1500); };
  ws.onmessage = e => { frame = JSON.parse(e.data); renderFrame(); };
}

let last = performance.now();
function animate(now) {
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (frame) stepDots(dt);
  requestAnimationFrame(animate);
}

window.addEventListener('resize', () => { buildCanvas(); });
window.addEventListener('load', () => {
  buildCanvas(); buildExpList(); loadNotebook();
  connect(); requestAnimationFrame(animate);
  setInterval(loadNotebook, 10000);
});

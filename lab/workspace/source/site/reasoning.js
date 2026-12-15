/* LEVIS workspace: reasoning-loop room. Shows RECORDED runs of the real integrated
   prototype 0.6 (LAB code, not promoted) with the pinned frozen LAB. Nothing about the
   reasoning is computed here: the page only replays and draws what the real code produced. */
{
const $ = id => document.getElementById(id);
const T = THREE;
const fmt = n => n.toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let data = null, run = null, key = '', sel = [], cur = -1, playT = 0, playing = false;
const SHELL_NAMES = ['S0 observation', 'S1 receiver', 'S2 custody', 'S3 association', 'S4 code', 'S5 mathematics', 'S6 reconciliation', 'S7 centre'];
const SHELL_PLAIN = ['takes in what was said', 'reads it into a typed form', 'checks the trusted record', 'joins evidence to the record', 'reads code', 'does the maths', 'reconciles alternatives', 'states what it can claim'];
const PRESETS = [
  ['Ambiguous words', ['L1']],
  ['Words agree with maths', ['L2', 'K1']],
  ['Two maths that disagree', ['M1', 'M2']],
  ['Clarify, then contradict', ['M1', 'C1']],
  ['Bad input beside good', ['L1', 'M5']],
  ['y pointing down', ['M2', 'M3']],
  ['Nonsense', ['X1']],
];
const radius = s => 9.2 - s * 1.12;
const R_ = v => typeof v === 'number' ? data.reasons[v] : v, X_ = v => typeof v === 'number' ? data.texts[v] : v;

/* ---------- scene: eight nested shells ---------- */
const stage = $('r-stage');
const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
stage.prepend(renderer.domElement);
const scene = new T.Scene(), cam = new T.PerspectiveCamera(36, 1, 0.1, 500);
scene.add(new T.HemisphereLight(0xffffff, 0x223038, 1.2));
const sun = new T.DirectionalLight(0xffffff, .9); sun.position.set(20, 30, 25); scene.add(sun);
const world = new T.Group(); scene.add(world);
const shellMeshes = [], rings = [];
for (let s = 0; s < 8; s++) {
  const r = radius(s);
  const m = new T.Mesh(new T.SphereGeometry(r, 48, 32), new T.MeshStandardMaterial({ color: 0x8fb8c4, transparent: true, opacity: .035, depthWrite: false, roughness: .3, side: T.DoubleSide }));
  world.add(m); shellMeshes.push(m);
  const ringGeo = new T.BufferGeometry().setFromPoints(Array.from({ length: 129 }, (_, i) => new T.Vector3(r * Math.cos(i / 64 * Math.PI), 0, r * Math.sin(i / 64 * Math.PI))));
  const ring = new T.Line(ringGeo, new T.LineBasicMaterial({ color: 0x8fb8c4, transparent: true, opacity: .28 }));
  ring.rotation.x = .35 + s * .07; ring.rotation.z = s * .21; world.add(ring); rings.push(ring);
}
const pathGroup = new T.Group(); world.add(pathGroup);
const depGroup = new T.Group(); world.add(depGroup);
const coreGroup = new T.Group(); world.add(coreGroup);
const marker = new T.Mesh(new T.SphereGeometry(.42, 24, 16), new T.MeshBasicMaterial({ color: 0xffffff }));
world.add(marker);
let yaw = .6, pitch = .32, zoom = 1, fitDist = 40, auto = true;
function place() { const d = fitDist * zoom; cam.position.set(d * Math.cos(pitch) * Math.sin(yaw), d * Math.sin(pitch), d * Math.cos(pitch) * Math.cos(yaw)); cam.lookAt(0, 0, 0); }
function resize() { const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); const v = cam.fov * Math.PI / 360, hz = Math.atan(Math.tan(v) * cam.aspect); fitDist = 9.6 / Math.sin(Math.min(v, hz)) * 1.04; place(); }
const ro2 = new ResizeObserver(resize); ro2.observe(stage);
const RULE_COL = { orbit: 0x8fb8c4, capture: 0xd8dee9, descend: 0x5e81ac, rotate: 0xe9c46a, branch: 0xb48ead, join: 0x2a9d8f, reconstruct: 0xa3be8c, collapse: 0xffffff };
let points = [];
function stepPoint(j, n, s) {
  const golden = 2.399963, y = 1 - 2 * (j + .5) / n, rr = Math.sqrt(1 - y * y), th = j * golden;
  return new T.Vector3(Math.cos(th) * rr, y, Math.sin(th) * rr).multiplyScalar(radius(s));
}
function buildPath() {
  pathGroup.clear(); points = [];
  if (!run) return;
  const n = run.trace.length;
  run.trace.forEach((st, j) => points.push(stepPoint(j, n, st[0])));
  const curve = [];
  for (let j = 0; j < points.length - 1; j++) {
    const a = points[j], b = points[j + 1];
    for (let t = 0; t < 1; t += .05) { const p = a.clone().lerp(b, t); const len = p.length(), want = (a.length() * (1 - t) + b.length() * t); curve.push(p.multiplyScalar(len ? want / len : 1)); }
  }
  if (points.length) curve.push(points[points.length - 1]);
  const line = new T.Line(new T.BufferGeometry().setFromPoints(curve), new T.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: .55 }));
  pathGroup.add(line);
  run.trace.forEach((st, j) => {
    const node = new T.Mesh(new T.SphereGeometry(.26, 16, 12), new T.MeshStandardMaterial({ color: RULE_COL[st[1]] || 0xcccccc, emissive: RULE_COL[st[1]] || 0x333333, emissiveIntensity: .25 }));
    node.position.copy(points[j]); node.userData.step = j; pathGroup.add(node);
  });
  buildCore();
}
const CUBE_COL = { 'red-cube': 0xe0503c, 'blue-cube': 0x4a7fd4 };
function buildCore() {
  coreGroup.clear();
  const c = run.center, cap = run.captured;
  const pos = { 'red-cube': new T.Vector3(-.75, 0, 0), 'blue-cube': new T.Vector3(.75, 0, 0) };
  const acc = new Set(c.accepted.map(a => a.turned)), held = new Set(c.held.map(a => a.turned));
  for (const cube of ['red-cube', 'blue-cube']) {
    const state = acc.has(cube) ? 'verified' : held.has(cube) ? 'held' : 'none';
    const mat = state === 'verified' ? new T.MeshStandardMaterial({ color: CUBE_COL[cube], roughness: .4 })
      : state === 'held' ? new T.MeshBasicMaterial({ color: 0x6b7a82, transparent: true, opacity: .5, wireframe: true })
      : new T.MeshBasicMaterial({ color: 0x39444c, transparent: true, opacity: .25, wireframe: true });
    const m = new T.Mesh(new T.BoxGeometry(.9, .9, .9), mat); m.position.copy(pos[cube]); m.userData.core = cube; m.userData.state = state; coreGroup.add(m);
    if (state === 'verified') { const halo = new T.Mesh(new T.TorusGeometry(.75, .035, 8, 40), new T.MeshBasicMaterial({ color: 0xe9c46a })); halo.position.copy(pos[cube]); halo.position.y -= .55; halo.rotation.x = Math.PI / 2; coreGroup.add(halo); }
  }
  const conflict = cap.relation === 'conflicts' || (cap.residues || []).some(r => /no common turn/.test(r));
  if (conflict) { const ring = new T.Mesh(new T.TorusKnotGeometry(1.75, .06, 160, 8, 2, 13), new T.MeshBasicMaterial({ color: 0xff3ea5 })); ring.rotation.x = Math.PI / 2; ring.userData.core = 'conflict'; coreGroup.add(ring); }
  else if ((cap.checked || []).length) { const ring = new T.Mesh(new T.TorusGeometry(1.75, .05, 8, 64), new T.MeshBasicMaterial({ color: 0xcfe3ea, transparent: true, opacity: .6 })); ring.rotation.x = Math.PI / 2; coreGroup.add(ring); }
}
function highlight(j) {
  cur = j;
  depGroup.clear();
  if (run && j >= 0) for (const i of run.trace[j][8]) depGroup.add(new T.Line(new T.BufferGeometry().setFromPoints([points[i], points[j]]), new T.LineBasicMaterial({ color: 0xe9c46a, transparent: true, opacity: .95 })));
  if (run && j >= 0 && !playing) inspectStep(j);
  shellMeshes.forEach((m, s) => { m.material.opacity = run && j >= 0 && run.trace[j][0] === s ? .16 : .035; });
  rings.forEach((r, s) => { r.material.opacity = run && j >= 0 && run.trace[j][0] === s ? .9 : .28; });
  if (run && j >= 0) marker.position.copy(points[j]);
  [...$('r-steps').children].forEach((li, k) => li.setAttribute('aria-current', k === j ? 'true' : 'false'));
  const li = $('r-steps').children[j]; if (li && playing) li.scrollIntoView({ block: 'nearest' });
  $('r-caption').innerHTML = run && j >= 0 ? `<b>Step ${j + 1} of ${run.trace.length} · ${esc(SHELL_NAMES[run.trace[j][0]])}</b> ${esc(SHELL_PLAIN[run.trace[j][0]])}` : '';
}
function loop(now) {
  if (!$('room-reasoning').hidden) {
    if (auto && !matchMedia('(prefers-reduced-motion: reduce)').matches) { yaw += .002; place(); }
    if (playing && run && now - playT > 650) { playT = now; if (cur < run.trace.length - 1) highlight(cur + 1); else playing = false; }
    marker.scale.setScalar(1 + .15 * Math.sin(now / 180));
    renderer.render(scene, cam);
  }
  requestAnimationFrame(loop);
}

/* ---------- input ---------- */
let drag = null, moved = 0;
stage.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY }; moved = 0; auto = false; stage.setPointerCapture(e.pointerId); });
stage.addEventListener('pointermove', e => { if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved += Math.abs(dx) + Math.abs(dy); yaw -= dx * .008; pitch = Math.max(-1.45, Math.min(1.45, pitch + dy * .008)); drag = { x: e.clientX, y: e.clientY }; place(); });
stage.addEventListener('pointerup', e => { if (drag && moved < 6) pick(e); drag = null; });
stage.addEventListener('wheel', e => { e.preventDefault(); zoom = Math.max(.4, Math.min(2.4, zoom * (1 + e.deltaY * .001))); place(); }, { passive: false });
const ray = new T.Raycaster(), mouse = new T.Vector2();
function pick(e) {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, cam);
  const hit = ray.intersectObjects([...pathGroup.children.filter(o => o.userData.step !== undefined), ...coreGroup.children.filter(o => o.userData.core)], false)[0];
  if (!hit) { $('r-inspect').style.display = 'none'; return; }
  playing = false;
  if (hit.object.userData.step !== undefined) highlight(hit.object.userData.step); else inspectCore(hit.object.userData);
}

/* ---------- menu ---------- */
function renderMenu() {
  const groups = { language: 'Words', math: 'Maths', code: 'Code', clarification: 'Trusted clarification' };
  const byKind = {};
  data.menu.forEach(m => { const k = m.id === 'X1' ? 'noise' : m.kind; (byKind[k] = byKind[k] || []).push(m); });
  const order = ['language', 'math', 'code', 'clarification', 'noise'];
  $('r-menu').innerHTML = order.filter(k => byKind[k]).map(k => `<div class="grp"><span>${k === 'noise' ? 'Noise' : groups[k]}</span><div class="chips">${byKind[k].map(m => `<button class="chip" data-id="${m.id}" aria-pressed="false" title="${esc(m.label)}"><code>${esc(m.raw)}</code>${m.frame === 'y-down' ? '<small>y down</small>' : ''}</button>`).join('')}</div></div>`).join('');
  $('r-menu').querySelectorAll('.chip').forEach(b => b.onclick = () => toggle(b.dataset.id));
  $('r-presets').innerHTML = PRESETS.map(([t, ids], i) => `<button data-i="${i}">${esc(t)}</button>`).join('');
  $('r-presets').querySelectorAll('button').forEach(b => b.onclick = () => { sel = PRESETS[+b.dataset.i][1].slice(); go(); });
}
function toggle(id) {
  if (sel.includes(id)) sel = sel.filter(x => x !== id);
  else { if (sel.length >= 3) sel.shift(); sel.push(id); }
  go();
}
function go() {
  const order = data.menu.map(m => m.id);
  sel.sort((a, b) => order.indexOf(a) - order.indexOf(b));
  $('r-menu').querySelectorAll('.chip').forEach(b => b.setAttribute('aria-pressed', sel.includes(b.dataset.id) ? 'true' : 'false'));
  key = sel.join('+');
  run = data.runs[key] || null;
  $('r-picked').textContent = sel.length ? `Selected ${sel.length} of 3, in menu order` : 'Pick up to three inputs';
  buildPath(); renderRun();
  playing = !matchMedia('(prefers-reduced-motion: reduce)').matches; cur = -1;
  if (!playing && run) highlight(run.trace.length - 1); else highlight(-1);
}

/* ---------- inspector ---------- */
function box(title, rows) {
  const el = $('r-inspect');
  el.innerHTML = `<button class="x" aria-label="Close">×</button><h3></h3>` + rows.map(() => `<div class="ir"><span></span><p></p></div>`).join('');
  el.querySelector('h3').textContent = title;
  el.querySelectorAll('.ir').forEach((d, k) => { d.querySelector('span').textContent = rows[k][0]; const p = d.querySelector('p'); p.textContent = rows[k][1]; if (/^[\[{"]/.test(rows[k][1])) p.className = 'j'; });
  el.querySelector('.x').onclick = () => { el.style.display = 'none'; };
  el.style.display = 'block';
}
function inspectStep(j) {
  const s = run.trace[j], n = Object.keys(data.runs).length;
  const deps = s[8].length ? s[8].map(i => `step ${i + 1} (${SHELL_NAMES[run.trace[i][0]]}, ${run.trace[i][1]})`).join('; ') : 'none found in the record';
  const last = j === run.trace.length - 1 || run.trace[j][0] === 7;
  const decision = run.trace[j][1] === 'collapse' ? `Centre: ${run.center.status}. ${run.center.residues.length ? 'Residue: ' + run.center.residues.join('; ') + '.' : ''} ${run.center.isolated.length ? 'Isolated: ' + run.center.isolated.map(x => `${x.source} (${x.reason.replace(/_/g, ' ')})`).join(', ') + '.' : ''} Your inputs: ${run.captured.status}${run.captured.relation && run.captured.relation !== 'none' ? ', ' + run.captured.relation : ''}; never admitted.` : R_(s[2]);
  box(`Step ${j + 1} · ${SHELL_NAMES[s[0]]} · ${s[1]}`, [
    ['Operation', `${s[1]} in ${SHELL_NAMES[s[0]]}: ${R_(s[2])}`],
    ['It contains', X_(s[6])],
    ['It was given', X_(s[7])],
    ['Depends on', deps + ' (found by matching content: values from those steps appear in this step\'s input)'],
    ['Decision', decision],
    ['Reusable?', s[9] === null ? 'Not counted for a live run. In the recorded set, the same check counts how often an identical computation recurs.' : s[9] > 1 ? `Yes: this exact computation, same input and same output, occurs in ${s[9]} of the ${n} recorded runs, so its result could be reused instead of recomputed.` : `Not seen elsewhere: this exact input and output occurs only in this run.`],
    ['Cost', `${(s[5] / 1e6).toFixed(3)} ms · ${fmt(s[3])} bytes in, ${fmt(s[4])} bytes out`],
  ]);
}
function inspectCore(u) {
  const c = run.center, cap = run.captured, gen = c.custody ? c.custody.generation : '–';
  if (u.core === 'conflict') {
    box('Contradiction', [['What clashes', cap.relation === 'conflicts' ? 'Your inputs give an answer that conflicts with every admitted answer.' : (cap.residues || []).join('; ')], ['What happens', 'The clash is recorded and kept as residue. Nothing admitted is changed by it, and nothing is deleted.']]);
    return;
  }
  const a = c.accepted.find(x => x.turned === u.core), h = c.held.find(x => x.turned === u.core);
  box(u.core.replace('-cube', ' cube'), [
    ['Status', u.state === 'verified' ? 'Admitted (verified by the trusted record)' : u.state === 'held' ? 'Held: not admitted until an isolated input is inspected' : 'Not admitted'],
    ['Answer', a ? `${a.direction} → (${a.x}, ${a.y})` : h ? `${h.direction} → (${h.x}, ${h.y}), held` : 'none'],
    ['Why', u.state === 'verified' ? `The frozen LAB's custody record (generation ${gen}) admits it${c.custody && c.custody.clarifications.length ? ', after a trusted clarification' : ''}.` : u.state === 'held' ? (c.residues || []).join('; ') : 'The trusted record, as clarified, does not include this cube.'],
    ['Your inputs', `${cap.status}${cap.relation && cap.relation !== 'none' ? ', ' + cap.relation : ''}. Recorded, never admitted.`],
  ]);
}

/* ---------- readouts ---------- */
const STATUS = {
  established: ['One answer admitted', 'The trusted record supports exactly one answer.'],
  conditional: ['Two answers, both admitted', 'The trusted record allows two answers and cannot yet say which cube is meant. Both are kept.'],
  held: ['Admission held', 'Something it could not place was isolated, so nothing new is admitted until that is inspected.'],
};
const CAP = {
  established: 'checked and consistent', conditional: 'checked; fits more than one answer', unresolved: 'unresolved',
  held: 'held, not admitted', none: 'nothing captured',
};
function renderRun() {
  const out = $('r-verdict');
  if (!run) { out.innerHTML = '<h3>Nothing to show</h3><p>Pick at least one input.</p>'; $('r-steps').innerHTML = ''; svg(); meters(); return; }
  const c = run.center, cap = run.captured, [h, p] = STATUS[c.status] || [c.status, ''];
  const conflict = cap.relation === 'conflicts' || (cap.residues || []).some(r => /no common turn/.test(r));
  out.innerHTML = `<h3></h3><p class="lead"></p><p class="said"></p>`;
  out.querySelector('h3').textContent = h + (conflict ? ' · contradiction found' : '');
  out.querySelector('.lead').textContent = p + ` Your inputs: ${CAP[cap.status] || cap.status}${cap.relation && cap.relation !== 'none' ? ', and they ' + cap.relation.replace('supports', 'support').replace('conflicts', 'conflict with') + ' the trusted answer' + (cap.relation === 'conflicts' ? 's' : '') : ''}. They are recorded but never admitted.`;
  out.querySelector('.said').textContent = 'LEVIS says: ' + run.language;
  const total = run.trace.reduce((a, s) => a + s[5], 0);
  $('r-steps').innerHTML = run.trace.map((s, j) => `<li data-j="${j}"><b>${esc(SHELL_NAMES[s[0]])}</b> · ${esc(s[1])}<span>${esc(R_(s[2]))}</span><em>${(s[5] / 1e6).toFixed(s[5] > 1e6 ? 1 : 3)} ms · ${fmt(s[3])} B in → ${fmt(s[4])} B out</em><code>${esc(X_(s[6]).slice(0, 220))}</code></li>`).join('');
  $('r-steps').querySelectorAll('li').forEach(li => li.onclick = () => { playing = false; highlight(+li.dataset.j); });
  $('r-inspect').style.display = 'none';
  svg(); meters();
}
function svg() {
  const el = $('r-svg'), W = el.clientWidth || 320, H = Math.min(320, W), u = Math.min(W, H) / 8, cx = W / 2, cy = H / 2;
  const P = (x, y) => [cx + x * u, cy - y * u];
  let s = '';
  for (let i = -3; i <= 3; i++) { const [x1, y1] = P(i, -3.6), [x2, y2] = P(i, 3.6), [a1, b1] = P(-3.6, i), [a2, b2] = P(3.6, i); s += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${i ? 'gl' : 'ax'}"/><line x1="${a1}" y1="${b1}" x2="${a2}" y2="${b2}" class="${i ? 'gl' : 'ax'}"/>`; }
  const [ix, iy] = P(1, 2);
  s += `<circle cx="${ix}" cy="${iy}" r="7" class="it"/><text x="${ix + 10}" y="${iy - 8}" class="lab">it (1, 2)</text>`;
  if (run) {
    const acc = run.center.accepted, held = run.center.held, chk = run.captured.checked || [];
    const conflict = run.captured.relation === 'conflicts';
    for (const a of acc) { const [x, y] = P(a.x, a.y); s += `<path d="M${ix},${iy} Q${cx},${cy} ${x},${y}" class="arc ${a.turned}"/><rect x="${x - 9}" y="${y - 9}" width="18" height="18" rx="3" class="${a.turned}"/><text x="${x + 12}" y="${y + 18}" class="lab">${a.turned.replace('-cube', '')} ${a.direction} → (${a.x}, ${a.y})</text>`; }
    for (const a of held) { const [x, y] = P(a.x, a.y); s += `<rect x="${x - 9}" y="${y - 9}" width="18" height="18" rx="3" class="held"/><text x="${x + 12}" y="${y + 18}" class="lab">held</text>`; }
    for (const c of chk) { const [x, y] = P(c.x, c.y); s += `<circle cx="${x}" cy="${y}" r="15" class="${conflict ? 'bad' : 'cand'}"/>`; }
  }
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="The fixture point and its turned positions">${s}</svg>`;
}
const enc = new TextEncoder();
async function sha(b) { const d = await crypto.subtle.digest('SHA-256', b); return [...new Uint8Array(d)].map(x => x.toString(16).padStart(2, '0')).join(''); }
function meters() {
  if (!run) { ['r-time', 'r-bytes', 'r-path', 'r-rcpt'].forEach(id => $(id).innerHTML = ''); return; }
  const total = run.trace.reduce((a, s) => a + s[5], 0), lab = Math.max(...run.trace.map(s => s[5]));
  $('r-time').innerHTML = `<div class="big">${(total / 1e6).toFixed(0)} ms</div><p class="note">Recorded when the real code ran (builder's Linux machine). ${Math.round(100 * lab / total)}% of it is the single slowest step, where the trusted LAB is consulted in its own process.</p>`;
  const per = new Array(8).fill(0); run.trace.forEach(s => per[s[0]] += s[4]);
  const max = Math.max(...per, 1);
  $('r-bytes').innerHTML = per.map((b, s) => b ? `<div class="bar"><span>${SHELL_NAMES[s]}</span><div><i style="width:${(100 * b / max).toFixed(1)}%"></i></div><b>${fmt(b)}</b></div>` : '').join('');
  const seq = run.trace.map(s => 'S' + s[0]);
  $('r-path').innerHTML = `<dt>Steps</dt><dd>${run.trace.length}</dd><dt>Route</dt><dd class="mono">${seq.join(' → ')}</dd><dt>Isolated for inspection</dt><dd>${run.inspections}</dd><dt>Custody generation</dt><dd>${run.center.custody ? run.center.custody.generation : '–'}</dd>`;
  $('r-rcpt').innerHTML = `<div><span>Run content${run.live ? ' (live)' : ''}</span><span class="mono">${run.content_sha256.slice(0, 16)}…</span></div>` +
    Object.entries(data.provenance).map(([k, v]) => `<div><span>${esc(k)}</span><span class="mono">${v.slice(0, 16)}…</span></div>`).join('') +
    `<div><span>Recordings file</span><span class="mono">${data._sha ? data._sha.slice(0, 16) + '…' : '–'}</span></div>`;
}

$('r-play').onclick = () => { if (!run) return; playing = true; cur = -1; playT = 0; };
let liveObs = [];
const drawLive = () => { $('r-livelist').innerHTML = liveObs.map(o => `<li>${esc(o.kind)} · ${esc(o.frame)} · <code>${esc(o.raw)}</code></li>`).join(''); };
addEventListener('levis-live', e => {
  if (!(e.detail.capabilities.reasoning || '').startsWith('ok')) return;
  $('r-live').hidden = false;
  $('r-addlive').onclick = () => { const raw = $('r-text').value.trim(); if (!raw) return; if (liveObs.length >= 3) liveObs.shift(); liveObs.push({ kind: $('r-kind').value, frame: $('r-kind').value === 'clarification' ? 'none' : $('r-frame').value, raw }); $('r-text').value = ''; drawLive(); };
  $('r-clearlive').onclick = () => { liveObs = []; drawLive(); };
  $('r-runlive').onclick = async () => {
    if (!liveObs.length) { $('r-livenote').textContent = 'Add at least one input first.'; return; }
    $('r-livenote').textContent = 'Running the real prototype…';
    try {
      const res = await window.levisPost('/api/reason', { observations: liveObs });
      run = res; key = 'live'; sel = [];
      $('r-menu').querySelectorAll('.chip').forEach(b => b.setAttribute('aria-pressed', 'false'));
      $('r-picked').textContent = 'Live run of your own inputs';
      buildPath(); renderRun(); playing = !matchMedia('(prefers-reduced-motion: reduce)').matches; cur = -1;
      $('r-livenote').textContent = `Ran live in ${res.wall_seconds.toFixed(2)} s. Fingerprint ${res.content_sha256.slice(0, 12)}…`;
    } catch (err) { $('r-livenote').textContent = 'Live run failed: ' + err.message; }
  };
});
const roR = new ResizeObserver(() => svg()); roR.observe($('r-svg'));
resize(); place(); requestAnimationFrame(loop);
(async () => {
  try {
    $('r-load').textContent = 'Loading 469 recorded runs…';
    const res = await fetch('recorded-reasoning.json');
    const total = +res.headers.get('Content-Length') || 0, reader = res.body.getReader(), parts = []; let got = 0;
    for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); got += value.length; $('r-load').textContent = `Loading recorded runs… ${fmt(Math.round(got / 1024))} KB${total ? ' of ' + fmt(Math.round(total / 1024)) + ' KB' : ''}`; }
    const buf = new Uint8Array(got); let o = 0; for (const p of parts) { buf.set(p, o); o += p.length; }
    data = JSON.parse(new TextDecoder().decode(buf)); data._sha = await sha(buf);
    $('r-load').textContent = `${fmt(Object.keys(data.runs).length)} recorded runs of prototype ${data.prototype_version}, every combination of up to three inputs.`;
    renderMenu(); sel = ['M1', 'C1']; go();
  } catch (e) { $('r-load').textContent = 'The recorded runs could not be loaded here.'; }
})();
}

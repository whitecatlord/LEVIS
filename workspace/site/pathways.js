/* LEVIS workspace: pathways room (W2). Exact maps and claims come from the verified port in
   w2.js; LAB receipts are the frozen LAB's own, recorded for every route of up to three steps. */
{
const W = window.LevisW2, T = THREE;
const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = new TextEncoder();
async function sha(s) { const d = await crypto.subtle.digest('SHA-256', typeof s === 'string' ? enc.encode(s) : s); return [...new Uint8Array(d)].map(x => x.toString(16).padStart(2, '0')).join(''); }
const KEYS = ['r+', 'r-', 'fx', 'fy', 'fd', 'fa', 't>', 't^', 't<', 'tv'];
const LABEL = { 'r+': 'Turn +1', 'r-': 'Turn −1', fx: 'Flip x', fy: 'Flip y', fd: 'Flip diagonal', fa: 'Flip antidiagonal', 't>': 'Move →', 't^': 'Move ↑', 't<': 'Move ←', tv: 'Move ↓' };
const CODE = { 'r+': 'rot+1', 'r-': 'rot-1', fx: 'reflect x', fy: 'reflect y', fd: 'reflect diag', fa: 'reflect antidiag', 't>': 'translate', 't^': 'translate', 't<': 'translate', tv: 'translate' };
const BASE_COLOURS = { 'rot+1': '#e9c46a', 'rot-1': '#d08770', 'reflect x': '#2a9d8f', 'reflect y': '#5e81ac', 'reflect diag': '#b48ead', 'reflect antidiag': '#a3be8c', 'translate': '#d8dee9' };
let codebook = { ...BASE_COLOURS };
const CORNER_COL = { a: 0xf4f1de, b: 0x81b29a, c: 0x3d5a80, d: 0xe07a5f };
let rec = null, step = null, route = [], store = [], sel = null, claim = null, classCache = new Map(), relabels = 0;
const colourOf = k => codebook[CODE[k]];

/* ---------- scene ---------- */
const stage = $('p-stage');
const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
stage.prepend(renderer.domElement);
const scene = new T.Scene(), cam = new T.PerspectiveCamera(36, 1, 0.1, 500);
scene.add(new T.HemisphereLight(0xffffff, 0x223038, 1.2));
const sun = new T.DirectionalLight(0xffffff, .8); sun.position.set(10, 20, 15); scene.add(sun);
const world = new T.Group(); scene.add(world);
const H = 7.2;
const grid = new T.GridHelper(14, 14, 0x5a6166, 0x2a333a); world.add(grid);
const top = new T.GridHelper(14, 14, 0x3a4349, 0x1f272c); top.position.y = H; top.material.transparent = true; top.material.opacity = .35; world.add(top);
const dyn = new T.Group(); world.add(dyn);
const P3 = (p, h) => new T.Vector3(p[0], h, -p[1]);
let yaw = .55, pitch = .42, zoom = 1, fitDist = 30, auto = true, reveal = 1, revealT = 0;
function place() { const d = fitDist * zoom; cam.position.set(d * Math.cos(pitch) * Math.sin(yaw), H / 2 + d * Math.sin(pitch), d * Math.cos(pitch) * Math.cos(yaw)); cam.lookAt(0, H / 2, 0); }
function resize() { const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); const v = cam.fov * Math.PI / 360, hz = Math.atan(Math.tan(v) * cam.aspect); fitDist = 8.2 / Math.sin(Math.min(v, hz)); place(); }
const ro3 = new ResizeObserver(resize); ro3.observe(stage);
const ball = new T.SphereGeometry(.16, 16, 12), bigBall = new T.SphereGeometry(.3, 20, 14);
function letter(t, colour) {
  const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d');
  x.fillStyle = colour; x.font = '600 44px Inter, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(t, 32, 34);
  const s = new T.Sprite(new T.SpriteMaterial({ map: new T.CanvasTexture(c), depthTest: false })); s.scale.set(.7, .7, 1); return s;
}
const prefixMaps = keys => keys.map((_, s) => W.canonicalMap(keys.slice(0, s + 1).map(k => step[k]), 'y-up'));
function corners(m) { return W.ROLES.map(r => m ? W.apply(m, W.CORNERS[r]) : W.CORNERS[r]); }
function drawRoute(keys, faint, upto) {
  const maps = [null, ...prefixMaps(keys)], n = keys.length, levels = [];
  for (let s = 0; s <= n; s++) levels.push(corners(maps[s]));
  const shown = Math.min(n, upto);
  if (!faint) {
    for (let s = 0; s <= shown; s++) {
      const h = H * s / Math.max(1, n), pts = levels[s].map(p => P3(p, h));
      const col = s === 0 ? 0xffffff : new T.Color(colourOf(keys[s - 1])).getHex();
      const loop = new T.LineLoop(new T.BufferGeometry().setFromPoints(pts), new T.LineBasicMaterial({ color: col, transparent: true, opacity: s === n ? 1 : .7 }));
      loop.userData.step = s; dyn.add(loop);
      pts.forEach((p, i) => { const b = new T.Mesh(s === n ? bigBall : ball, new T.MeshStandardMaterial({ color: CORNER_COL[W.ROLES[i]], emissive: CORNER_COL[W.ROLES[i]], emissiveIntensity: s === n ? .35 : .1 })); b.position.copy(p); b.userData = { step: s, role: W.ROLES[i] }; dyn.add(b); });
      if (s === 0 || s === n) levels[s].forEach((p, i) => { const l = letter(W.ROLES[i], '#eef1f2'); l.position.copy(P3(p, H * s / Math.max(1, n))).add(new T.Vector3(0, .45, 0)); dyn.add(l); });
    }
  }
  for (let i = 0; i < 4; i++) {
    const pts = []; for (let s = 0; s <= shown; s++) pts.push(P3(levels[s][i], H * s / Math.max(1, n)));
    if (pts.length > 1) dyn.add(new T.Line(new T.BufferGeometry().setFromPoints(pts), new T.LineBasicMaterial({ color: CORNER_COL[W.ROLES[i]], transparent: true, opacity: faint ? .22 : .8 })));
  }
  return levels[n];
}
function rebuildScene() {
  dyn.clear();
  const cur = selected();
  if (!cur) return;
  const upto = Math.floor(reveal * cur.keys.length + 1e-9);
  for (const r of store) if (r !== cur && r.classId === cur.classId) drawRoute(r.keys, true, Infinity);
  const final = drawRoute(cur.keys, false, upto);
  if (reveal >= 1 && cur.equivalent) { const ring = new T.Mesh(new T.TorusGeometry(1.9, .05, 8, 64), new T.MeshBasicMaterial({ color: 0xe9c46a })); ring.rotation.x = Math.PI / 2; ring.position.y = H; dyn.add(ring); }
  if (claim && claim.result && !claim.result.equal && claim.role && reveal >= 1) {
    const i = W.ROLES.indexOf(claim.role);
    for (const r of [claim.a, claim.b]) { const m = W.canonicalMap(r.keys.map(k => step[k]), 'y-up'); const p = W.apply(m, W.CORNERS[claim.role]); const mk = new T.Mesh(new T.TorusGeometry(.45, .07, 8, 32), new T.MeshBasicMaterial({ color: 0xff3ea5 })); mk.position.copy(P3(p, H)); mk.rotation.x = Math.PI / 2; dyn.add(mk); }
  }
}
function loop(now) {
  if (!$('room-pathways').hidden) {
    if (reveal < 1) { reveal = Math.min(1, (now - revealT) / 1400); rebuildScene(); }
    if (auto && !matchMedia('(prefers-reduced-motion: reduce)').matches) { yaw += .002; place(); }
    renderer.render(scene, cam);
  }
  requestAnimationFrame(loop);
}
let drag = null, moved = 0;
stage.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY }; moved = 0; auto = false; stage.setPointerCapture(e.pointerId); });
stage.addEventListener('pointermove', e => { if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved += Math.abs(dx) + Math.abs(dy); yaw -= dx * .008; pitch = Math.max(-1.2, Math.min(1.45, pitch + dy * .008)); drag = { x: e.clientX, y: e.clientY }; place(); });
stage.addEventListener('pointerup', e => { if (drag && moved < 6) pick(e); drag = null; });
stage.addEventListener('wheel', e => { e.preventDefault(); zoom = Math.max(.4, Math.min(2.4, zoom * (1 + e.deltaY * .001))); place(); }, { passive: false });
const ray = new T.Raycaster(), mouse = new T.Vector2();
function pick(e) {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, cam);
  const hit = ray.intersectObjects(dyn.children.filter(o => o.isMesh && o.userData.role), false)[0];
  const box = $('p-inspect');
  if (!hit) { box.style.display = 'none'; return; }
  const cur = selected(), s = hit.object.userData.step, role = hit.object.userData.role;
  const m = s ? W.canonicalMap(cur.keys.slice(0, s).map(k => step[k]), 'y-up') : null;
  const p = m ? W.apply(m, W.CORNERS[role]) : W.CORNERS[role];
  box.innerHTML = `<h3>Corner ${esc(role)} after step ${s} of ${cur.keys.length}</h3><p class="note">Position (${p[0]}, ${p[1]})${s ? ` · produced by ${esc(LABEL[cur.keys[s - 1]])}` : ' · the starting square'}</p><p class="note">${s ? 'Map so far: ' + esc(mapText(m)) : 'Every route starts here.'}</p>`;
  box.style.display = 'block';
}

/* ---------- records ---------- */
const selected = () => store.find(r => r.id === sel) || null;
const mapText = m => `x′ = ${lin(m.M[0][0], m.M[0][1], m.t[0])}, y′ = ${lin(m.M[1][0], m.M[1][1], m.t[1])}`;
function lin(a, b, c) { const terms = []; if (a) terms.push([a, 'x']); if (b) terms.push([b, 'y']); if (c) terms.push([c, '']); if (!terms.length) return '0'; return terms.map(([k, v], i) => { const mag = Math.abs(k), body = v ? (mag === 1 ? v : mag + v) : String(mag); return i === 0 ? (k < 0 ? '−' : '') + body : (k < 0 ? ' − ' : ' + ') + body; }).join(''); }
async function classIdOf(m) { const b = W.classBytes(m); if (!classCache.has(b)) classCache.set(b, await sha(b)); return classCache.get(b); }
async function storeRoute(keys) {
  if (!keys.length) return;
  const t0 = performance.now();
  const m = W.canonicalMap(keys.map(k => step[k]), 'y-up');
  const target = W.canonicalMap(rec.target, 'y-up');
  const ms = performance.now() - t0;
  const classId = await classIdOf(m);
  const recorded = rec.routes[keys.join(' ')] || null;
  const r = { id: `pathway-${store.length + 1}`, keys: keys.slice(), map: m, classId, equivalent: W.equalMaps(m, target), ms,
    receipt: recorded ? { sha: recorded.receipt_sha256, request: recorded.receipt.request_sha256, verdict: recorded.receipt.verdict, labAgrees: JSON.stringify(recorded.receipt.reference_rows) === JSON.stringify(W.ROLES.map(x => W.apply(m, W.CORNERS[x]))), classMatches: recorded.class_id === classId } : null };
  const L = window.LEVIS_LIVE;
  if (L && (L.capabilities.w2 || '').startsWith('ok')) {
    try {
      const res = await window.levisPost('/api/w2', { keys });
      const rows = W.ROLES.map(x => W.apply(m, W.CORNERS[x]));
      r.live = { sha: res.receipt_sha256, verdict: res.receipt.verdict, labAgrees: JSON.stringify(res.receipt.reference_rows) === JSON.stringify(rows),
                 classMatches: res.class_id === classId, matchesRecorded: recorded ? res.receipt_sha256 === recorded.receipt_sha256 : null, s: res.wall_seconds };
    } catch (err) { r.live = { error: err.message }; }
  }
  store.push(r); sel = r.id; reveal = matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : 0; revealT = performance.now(); claim = null;
  render();
}
function derived(r) {
  const linked = store.filter(o => o !== r && o.classId === r.classId).map(o => o.id);
  const shorter = store.filter(o => o.classId === r.classId && o.keys.length < r.keys.length).map(o => o.id);
  return { linked, shorter };
}
const chips = keys => keys.map(k => `<span class="pchip" style="--c:${colourOf(k)}">${esc(LABEL[k])}</span>`).join('');
function render() {
  $('p-route').innerHTML = route.length ? chips(route) : '<span class="note">Press primitives to build a route (up to 6).</span>';
  $('p-store').innerHTML = store.length ? store.map(r => { const d = derived(r); return `<li data-id="${r.id}" aria-current="${r.id === sel}"><b>${r.id}</b> <span class="mono">class ${r.classId.slice(0, 8)}</span>${r.equivalent ? ' <span class="tag gold">= target</span>' : ''}${d.shorter.length ? ' <span class="tag">shortenable</span>' : ''}<div>${chips(r.keys)}</div><em>${d.linked.length ? 'Linked to ' + d.linked.join(', ') + ' (same class, kept separate)' : 'No other route in this class yet'} · ${r.live && r.live.error ? 'live LAB check FAILED' + (r.receipt ? '; recorded receipt only' : '') : r.live && r.live.sha ? 'LAB receipt live' + (r.live.matchesRecorded ? ', identical to the recording' : '') : r.receipt ? 'LAB receipt recorded' : 'no recorded LAB receipt (over 3 steps)'}</em></li>`; }).join('') : '<li class="note">The store is empty. Store a route to begin.</li>';
  $('p-store').querySelectorAll('li[data-id]').forEach(li => li.onclick = () => { sel = li.dataset.id; reveal = 0; revealT = performance.now(); render(); });
  const opts = store.map(r => `<option value="${r.id}">${r.id}</option>`).join('');
  $('p-ca').innerHTML = opts; $('p-cb').innerHTML = opts; if (store.length > 1) $('p-cb').selectedIndex = 1;
  verdict(); meters(); rebuildScene();
}
function verdict() {
  const v = $('p-verdict'), r = selected();
  if (claim && claim.result) {
    const c = claim;
    v.innerHTML = `<h3>${c.result.equal ? 'Claim verified' : 'Claim refused'}</h3><p></p>`;
    v.querySelector('p').textContent = c.result.equal
      ? `${c.a.id} and ${c.b.id} are the same map, so they share a class. They stay two separate pathways, linked, never merged.`
      : `${c.a.id} and ${c.b.id} are different maps. First difference: ${c.role ? 'corner ' + c.role : c.result.first}${c.role ? ` lands at (${c.pa}) by one and (${c.pb}) by the other` : ''}. Marked in pink at the top. Both pathways stay in the store; the claim is recorded as refused.`;
    return;
  }
  if (!r) { v.innerHTML = '<h3>No route selected</h3><p>Build one and store it.</p>'; return; }
  const d = derived(r);
  v.innerHTML = `<h3></h3><p class="lead"></p><p class="said"></p>`;
  v.querySelector('h3').textContent = r.equivalent ? `${r.id}: the same as a quarter turn counterclockwise` : `${r.id}: a different map`;
  v.querySelector('.lead').textContent = `${mapText(r.map)}. ${d.linked.length ? `It shares its class with ${d.linked.join(', ')}.` : 'It is alone in its class so far.'} ${d.shorter.length ? `A shorter stored route reaches the same place (${d.shorter.join(', ')}), so it is marked shortenable. Nothing is rewritten.` : ''}`;
  v.querySelector('.said').textContent = r.live && r.live.error ? `The live LAB check FAILED (${r.live.error}). ${r.receipt ? 'Only the recorded receipt is shown below; nothing was confirmed live.' : 'No LAB receipt exists for this route; only the exact maths ran.'}` : r.live && !r.live.error ? `Frozen LAB, live on this computer (${r.live.s.toFixed(2)} s): ${r.live.verdict}; its rows ${r.live.labAgrees ? 'agree' : 'DISAGREE'} with the exact maths${r.live.matchesRecorded === null ? '' : r.live.matchesRecorded ? '. The live receipt matches the recorded one exactly.' : '. The live receipt DIFFERS from the recorded one.'}` : r.receipt ? `Frozen LAB, checking one primitive at a time: ${r.receipt.verdict}; its rows ${r.receipt.labAgrees ? 'agree' : 'DISAGREE'} with the exact maths.` : 'No recorded LAB receipt for routes over three steps. The exact maths still runs here; the LAB check needs the Windows app.';
}
function meters() {
  const r = selected();
  $('p-time').innerHTML = r ? `<div class="big">${(r.ms * 1000).toFixed(0)} µs</div><p class="note">Composing the exact map on this device. Not a benchmark.</p>` : '';
  const one = x => enc.encode(W.canon({ id: x.id, primitives: x.keys, map: x.map, class_id: x.classId })).length;
  const kept = store.reduce((a, x) => a + one(x), 0);
  const classes = new Set(store.map(x => x.classId));
  const merged = [...classes].reduce((a, c) => a + one(store.find(x => x.classId === c)), 0);
  const max = Math.max(kept, merged, 1);
  $('p-bytes').innerHTML = store.length ? [['Every pathway kept', kept], ['If merged by class', merged]].map(([a, b]) => `<div class="bar"><span>${a}</span><div><i style="width:${(100 * b / max).toFixed(1)}%"></i></div><b>${fmt(b)}</b></div>`).join('') + `<p class="note">${store.length} pathways in ${classes.size} classes. Keeping the separate interiors costs ${fmt(kept - merged)} more bytes; it is what lets a later learner find which routes are shortenable.</p>` : '';
  $('p-path').innerHTML = r ? `<dt>Primitives</dt><dd>${r.keys.length}</dd><dt>Map</dt><dd>${esc(mapText(r.map))}</dd><dt>Class</dt><dd class="mono">${r.classId.slice(0, 16)}…</dd><dt>Colour relabels</dt><dd>${relabels}</dd>` : '';
  $('p-rcpt').innerHTML = (r ? `<div><span>Class id</span><span class="mono">${r.classId.slice(0, 16)}…</span></div>` + (r.live && r.live.sha ? `<div><span>LAB receipt (live)</span><span class="mono">${r.live.sha.slice(0, 16)}…</span></div>` : '') + (r.receipt ? `<div><span>LAB receipt</span><span class="mono">${r.receipt.sha.slice(0, 16)}…</span></div><div><span>Request</span><span class="mono">${r.receipt.request.slice(0, 16)}…</span></div>` : '') : '') +
    Object.entries(rec.provenance).map(([k, v]) => `<div><span>${esc(k)}</span><span class="mono">${v.slice(0, 16)}…</span></div>`).join('');
}

/* ---------- controls ---------- */
function buttons() {
  $('p-prims').innerHTML = KEYS.map(k => `<button data-k="${k}" style="--c:${colourOf(k)}" class="pbtn">${esc(LABEL[k])}</button>`).join('');
  $('p-prims').querySelectorAll('button').forEach(b => b.onclick = () => { if (route.length < W.MAX_STEPS) { route.push(b.dataset.k); render(); } });
}
$('p-undo').onclick = () => { route.pop(); render(); };
$('p-clear').onclick = () => { route = []; render(); };
$('p-add').onclick = async () => { await storeRoute(route); route = []; render(); };
$('p-claim').onclick = () => {
  const a = store.find(r => r.id === $('p-ca').value), b = store.find(r => r.id === $('p-cb').value);
  if (!a || !b || a === b) { $('p-verdict').innerHTML = '<h3>Pick two different pathways</h3><p>Store at least two routes first.</p>'; return; }
  const ra = W.ROLES.map(x => W.apply(a.map, W.CORNERS[x])), rb = W.ROLES.map(x => W.apply(b.map, W.CORNERS[x]));
  const equal = W.equalMaps(a.map, b.map), first = W.firstDifference('L', ra, rb);
  const role = first ? first.split(' ')[1] : null, i = role ? W.ROLES.indexOf(role) : -1;
  claim = { a, b, result: { equal, first }, role, pa: i >= 0 ? ra[i].join(', ') : '', pb: i >= 0 ? rb[i].join(', ') : '' };
  sel = a.id; reveal = 1; verdict(); rebuildScene();
};
$('p-relabel').onclick = async () => {
  const before = store.map(r => r.classId).join();
  const vals = Object.values(codebook); vals.push(vals.shift());
  codebook = Object.fromEntries(Object.keys(codebook).map((k, i) => [k, vals[i]]));
  relabels++;
  for (const r of store) r.classId = await classIdOf(r.map);
  const after = store.map(r => r.classId).join();
  buttons(); render();
  $('p-relabelnote').textContent = `Colours rotated (${relabels}). Classes before and after: ${before === after ? 'identical' : 'CHANGED'} for all ${store.length} pathways. Colour labels the primitives; it decides nothing.`;
};
const PRESETS = [
  ['Four routes, one place', [['r+'], ['fd', 'fy'], ['fx', 'fd'], ['r-', 'r-', 'r-']]],
  ['Looks close, is not', [['r+'], ['fd']]],
  ['Move, turn, move back', [['t>', 'r+', 't^'], ['r+', 't^', 't<'], ['r+']]],
  ['Long way round', [['r+', 'r+', 'r+', 'r+', 'r+'], ['r+']]],
];
$('p-presets').innerHTML = PRESETS.map(([t], i) => `<button data-i="${i}">${esc(t)}</button>`).join('');
$('p-presets').querySelectorAll('button').forEach(b => b.onclick = async () => { store = []; claim = null; for (const ks of PRESETS[+b.dataset.i][1]) await storeRoute(ks); if (store.length > 1) { sel = store[0].id; render(); } });
$('p-selfcheck').onclick = async () => {
  $('p-selfresult').textContent = 'Checking…';
  let ok = 0, n = 0; const t = (g) => { n++; if (g) ok++; };
  for (const [key, r] of Object.entries(rec.routes)) {
    const m = W.canonicalMap(key.split(' ').map(k => step[k]), 'y-up');
    t(W.equalMaps(m, r.map)); t(await sha(W.classBytes(m)) === r.class_id);
    const rows = W.ROLES.map(x => W.apply(m, W.CORNERS[x]));
    t(JSON.stringify(rows) === JSON.stringify(r.receipt.s4_rows)); t(JSON.stringify(rows) === JSON.stringify(r.receipt.reference_rows));
    t(W.equalMaps(m, W.canonicalMap(rec.target, 'y-up')) === r.equivalent_to_target);
    const [roles, same] = W.roleView(rows); t(Object.values(roles).every(v => v) ? JSON.stringify(roles) === JSON.stringify(r.role_mapping) : r.role_mapping === null); t(same === r.silhouette_unchanged);
  }
  for (const g of rec.golden_maps) { const m = W.canonicalMap(g.route.split(' ').map(k => step[k]), g.frame); t(W.equalMaps(m, g.map) && await sha(W.classBytes(m)) === g.class_id); }
  for (const c of rec.golden_claims) { const ma = W.canonicalMap(c.a.split(' ').map(k => step[k]), 'y-up'), mb = W.canonicalMap(c.b.split(' ').map(k => step[k]), 'y-up'); t(W.equalMaps(ma, mb) === c.equal && W.firstDifference('L', W.ROLES.map(x => W.apply(ma, W.CORNERS[x])), W.ROLES.map(x => W.apply(mb, W.CORNERS[x]))) === c.first_L); }
  $('p-selfresult').textContent = `${fmt(ok)} of ${fmt(n)} checks match w2.py and the recorded LAB receipts${ok === n ? '' : ': MISMATCH'}. Recordings ${rec._sha.slice(0, 12)}…`;
};
resize(); place(); requestAnimationFrame(loop);
(async () => {
  try {
    const buf = await (await fetch('recorded-w2.json')).arrayBuffer();
    rec = JSON.parse(new TextDecoder().decode(buf)); rec._sha = await sha(buf);
    step = Object.fromEntries(rec.menu.map(m => [m.key, m.step]));
    $('p-load').textContent = `${fmt(Object.keys(rec.routes).length)} routes of up to three steps carry receipts from the frozen LAB, recorded with the real W2 code.`;
    buttons();
    for (const ks of PRESETS[0][1]) await storeRoute(ks);
    sel = 'pathway-1'; render();
  } catch (e) { $('p-load').textContent = 'The recorded receipts could not be loaded here.'; }
})();
}

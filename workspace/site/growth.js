/* LEVIS workspace: shell-growth room. Uses the verified port in shell.js. */
{
const S = window.LevisShell, K = 7, R = 8, SIZE = 9;
const $ = id => document.getElementById(id);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const PAL = [0,1,2,3,4,5,6].map(i => css('--c' + i));
const g = S.geometry(SIZE);
const FAM_NOTE = {
  additive: 'Each child = parent colour + a fixed step for its direction (mod 7). Every step can be undone.',
  table: 'Each child colour is looked up in a 26 × 7 table. Several parents can give the same child, so steps cannot always be undone.',
  exception: 'A general table, plus one voxel somewhere inside (shells 6 to 8) that breaks the rule. The rebuild does not know it is there.',
  random: 'Every voxel is random. No growth rule made it.',
  fooled: 'A table object with one hidden exception, found by searching for a case where the rebuild proves something false. Computed live here.',
  caught: 'A table object with one hidden exception that the rebuild detects. Computed live here.'
};
let golden = null, engineSha = '';
const st = { fam: 'additive', serial: 0, seed: null, truth: null, phase: 'whole', keep: null, obs: null, res: null,
  view: null, tampered: new Set(), swapped: false, compare: false, gauge: null, gi: 0, decodeMs: 0, m1Ms: 0, reveal: 1 };

/* ---------- random objects (the visitor's own; not any experiment's) ---------- */
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function makeObject(fam, serial) {
  if (fam === 'fooled' || fam === 'caught') {
    const p = golden && golden.presets.find(x => x.preset === (fam === 'caught' ? 'detected' : fam));
    return p ? { seed: p.seed, truth: S.decode(p.seed, SIZE) } : makeObject('exception', serial);
  }
  const r = rng(0x5eed + serial * 7919 + fam.length), int = n => Math.floor(r() * n);
  if (fam === 'random') { const X = new Uint8Array(g.M); for (let i = 0; i < g.M; i++) X[i] = int(K); return { seed: null, truth: X }; }
  let seed = fam === 'additive'
    ? { kind: 'add', core: int(K), rule: Array.from({ length: 26 }, () => int(K)), exceptions: [] }
    : { kind: 'table', core: int(K), rule: Array.from({ length: 26 }, () => Array.from({ length: K }, () => int(K))), exceptions: [] };
  if (fam === 'exception') {
    const base = S.decode(seed, SIZE), cand = [];
    for (let i = 0; i < g.M; i++) if (g.d[i] >= 6 && g.d[i] <= 8) cand.push(i);
    const i = cand[int(cand.length)], col = (base[i] + 1 + int(K - 1)) % K;
    seed = Object.assign({}, seed, { exceptions: [[g.x[i], g.y[i], g.z[i], col]] });
  }
  return { seed, truth: S.decode(seed, SIZE) };
}

/* ---------- three.js scene ---------- */
const T = THREE, stage = $('stage');
const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
stage.prepend(renderer.domElement);
const scene = new T.Scene(), cam = new T.PerspectiveCamera(36, 1, 0.1, 500);
scene.add(new T.HemisphereLight(0xffffff, 0x223038, 1.15));
const sun = new T.DirectionalLight(0xffffff, 1.1); sun.position.set(30, 50, 40); scene.add(sun);
const world = new T.Group(); scene.add(world);
const box = new T.BoxGeometry(1, 1, 1), ball = new T.IcosahedronGeometry(0.5, 2);
let sphereView = true;
const PX = new Float32Array(g.M), PY = new Float32Array(g.M), PZ = new Float32Array(g.M);
function layout() {
  for (let i = 0; i < g.M; i++) {
    const k = g.d[i];
    if (!sphereView || k === 0) { PX[i] = g.x[i]; PY[i] = g.y[i]; PZ[i] = g.z[i]; continue; }
    const a = g.x[i] / k, b = g.y[i] / k, c = g.z[i] / k;
    PX[i] = k * a * Math.sqrt(1 - b * b / 2 - c * c / 2 + b * b * c * c / 3);
    PY[i] = k * b * Math.sqrt(1 - a * a / 2 - c * c / 2 + a * a * c * c / 3);
    PZ[i] = k * c * Math.sqrt(1 - a * a / 2 - b * b / 2 + a * a * b * b / 3);
  }
  for (const m of [solid, kept, glass, resid, red, cage]) m.geometry = sphereView ? ball : box;
}
const mk = (mat) => { const m = new T.InstancedMesh(ball, mat, g.M); m.instanceMatrix.setUsage(T.DynamicDrawUsage); m.count = 0; world.add(m); return m; };
const solid = mk(new T.MeshStandardMaterial({ roughness: .55, metalness: .05 }));
solid.instanceColor = new T.InstancedBufferAttribute(new Float32Array(g.M * 3), 3);
const glass = mk(new T.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: .22, depthWrite: false, roughness: .2 }));
glass.instanceColor = new T.InstancedBufferAttribute(new Float32Array(g.M * 3), 3);
const resid = mk(new T.MeshBasicMaterial({ color: 0x5d6a72, transparent: true, opacity: .55, depthWrite: false }));
const red = mk(new T.MeshBasicMaterial({ color: 0xff3ea5 }));
const cage = mk(new T.MeshBasicMaterial({ color: 0xff8c1a, transparent: true, opacity: .55, wireframe: true }));
const kept = mk(new T.MeshStandardMaterial({ roughness: .55, metalness: .05, transparent: true, opacity: 1 }));
kept.instanceColor = new T.InstancedBufferAttribute(new Float32Array(g.M * 3), 3);
resid.material = new T.MeshBasicMaterial({ color: 0x9aa6ad, wireframe: true, transparent: true, opacity: .8 });
const pathGeo = new T.BufferGeometry();
const paths = new T.LineSegments(pathGeo, new T.LineBasicMaterial({ color: 0xffcf70, transparent: true, opacity: .55, blending: T.AdditiveBlending, depthWrite: false }));
world.add(paths);
const kids = new Map(); for (const c of g.nc) { const p = g.parent[c]; if (!kids.has(p)) kids.set(p, []); kids.get(p).push(c); }
const view = { sep: 0, turn: new Float32Array(10), opacity: 1, paths: false, onlyOpen: false };
let fx = null;
const fxT = () => fx ? Math.min(1, (performance.now() - fx.t0) / fx.dur) : 1;
const clamp01 = v => v < 0 ? 0 : v > 1 ? 1 : v;
const motionOK = () => !matchMedia('(prefers-reduced-motion: reduce)').matches;
function dpos(i, out) {
  const f = 1 + view.sep; let x = PX[i] * f, y = PY[i] * f, z = PZ[i] * f;
  const a = view.turn[g.d[i]] * Math.PI / 180;
  if (a) { const c = Math.cos(a), sn = Math.sin(a), nx = c * x + sn * z; z = -sn * x + c * z; x = nx; }
  if (fx && fx.kind === 'seedcollapse') { const k = 1 - .92 * fxT(); x *= k; y *= k; z *= k; }
  return out.set(x, y, z);
}
function fxScale(i) {
  if (!fx) return 1;
  const t = fxT();
  if (fx.kind === 'reinflate') return clamp01((t * 1.12 - g.d[i] / 9) * 7);
  return 1;
}
const idx = { solid: [], kept: [], glass: [], resid: [], red: [], cage: [] };
let yaw = 0.75, pitch = 0.5, zoom = 1, fitDist = 46, auto = true;
function place() { const dist = fitDist * zoom; cam.position.set(dist * Math.cos(pitch) * Math.sin(yaw), dist * Math.sin(pitch), dist * Math.cos(pitch) * Math.cos(yaw)); cam.lookAt(0, 0, 0); }
function resize() { const w = stage.clientWidth, h = stage.clientHeight; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix();
  const v = cam.fov * Math.PI / 360, hz = Math.atan(Math.tan(v) * cam.aspect); fitDist = (sphereView ? 9.9 : 16.5) * (1 + view.sep) / Math.sin(Math.min(v, hz)) * 1.02; place(); }
const ro = new ResizeObserver(resize); ro.observe(stage);
layout();

/* ---------- state per voxel ---------- */
const VERIFIED = 1, CAND = 2, RESID = 3, CLASH = 4, OBS = 5, UNKNOWN = 6;
function voxelStates() {
  const out = new Uint8Array(g.M), col = new Int16Array(g.M).fill(-1), clash = new Set();
  if (st.phase === 'whole' || st.phase === 'seedrebuilt') { for (let i = 0; i < g.M; i++) { out[i] = i === g.center && st.phase === 'seedrebuilt' ? VERIFIED : (st.phase === 'seedrebuilt' ? VERIFIED : OBS); col[i] = st.truth[i]; } return { out, col, clash }; }
  const obsMap = st.obsMap || new Map();
  for (let i = 0; i < g.M; i++) { if (obsMap.has(i)) { out[i] = OBS; col[i] = obsMap.get(i); } else out[i] = UNKNOWN; }
  if (st.phase === 'seed') { out[g.center] = OBS; col[g.center] = st.seed ? st.seed.core : -1; return { out, col, clash }; }
  if (st.phase === 'gauge' && st.gauge) {
    const Y = st.gauge.interiors[st.gi % st.gauge.interiors.length];
    for (let i = 0; i < g.M; i++) if (!obsMap.has(i)) { out[i] = CAND; col[i] = Y[i]; }
    return { out, col, clash };
  }
  if (st.phase === 'm2' && st.m2) {
    const limit = st.keep === 'two' ? R : R + 1;
    for (let i = 0; i < g.M; i++) if (g.d[i] < limit && !obsMap.has(i)) {
      if (st.m2.verdict === 'CONTRADICTION') out[i] = UNKNOWN;
      else if (st.m2.forced.has(i)) { out[i] = VERIFIED; col[i] = st.m2.forced.get(i); }
      else out[i] = st.m2.complete ? CAND : RESID;
    }
    return { out, col, clash };
  }
  if (st.phase === 'rebuilt' && st.res) {
    const v = st.view, r = st.res;
    if (r.verdict === 'CONTRADICTION') {
      for (const c of clashSet()) clash.add(c);
    } else if (v) {
      const n = Math.floor(v.events.length * st.reveal);
      const shown = new Set(); for (let j = 0; j < n; j++) shown.add(v.events[j][0]);
      for (const i of v.hidden) {
        if (v.X[i] >= 0 && shown.has(i)) { out[i] = VERIFIED; col[i] = v.X[i]; }
        else if (st.reveal >= 1) { const cs = v.candidates.get(i) || []; out[i] = cs.length >= K ? RESID : CAND; col[i] = -1; }
      }
    }
  }
  return { out, col, clash };
}
function clashSet() {
  const v = st.view, s = new Set(); if (!v) return s;
  if (v.clash) {
    const c = v.clash.child; s.add(c); s.add(g.parent[c]);
    for (const o of g.nc) { if (o === c || v.X[o] < 0) continue; const p = v.X[g.parent[o]]; if (p < 0) continue; if (g.dir[o] * K + p === v.clash.cell && v.X[o] === v.clash.had) { s.add(o); s.add(g.parent[o]); break; } }
  }
  if (v.emptyAt !== undefined) { s.add(v.emptyAt); for (const o of g.nc) if (g.parent[o] === v.emptyAt && v.X[o] >= 0) s.add(o); }
  return s;
}

const m4 = new T.Matrix4(), q = new T.Quaternion(), pos = new T.Vector3(), scl = new T.Vector3(), tc = new T.Color();
let peel = 9, cut = true;
function draw() {
  const { out, col, clash } = voxelStates();
  for (const k in idx) idx[k].length = 0;
  const wrong = st.compare ? wrongSet() : new Set();
  const ghost = st.phase === 'rebuilt' && st.res && st.res.verdict === 'CONTRADICTION';
  const full = st.phase === 'whole' || st.phase === 'seedrebuilt';
  const leaving = fx && (fx.kind === 'collapse' || fx.kind === 'seedcollapse');
  for (let i = 0; i < g.M; i++) {
    if (g.d[i] > peel) continue;
    if (cut && g.x[i] > 0 && g.y[i] > 0 && g.z[i] > 0) continue;
    if (clash.has(i)) { idx.red.push(i); continue; }
    const s = out[i];
    if (st.tampered.has(i) && !ghost) idx.cage.push(i);
    if (wrong.has(i)) idx.cage.push(i);
    if (view.onlyOpen && !full && (s === OBS || s === VERIFIED)) continue;
    if ((s === OBS || s === VERIFIED) && ghost) { idx.resid.push(i); continue; }
    if (full) idx.solid.push(i);
    else if (s === OBS) idx.kept.push(i);
    else if (s === VERIFIED) idx.solid.push(i);
    else if (s === CAND) idx.glass.push(i);
    else if (s === RESID) idx.resid.push(i);
    else if (s === UNKNOWN && leaving && i !== g.center) idx.solid.push(i);
    else if (s === UNKNOWN && g.d[i] === 0) idx.resid.push(i);
  }
  const sphereK = sphereView ? .74 : 1, t = fxT();
  const ev = st.evIndex, n = st.view ? st.view.events.length : 0, w = Math.max(1, n * .06);
  const fill = (mesh, list, size, colour) => {
    list.forEach((i, j) => {
      const s = (typeof size === 'function' ? size(i) : size) * sphereK * fxScale(i);
      dpos(i, pos); scl.set(s, s, s); m4.compose(pos, q, scl); mesh.setMatrixAt(j, m4);
      if (colour) { const c = colour(i); tc.set(c[0]).multiplyScalar(c[1]); mesh.setColorAt(j, tc); }
    });
    mesh.count = list.length; mesh.instanceMatrix.needsUpdate = true; mesh.boundingSphere = null; if (colour && mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  };
  const vc = st.view && st.view.candidates;
  fill(solid, idx.solid, i => {
    if (full) return .94;
    if (out[i] === UNKNOWN) return .82 * (1 - t);
    if (ev && ev.has(i) && st.reveal < 1) return .82 * clamp01((st.reveal * n - ev.get(i)) / w);
    return .82;
  }, i => [PAL[col[i] >= 0 ? col[i] : st.truth[i]] || '#888', full ? 1 : 1.15]);
  fill(kept, idx.kept, .94, i => [PAL[col[i]] || '#888', .55]);
  kept.material.opacity = view.opacity; kept.material.depthWrite = view.opacity > .98;
  fill(glass, idx.glass, i => { if (st.phase === 'gauge') return .8; const m = vc && vc.get(i) ? vc.get(i).length : 4; return .3 + .07 * m; });
  const gaugeMode = st.phase === 'gauge';
  if (glass.material.transparent === gaugeMode) { glass.material.transparent = !gaugeMode; glass.material.opacity = gaugeMode ? 1 : .22; glass.material.depthWrite = gaugeMode; glass.material.needsUpdate = true; }
  idx.glass.forEach((i, j) => { tc.set(gaugeMode ? PAL[col[i]] : 0xcfe3ea); glass.setColorAt(j, tc); }); glass.instanceColor.needsUpdate = true;
  fill(resid, idx.resid, i => st.obsMap && st.obsMap.has(i) ? .3 : .42);
  fill(red, idx.red, 1.35);
  fill(cage, idx.cage, 1.25);
  drawPaths(out, full, ghost);
  legend(out, clash, wrong);
}
const pa = new T.Vector3(), pb = new T.Vector3();
let pathBuf = new Float32Array(0);
function drawPaths(out, full, ghost) {
  paths.visible = view.paths && !ghost && (full || st.phase === 'rebuilt');
  if (!paths.visible) return;
  const show = i => g.d[i] <= peel && !(cut && g.x[i] > 0 && g.y[i] > 0 && g.z[i] > 0);
  const segs = [];
  if (full) { for (const c of g.nc) if (show(c) && show(g.parent[c]) && fxScale(c) > .5) segs.push(g.parent[c], c); }
  else if (st.view) {
    const X = st.view.X, nShown = st.reveal >= 1 ? Infinity : Math.floor(st.view.events.length * st.reveal);
    for (const v of st.view.hidden) {
      if (X[v] < 0 || !show(v)) continue;
      if (st.evIndex && st.evIndex.has(v) && st.evIndex.get(v) >= nShown) continue;
      for (const c of kids.get(v) || []) if (X[c] >= 0 && show(c)) segs.push(v, c);
    }
  }
  if (pathBuf.length < segs.length * 3) pathBuf = new Float32Array(segs.length * 3 + 3000);
  for (let j = 0; j < segs.length; j++) { dpos(segs[j], pa); pathBuf[3 * j] = pa.x; pathBuf[3 * j + 1] = pa.y; pathBuf[3 * j + 2] = pa.z; }
  if (!pathGeo.getAttribute('position') || pathGeo.getAttribute('position').array !== pathBuf) pathGeo.setAttribute('position', new T.BufferAttribute(pathBuf, 3));
  pathGeo.getAttribute('position').needsUpdate = true; pathGeo.setDrawRange(0, segs.length); pathGeo.computeBoundingSphere();
}
function wrongSet() {
  const s = new Set();
  if (st.phase === 'rebuilt' && st.view && st.res && st.res.verdict !== 'CONTRADICTION') for (const i of st.view.hidden) if (st.view.X[i] >= 0 && st.view.X[i] !== st.truth[i]) s.add(i);
  return s;
}
function legend(out, clash, wrong) {
  const n = { [OBS]: 0, [VERIFIED]: 0, [CAND]: 0, [RESID]: 0, [UNKNOWN]: 0 };
  for (let i = 0; i < g.M; i++) n[out[i]]++;
  const items = [];
  if (st.phase === 'whole') items.push(['#d8dee9', `Grown object · ${fmt(g.M)} voxels`]);
  else if (st.phase === 'seedrebuilt') items.push(['#d8dee9', `Rebuilt from the seed · all ${fmt(g.M)} exact`]);
  else {
    const ghosted = st.phase === 'rebuilt' && st.res && st.res.verdict === 'CONTRADICTION';
    items.push(['#5a6166', `Kept${ghosted ? ', shown as dots' : ' (dimmed)'} · ${fmt(n[OBS])}`]);
    if (n[VERIFIED]) items.push(['linear-gradient(90deg,#e9c46a,#2a9d8f,#b48ead)', `Verified · ${fmt(n[VERIFIED])}`]);
    if (n[CAND]) items.push(['#cfe3ea', st.phase === 'gauge' ? `One of 7 possible insides · ${fmt(n[CAND])}` : st.phase === 'm2' ? `Proven free: more than one colour fits · ${fmt(n[CAND])}` : `Candidate · ${fmt(n[CAND])}`]);
    if (n[RESID]) items.push(['#5d6a72', `Unresolved residue · ${fmt(n[RESID])}`]);
    if (n[UNKNOWN] && st.phase !== 'gauge') items.push(['#39444c', `Unknown · ${fmt(n[UNKNOWN])}`]);
    if (clash.size) items.push(['#ff3ea5', `Contradiction · ${clash.size}`]);
    if (wrong.size) items.push(['#ff8c1a', `Proven but wrong · ${wrong.size}`]);
  }
  $('legend').innerHTML = items.map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join('');
}
const fmt = n => n.toLocaleString('en-US');

/* ---------- actions ---------- */
function setVerdict(h, p) { $('verdict').innerHTML = `<h3></h3><p></p>`; $('verdict').querySelector('h3').textContent = h; $('verdict').querySelector('p').textContent = p; }
function caption(t) { $('caption').innerHTML = t; }
function grow() {
  st.serial++; const t0 = performance.now(); const o = makeObject(st.fam, st.serial); st.decodeMs = performance.now() - t0;
  Object.assign(st, { seed: o.seed, truth: o.truth, phase: 'whole', keep: null, obs: null, obsMap: null, res: null, view: null, gauge: null, swapped: false });
  st.tampered.clear(); $('gauge').hidden = true;
  $('famnote').textContent = FAM_NOTE[st.fam];
  setVerdict('Grown', st.seed ? `Grown from a seed of ${seedBytes()} bytes into ${fmt(g.M)} voxels in ${st.decodeMs.toFixed(1)} ms.` : `${fmt(g.M)} random voxels.`);
  caption(`<b>The whole object.</b> ${SIZE} shells around one centre voxel. Drag to turn it.`);
  draw(); meters(); }
function seedBytes() { if (!st.seed) return null; return 1 + (st.seed.kind === 'table' ? 26 * K : 26) + 2 + 3 * (st.seed.exceptions || []).length; }
function collapse(keep) {
  if (keep === 'seed' && !st.seed) { setVerdict('No seed', 'A random object was not grown from a rule, so it has no seed to keep.'); return; }
  const before = st.phase;
  st.keep = keep; st.res = null; st.view = null; st.evIndex = null; st.gauge = null; st.swapped = false; st.tampered.clear();
  if (motionOK() && (before === 'whole' || before === 'seedrebuilt' || before === 'rebuilt')) fx = { kind: keep === 'seed' ? 'seedcollapse' : 'collapse', t0: performance.now(), dur: keep === 'seed' ? 1300 : 1000 };
  st.obs = {};
  if (keep === 'two') { st.obs[R] = S.shellOf(st.truth, SIZE, R); st.obs[R + 1] = S.shellOf(st.truth, SIZE, R + 1); }
  if (keep === 'one') { st.obs[R + 1] = S.shellOf(st.truth, SIZE, R + 1); }
  rebuildObsMap();
  st.phase = keep === 'seed' ? 'seed' : 'collapsed';
  $('gauge').hidden = !(keep === 'one' && st.seed && st.seed.kind === 'add' && !(st.seed.exceptions || []).length);
  const kept = keep === 'two' ? 1538 + 1946 : keep === 'one' ? 1946 : seedBytes();
  setVerdict('Collapsed', keep === 'seed' ? `Only the seed is kept: ${seedBytes()} bytes. Everything else is gone.` : `Kept ${fmt(kept)} of ${fmt(g.M)} voxels. The ${fmt(keep === 'two' ? 3375 : 4913)} inside voxels are unknown.`);
  caption(keep === 'seed' ? '<b>Collapsed to the seed.</b> One centre colour and the growth rule.' : `<b>Collapsed.</b> Only the outer ${keep === 'two' ? 'two shells remain' : 'shell remains'}. The inside is unknown.`);
  draw(); meters(); }
function rebuildObsMap() { st.obsMap = new Map(); for (const k of Object.keys(st.obs)) { const s = g.shells[k], v = st.obs[k]; for (let j = 0; j < s.length; j++) st.obsMap.set(s[j], v[j]); } }
let anim = 0;
function rebuild() {
  if (!st.keep) { setVerdict('Collapse first', 'Choose what to keep, then rebuild.'); return; }
  if (st.keep === 'seed') {
    const t0 = performance.now(); const X = S.decode(st.seed, SIZE); st.m1Ms = performance.now() - t0;
    const same = X.every((v, i) => v === st.truth[i]);
    st.phase = 'seedrebuilt'; st.res = { verdict: 'DETERMINED', seed: true };
    if (motionOK()) fx = { kind: 'reinflate', t0: performance.now(), dur: 2000 };
    setVerdict('Rebuilt exactly from the seed', `${seedBytes()} bytes grew back into all ${fmt(g.M)} voxels in ${st.m1Ms.toFixed(1)} ms${same ? ', identical to the original.' : '.'}`);
    caption('<b>Rebuilt from the seed.</b> Grown outward by the rule, exactly.'); draw(); meters(); return;
  }
  const t0 = performance.now();
  const r = S.m1(Object.fromEntries(Object.entries(st.obs).map(([k, v]) => [k, v])), { view: true });
  st.m1Ms = performance.now() - t0; st.res = r; st.view = r.view || null; st.phase = 'rebuilt'; st.gauge = null; fx = null;
  st.evIndex = r.view ? new Map(r.view.events.map((e, j) => [e[0], j])) : null;
  if (r.verdict === 'NOT_APPLICABLE') {
    st.phase = 'collapsed';
    setVerdict('Not decidable by direct algebra', 'One shell does not show how any voxel grew from its parent, so the rule cannot be read. The exact solver (M2) runs in the Windows app.' + ($('gauge').hidden ? '' : ' For an additive object you can see why: press Show the 7 hidden interiors.'));
    draw(); meters(); return;
  }
  const hidden = r.hidden_voxels || 3375;
  if (r.verdict === 'CONTRADICTION') {
    setVerdict('Contradiction: nothing inside is claimed', r.stage === 'observed transitions'
      ? 'Two outer voxels grow in the same direction from parents of the same colour, yet have different colours. No single growth rule can do that. Marked in pink.'
      : r.stage === 'inward decode' ? 'Working inward, the rebuild reached a point where no colour fits every child, or two steps demanded different rules. Marked in pink. The rebuild withdraws every claim.'
      : 'Every inside voxel was forced, but no single growth table explains every step. The rebuild withdraws every claim.');
    caption('<b>Contradiction.</b> The kept shells are shown as dots so the clash stands out in pink. They cannot come from any growth table.');
  } else {
    const cands = r.view ? [...r.view.candidates.values()] : [];
    const resid = cands.filter(c => c.length >= K).length;
    setVerdict(r.verdict === 'DETERMINED' ? 'Determined: every inside voxel verified' : 'Partly rebuilt',
      `${fmt(r.forced)} of ${fmt(hidden)} inside voxels verified, ${fmt(cands.length - resid)} candidates, ${fmt(resid)} unresolved. ${r.verdict === 'DETERMINED' ? 'One growth table explains every step.' : 'Unverified voxels are not guessed.'}`);
    caption(`<b>${r.verdict === 'DETERMINED' ? 'Rebuilt.' : 'Partly rebuilt.'}</b> Bright voxels are verified, the dim outer shells were kept, glass is a candidate and grey wire balls are unresolved.`);
  }
  cancelAnimationFrame(anim);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce || r.verdict === 'CONTRADICTION') { st.reveal = 1; draw(); }
  else { st.reveal = 0; const start = performance.now(); const step = (now) => { st.reveal = Math.min(1, (now - start) / 1600); draw(); if (st.reveal < 1) anim = requestAnimationFrame(step); }; anim = requestAnimationFrame(step); }
  meters(); }
function tamper(i) {
  if (!st.obs || st.keep === 'seed') { setVerdict('Collapse first', 'Keep one or two shells, then tamper with them.'); return; }
  if (i === undefined) { const outer = g.shells[R + 1]; i = outer[Math.floor(Math.random() * outer.length)]; }
  const k = g.d[i]; if (!st.obs[k]) return;
  const j = g.shells[k].indexOf(i); const v = st.obs[k].slice(); v[j] = (v[j] + 1) % K; st.obs[k] = v;
  st.tampered.add(i); rebuildObsMap(); st.phase = 'collapsed'; st.res = null; st.view = null;
  setVerdict('Tampered', `Voxel (${g.x[i]}, ${g.y[i]}, ${g.z[i]}) on shell ${k} now shows colour ${v[j] + 1} of 7. Press Rebuild.`);
  draw(); meters(); }
function swap() {
  if (st.keep !== 'two') { setVerdict('Keep two shells first', 'The swap pairs this object\'s shell 8 with another object\'s shell 9.'); return; }
  const other = makeObject(st.fam === 'fooled' || st.fam === 'caught' ? 'table' : st.fam, st.serial + 1000);
  st.obs[R + 1] = S.shellOf(other.truth, SIZE, R + 1); st.swapped = true; rebuildObsMap(); st.phase = 'collapsed'; st.res = null; st.view = null;
  setVerdict('Swapped', 'The outer shell now comes from a different object of the same kind, presented as if it belonged. Press Rebuild.');
  draw(); meters(); }
function showGauge() {
  const t0 = performance.now(); st.gauge = S.gaugeVariants(st.seed, [9], 9, 9, true); const ms = performance.now() - t0;
  st.phase = 'gauge'; st.gi = 0;
  setVerdict(`${st.gauge.count} different insides fit this outer shell`, `Shifting the centre colour and every step of the rule together leaves shell 9 unchanged and changes the inside (${ms.toFixed(0)} ms). These are built from the true rule, which an observer would not have.`);
  caption('<b>Same outside, different inside.</b> The view cycles through every variant.');
  draw(); meters(); }
setInterval(() => { if (st.phase === 'gauge' && st.gauge && !matchMedia('(prefers-reduced-motion: reduce)').matches) { st.gi++; caption(`<b>Variant ${st.gi % st.gauge.interiors.length + 1} of ${st.gauge.interiors.length}.</b> The outer shell is identical in all of them.`); draw(); } }, 1400);

/* ---------- meters ---------- */
async function sha(bytes) { const b = await crypto.subtle.digest('SHA-256', bytes); return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join(''); }
const enc = new TextEncoder();
async function deflated(u8) { try { const cs = new CompressionStream('deflate-raw'); const w = cs.writable.getWriter(); w.write(u8); w.close(); return (await new Response(cs.readable).arrayBuffer()).byteLength; } catch (e) { return null; } }
function routeBytes() {
  if (!st.keep || st.keep === 'seed') return null;
  const shells = Object.values(st.obs).reduce((a, v) => a + v.length, 0);
  const hidden = st.keep === 'two' ? 3375 : 4913;
  let unforced = hidden;
  if (st.res && st.res.verdict && st.res.verdict !== 'CONTRADICTION' && st.res.verdict !== 'NOT_APPLICABLE' && !st.res.seed) unforced = hidden - st.res.forced;
  const buf = new Uint8Array(shells + 2 + 3 * unforced); let o = 0;
  for (const k of Object.keys(st.obs).sort()) { buf.set(st.obs[k], o); o += st.obs[k].length; }
  buf[o++] = unforced & 255; buf[o++] = unforced >> 8;
  const forcedSet = new Set(); if (st.view && st.res.verdict !== 'CONTRADICTION') for (const i of st.view.hidden) if (st.view.X[i] >= 0) forcedSet.add(i);
  const limit = st.keep === 'two' ? R : R + 1;
  for (let i = 0; i < g.M && o < buf.length; i++) if (g.d[i] < limit && !forcedSet.has(i)) { buf[o++] = i & 255; buf[o++] = i >> 8; buf[o++] = st.truth[i]; }
  return { buf, shells, unforced };
}
let meterJob = 0;
async function meters() {
  const job = ++meterJob;
  const tkv = [['Grow (decode)', `${st.decodeMs.toFixed(2)} ms`]];
  if (st.res) tkv.push([st.res.seed ? 'Rebuild from seed' : 'Rebuild (M1)', `${st.m1Ms.toFixed(2)} ms`]);
  $('t-main').textContent = st.res ? `${st.m1Ms.toFixed(1)} ms` : `${st.decodeMs.toFixed(1)} ms`;
  $('t-kv').innerHTML = tkv.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('');
  const raw = st.truth, rawDef = await deflated(raw);
  const rows = [['Raw object', g.M, 'one byte per voxel']];
  if (rawDef) rows.push(['DEFLATE of raw', Math.min(g.M, rawDef), 'general compressor']);
  if (st.seed) rows.push(['Seed', seedBytes(), 'centre + rule' + ((st.seed.exceptions || []).length ? ' + exception' : '')]);
  const rb = routeBytes();
  if (rb) {
    const d = await deflated(rb.buf);
    rows.push([st.keep === 'two' ? 'Two shells + residue' : 'One shell + residue', Math.min(rb.buf.length, d || rb.buf.length), `${fmt(rb.unforced)} voxels stored as residue`]);
  }
  if (job !== meterJob) return;
  const max = Math.max(...rows.map(r => r[1]));
  $('bars').innerHTML = rows.map(([a, b, c]) => `<div class="bar" title="${c}"><span>${a}</span><div><i style="width:${(100 * b / max).toFixed(1)}%"></i></div><b>${fmt(b)}</b></div>`).join('');
  $('s-note').textContent = 'Shell routes store every voxel the rebuild could not verify, with its true colour, so the whole object comes back exactly. Smallest of plain and DEFLATE is shown. The experiment used LZMA.';
  const r = st.res, pk = [];
  if (r && !r.seed && r.verdict !== 'NOT_APPLICABLE') {
    pk.push(['Method', 'M1 direct algebra (port)'], ['Verdict', r.verdict + (r.stage ? ` (${r.stage})` : '')], ['Rule cells read', `${r.rule_cells_read} of 182`], ['Face rows complete', `${r.faces_fully_observed} of 6`]);
    if (r.forced !== undefined) pk.push(['Verified inside', `${fmt(r.forced)} of ${fmt(r.hidden_voxels)}`]);
    if (st.view) pk.push(['Inward passes', String(st.view.pass)]);
  } else if (r && r.seed) pk.push(['Method', 'seed-ops decode (port)'], ['Path', 'centre → shell 1 → … → shell 9'], ['Steps', `${fmt(g.M - 1)} child-from-parent steps`]);
  else pk.push(['Method', '–'], ['Status', st.phase]);
  $('path').innerHTML = pk.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('');
  const rc = [];
  if (st.obs) rc.push(['Kept shells', await sha(enc.encode(S.canon(Object.fromEntries(Object.entries(st.obs).map(([k, v]) => [k, [...v]])))))]);
  rc.push(['Engine (shell.js)', engineSha]);
  if (r && !r.seed && r.verdict !== 'NOT_APPLICABLE') rc.push(['M1 result', await sha(enc.encode(S.canon(r)))]);
  if (st.compare || st.phase === 'whole') rc.push(['True object', await sha(st.truth)]);
  if (job !== meterJob) return;
  $('rcpt').innerHTML = rc.map(([a, b]) => `<div><span>${a}</span><span class="mono">${b ? b.slice(0, 16) + '…' : '–'}</span></div>`).join('');
}

/* ---------- self-check against the Python golden vectors ---------- */
async function selfCheck() {
  $('selfresult').textContent = 'Checking…';
  const hex = u8 => [...u8].map(x => x.toString(16).padStart(2, '0')).join('');
  const unhex = h => new Uint8Array(h.match(/../g).map(x => parseInt(x, 16)));
  let ok = 0, n = 0; const fail = [];
  const check = (name, good) => { n++; if (good) ok++; else fail.push(name); };
  const dec = {};
  for (const o of golden.objects) { const X = o.seed ? S.decode(o.seed, SIZE) : unhex(o.voxels_hex); dec[o.id] = X; check('decode ' + o.id, await sha(X) === o.voxels_sha256); }
  for (const c of golden.cases) {
    const sh = {}; for (const [k, h] of Object.entries(c.shells)) sh[k] = unhex(h);
    if (c.condition === 'D' || c.condition === 'S-R') check('shells ' + c.object, Object.entries(c.shells).every(([k, h]) => hex(S.shellOf(dec[c.object], SIZE, +k)) === h));
    check('M1 ' + c.object + ' ' + c.condition, await sha(enc.encode(S.canon(S.m1(sh)))) === c.m1_sha256);
  }
  for (const p of golden.presets) {
    const X = S.decode(p.seed, SIZE); check('preset ' + p.preset, await sha(X) === p.voxels_sha256);
    const r = S.m1({ [R]: S.shellOf(X, SIZE, R), [R + 1]: S.shellOf(X, SIZE, R + 1) });
    check('M1 preset ' + p.preset, await sha(enc.encode(S.canon(r))) === p.m1_sha256);
    let w = 0; (r.forced_coords || []).forEach((c, j) => { if (X[g.index(c[0], c[1], c[2])] !== r.forced_colours[j]) w++; });
    check('wrong count ' + p.preset, w === p.wrong_forced);
  }
  for (const gg of golden.gauge) {
    const o = golden.objects.find(x => x.id === gg.object);
    for (const [cond, spec] of Object.entries(S.GAUGE)) check(`gauge ${cond}`, S.gaugeVariants(o.seed, ...spec) === gg.counts[cond]);
    check('decode size 13', await sha(S.decode(o.seed, 13)) === gg.size13_voxels_sha256);
  }
  $('selfresult').textContent = `${ok} of ${n} checks match the Python reference${fail.length ? '. Failed: ' + fail.slice(0, 4).join(', ') : ', byte for byte'}. Golden file ${golden._sha.slice(0, 12)}…`;
}

/* ---------- input ---------- */
let drag = null, moved = 0;
stage.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY }; moved = 0; auto = false; stage.setPointerCapture(e.pointerId); });
stage.addEventListener('pointermove', e => { if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved += Math.abs(dx) + Math.abs(dy); yaw -= dx * .008; pitch = Math.max(-1.45, Math.min(1.45, pitch + dy * .008)); drag = { x: e.clientX, y: e.clientY }; place(); });
stage.addEventListener('pointerup', e => { if (drag && moved < 6) pick(e); drag = null; });
stage.addEventListener('wheel', e => { e.preventDefault(); zoom = Math.max(.4, Math.min(2.4, zoom * (1 + e.deltaY * .001))); place(); }, { passive: false });
let pinch = null;
stage.addEventListener('touchmove', e => { if (e.touches.length === 2) { const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); if (pinch) { zoom = Math.max(.4, Math.min(2.4, zoom * pinch / d)); place(); } pinch = d; } }, { passive: true });
stage.addEventListener('touchend', () => { pinch = null; });
const ray = new T.Raycaster(), mouse = new T.Vector2();
function pick(e) {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, cam);
  const hits = ray.intersectObjects([solid, kept, red, glass, resid], false);
  if (!hits.length) { $('inspect').style.display = 'none'; return; }
  const h = hits[0], list = h.object === solid ? idx.solid : h.object === kept ? idx.kept : h.object === red ? idx.red : h.object === glass ? idx.glass : idx.resid;
  const i = list[h.instanceId]; if (i === undefined) return;
  if ($('tapmode').checked && st.obs && st.obsMap && st.obsMap.has(i)) { tamper(i); return; }
  inspect(i);
}
function inspect(i) {
  const el = $('inspect'), v = st.view, rows = [];
  rows.push(`Position (${g.x[i]}, ${g.y[i]}, ${g.z[i]}) · shell ${g.d[i]}`);
  if (st.obsMap && st.obsMap.has(i)) rows.push(`Kept: colour ${st.obsMap.get(i) + 1} of 7${st.tampered.has(i) ? ' (tampered)' : ''}`);
  else if (v && st.phase === 'rebuilt' && st.res.verdict !== 'CONTRADICTION') {
    if (v.X[i] >= 0) {
      rows.push(`Verified: colour ${v.X[i] + 1} of 7`);
      const kids = []; for (const c of g.nc) if (g.parent[c] === i && v.X[c] >= 0) kids.push(c);
      rows.push(`Ruled out by its ${kids.length} known ${kids.length === 1 ? 'child' : 'children'}: every other colour would give ${kids.length === 1 ? 'that child' : 'one of them'} a different colour under the rule read from the outer shells.`);
    } else { const cs = v.candidates.get(i) || []; rows.push(cs.length >= K ? 'Unresolved: nothing ruled out yet' : `Candidate: colours ${cs.map(c => c + 1).join(', ')} still possible`); }
  } else if (st.phase === 'whole' || st.phase === 'seedrebuilt') rows.push(`Colour ${st.truth[i] + 1} of 7`);
  else rows.push('Unknown');
  if (st.compare && st.truth) rows.push(`True colour: ${st.truth[i] + 1}`);
  el.innerHTML = `<h3>Voxel</h3>` + rows.map(t => `<p class="note" style="color:var(--ink);margin:4px 0"></p>`).join('');
  [...el.querySelectorAll('p')].forEach((p, j) => p.textContent = rows[j]);
  el.style.display = 'block';
}

$('grow').onclick = grow;
$('fam').onchange = e => { st.fam = e.target.value; grow(); };
$('c-two').onclick = () => collapse('two');
$('c-one').onclick = () => collapse('one');
$('c-seed').onclick = () => collapse('seed');
$('rebuild').onclick = rebuild;
addEventListener('levis-live', e => {
  if (!(e.detail.capabilities.m2 || '').startsWith('ok')) return;
  $('m2row').hidden = false;
  $('m2run').onclick = async () => {
    if (!st.obs || st.keep === 'seed' || !Object.keys(st.obs).length) { setVerdict('Collapse first', 'Keep one or two shells, then run the exact solver.'); return; }
    const pick = +$('m2budget').value, budget = pick || (st.keep === 'two' ? 90 : 150), hex = u8 => [...u8].map(x => x.toString(16).padStart(2, '0')).join('');
    setVerdict('Exact solver running', `CP-SAT is searching every interior that fits, live on this computer. Budget ${budget} s.`);
    $('m2run').disabled = true;
    try {
      const res = await window.levisPost('/api/m2', { shells: Object.fromEntries(Object.entries(st.obs).map(([k, v]) => [k, hex(v)])), budget });
      const forced = new Map(); (res.forced_coords || []).forEach((c, j) => forced.set(g.index(c[0], c[1], c[2]), res.forced_colours[j]));
      st.m2 = { verdict: res.verdict, complete: res.backbone === 'COMPLETE', forced, raw: res }; st.phase = 'm2'; st.res = null; st.view = null;
      const hidden = res.hidden_voxels, n = v => (v === null || v === undefined) ? '–' : fmt(v), secs = v => typeof v === 'number' ? v.toFixed(1) + ' s' : '–';
      const undecided = res.verdict === 'UNDECIDED' && res.forced == null && res.proven_free == null;
      let text;
      if (res.verdict === 'CONTRADICTION') text = 'No zero-exception growth table fits the kept shells at all. Nothing inside is claimed.';
      else if (undecided) text = `UNDECIDED. The ${budget} s budget ran out before the solver could even decide whether any interior fits. Nothing is claimed, and the whole inside stays unresolved. A longer budget may decide it.`;
      else if (res.backbone === 'COMPLETE') text = `${n(res.forced)} of ${n(hidden)} inside voxels are forced: every interior that fits agrees on them.`;
      else text = `The search ran out of time before it finished: ${n(res.proven_free)} voxels are proven free and ${n(res.unresolved)} are unresolved. Nothing unresolved is guessed.`;
      text += ` ${n(res.compatible_interiors_found)} different interior${res.compatible_interiors_found === 1 ? '' : 's'} found (a lower bound). ${secs(res.total_seconds)} in all; building the model took ${secs(res.model_seconds)}.`;
      setVerdict(`Exact solver: ${String(res.verdict).toLowerCase()} · backbone ${String(res.backbone).toLowerCase()}`, text);
      caption(undecided ? '<b>Undecided.</b> The solver did not finish, so the whole inside stays unresolved (wire balls).' : '<b>Exact solver result.</b> Bright voxels are forced; glass is proven free; wire balls are unresolved.');
      draw(); meters();
    } catch (err) { setVerdict('Exact solver failed', err.message); }
    finally { $('m2run').disabled = false; }
  };
});
$('gauge').onclick = showGauge;
$('tamper').onclick = () => tamper();
$('swap').onclick = swap;
$('compare').onchange = e => { st.compare = e.target.checked; draw(); meters(); };
$('cut').onchange = e => { cut = e.target.checked; draw(); };
$('cubes').onchange = e => { sphereView = !e.target.checked; layout(); resize(); draw(); };
$('sep').oninput = e => { view.sep = +e.target.value; $('sepv').textContent = view.sep ? '×' + (1 + view.sep).toFixed(2) : 'none'; resize(); draw(); };
$('opac').oninput = e => { view.opacity = +e.target.value; $('opacv').textContent = view.opacity >= 1 ? 'solid' : Math.round(view.opacity * 100) + '%'; draw(); };
$('turnshell').onchange = e => { $('turn').value = view.turn[+e.target.value]; $('turnv').textContent = view.turn[+e.target.value] + '°'; };
$('turn').oninput = e => { const k = +$('turnshell').value; view.turn[k] = +e.target.value; $('turnv').textContent = view.turn[k] + '°'; draw(); };
$('stagger').onclick = () => { for (let k = 1; k <= 9; k++) view.turn[k] = (k % 2 ? 1 : -1) * k * 9; $('turn').value = view.turn[+$('turnshell').value]; $('turnv').textContent = $('turn').value + '°'; draw(); };
$('unturn').onclick = () => { view.turn.fill(0); $('turn').value = 0; $('turnv').textContent = '0°'; draw(); };
$('paths').onchange = e => { view.paths = e.target.checked; draw(); };
$('onlyopen').onchange = e => { view.onlyOpen = e.target.checked; draw(); };
$('peel').oninput = e => { peel = +e.target.value; $('peelv').textContent = peel >= 9 ? 'all' : `to shell ${peel}`; draw(); };
$('selfcheck').onclick = () => { if (golden) selfCheck(); };

function loop() { if (document.getElementById('room-growth').hidden) { requestAnimationFrame(loop); return; } if (fx) { draw(); if (fxT() >= 1) { fx = null; draw(); } } if (auto && !matchMedia('(prefers-reduced-motion: reduce)').matches) { yaw += .0025; place(); } renderer.render(scene, cam); requestAnimationFrame(loop); }
resize(); place(); loop();

(async () => {
  try {
    const src = await (await fetch('shell.js')).arrayBuffer(); engineSha = await sha(src);
    const gb = await (await fetch('golden-shell.json')).arrayBuffer(); golden = JSON.parse(new TextDecoder().decode(gb)); golden._sha = await sha(gb);
    $('prov').textContent = `shell.js ${engineSha.slice(0, 16)}… · golden ${golden._sha.slice(0, 16)}… · Python reference: ` + Object.entries(golden.reference_sha256).map(([k, v]) => `${k} ${v.slice(0, 12)}…`).join(' · ');
  } catch (e) { $('selfresult').textContent = 'Self-check data could not be loaded here.'; }
  grow(); collapse('two'); rebuild();
})();
}

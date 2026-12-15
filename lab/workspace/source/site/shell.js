/* LEVIS Demonstrator 0.1 — shell-growth engine. JavaScript PORT of three reference modules,
   copied unchanged from FROZEN 0.1:
     seedops.py (decode)    3a4bcb8758a26a91...
     sg_m1.py   (M1)        af72863d7b045e80...
     sg_m3_gauge.py (gauge) d2a6ee5642780619...
   Conformance: engine/golden-shell.json (made by engine/py/golden_shell.py from those modules).
   Every public output must match the Python byte for byte; see engine/check_shell.js.
   The optional "view" record (forcing order, candidate sets, clash location) is display-only
   and is NOT part of the conformance surface. Authority: NONE. */
(function (root) {
  "use strict";
  const K = 7, NO_OVERRIDE = 255;
  const geoCache = new Map();

  function geometry(R) {
    if (geoCache.has(R)) return geoCache.get(R);
    const N = 2 * R + 1, M = N * N * N;
    const x = new Int16Array(M), y = new Int16Array(M), z = new Int16Array(M);
    const d = new Int16Array(M), dir = new Int8Array(M), parent = new Int32Array(M);
    let i = 0;
    for (let a = -R; a <= R; a++) for (let b = -R; b <= R; b++) for (let c = -R; c <= R; c++, i++) {
      x[i] = a; y[i] = b; z[i] = c;
      const aa = Math.abs(a), ab = Math.abs(b), ac = Math.abs(c);
      const m = Math.max(aa, ab, ac); d[i] = m;
      const sa = (m > 0 && aa === m) ? Math.sign(a) : 0;
      const sb = (m > 0 && ab === m) ? Math.sign(b) : 0;
      const sc = (m > 0 && ac === m) ? Math.sign(c) : 0;
      const code = (sa + 1) * 9 + (sb + 1) * 3 + (sc + 1);
      dir[i] = code > 13 ? code - 1 : code;
      parent[i] = ((a - sa + R) * N + (b - sb + R)) * N + (c - sc + R);
    }
    const center = (R * N + R) * N + R;
    dir[center] = -1;
    const shells = [];
    for (let k = 0; k <= R; k++) shells.push([]);
    for (let j = 0; j < M; j++) shells[d[j]].push(j);
    const shellIdx = shells.map(s => Int32Array.from(s));
    const nc = []; for (let j = 0; j < M; j++) if (d[j] > 0) nc.push(j);
    const g = { R, N, M, x, y, z, d, dir, parent, center, shells: shellIdx, nc: Int32Array.from(nc) };
    g.index = (a, b, c) => ((a + R) * N + (b + R)) * N + (c + R);
    geoCache.set(R, g);
    return g;
  }

  /* seedops.decode: seed = {kind: "table"|"add", core, rule, exceptions: [[x,y,z,colour],...]} */
  function decode(seed, R) {
    const g = geometry(R), X = new Uint8Array(g.M), override = new Uint8Array(g.M).fill(NO_OVERRIDE);
    for (const e of seed.exceptions || []) override[g.index(e[0], e[1], e[2])] = e[3];
    X[g.center] = seed.core;
    for (let k = 1; k <= R; k++) {
      for (const i of g.shells[k]) {
        const p = X[g.parent[i]];
        const v = seed.kind === "table" ? seed.rule[g.dir[i]][p] : (p + seed.rule[g.dir[i]]) % K;
        X[i] = override[i] !== NO_OVERRIDE ? override[i] : v;
      }
    }
    return X;
  }

  function shellOf(X, R, k) {
    const g = geometry(R), s = g.shells[k], out = new Uint8Array(s.length);
    for (let j = 0; j < s.length; j++) out[j] = X[s[j]];
    return out;
  }

  /* Python round(n / 182, 4), exactly (no halfway cases exist for n in 0..182). */
  function frac182(n) {
    const num = n * 10000, q = Math.floor(num / 182), rem = num - q * 182;
    return (2 * rem > 182 ? q + 1 : q) / 10000;
  }

  const FACE_DIRS = (() => {
    const out = [];
    for (let i = 0; i < 26; i++) {
      const c = i + (i >= 13 ? 1 : 0);
      const nz = [Math.floor(c / 9), Math.floor(c / 3) % 3, c % 3].filter(v => v !== 1).length;
      if (nz === 1) out.push(i);
    }
    return out;
  })();

  /* sg_m1.run(shells): shells = {k: Uint8Array in canonical order}. opts.view adds display data. */
  function m1(shells, opts) {
    opts = opts || {};
    const t0 = (typeof performance !== "undefined" ? performance : Date).now();
    const ks = Object.keys(shells).map(Number).sort((a, b) => a - b);
    if (ks.length !== 2 || ks[1] !== ks[0] + 1) {
      return { method: "M1", verdict: "NOT_APPLICABLE", reason: "needs exactly two adjacent observed shells" };
    }
    const lo = ks[0], hi = ks[1], g = geometry(hi);
    const X = new Int16Array(g.M).fill(-1);
    for (const k of ks) { const s = g.shells[k], v = shells[k]; for (let j = 0; j < s.length; j++) X[s[j]] = v[j]; }
    const hidden = []; for (let j = 0; j < g.M; j++) if (g.d[j] < lo) hidden.push(j);
    const table = new Int16Array(26 * K).fill(-1);
    const clash = [];
    const view = opts.view ? { events: [], clash: null, pass: 0 } : null;
    function learn(children) {
      for (const c of children) {
        const p = X[g.parent[c]];
        if (p < 0 || X[c] < 0) continue;
        const cell = g.dir[c] * K + p;
        if (table[cell] === -1) table[cell] = X[c];
        else if (table[cell] !== X[c]) { clash.push(c); if (view && !view.clash) view.clash = { child: c, cell, had: table[cell], got: X[c] }; }
      }
    }
    learn(g.shells[hi]);
    let read = 0; for (let j = 0; j < table.length; j++) if (table[j] >= 0) read++;
    let facesFull = 0; const faceCells = [];
    for (const f of FACE_DIRS) {
      let n = 0; for (let p = 0; p < K; p++) if (table[f * K + p] >= 0) n++;
      faceCells.push(n); if (n === K) facesFull++;
    }
    const elapsed = () => ((typeof performance !== "undefined" ? performance : Date).now() - t0) / 1000;
    const contra = (stage) => {
      const r = { method: "M1", verdict: "CONTRADICTION", stage, rule_cells_read: read,
        faces_fully_observed: facesFull, face_rows_cells_read: faceCells };
      if (view) Object.defineProperty(r, "view", { value: finishView(), enumerable: false });
      Object.defineProperty(r, "seconds", { value: elapsed(), enumerable: false });
      return r;
    };
    const children = new Map();
    for (const c of g.nc) { const p = g.parent[c]; if (!children.has(p)) children.set(p, []); children.get(p).push(c); }
    function candidates(v) {
      const possible = new Array(K).fill(true);
      for (const c of children.get(v) || []) {
        if (X[c] < 0) continue;
        const base = g.dir[c] * K;
        for (let p = 0; p < K; p++) { const t = table[base + p]; if (!(t < 0 || t === X[c])) possible[p] = false; }
      }
      return possible;
    }
    function finishView() {
      view.X = X; view.table = table; view.hidden = hidden; view.g = g; view.lo = lo; view.hi = hi;
      view.candidates = new Map();
      for (const v of hidden) if (X[v] < 0) view.candidates.set(v, candidates(v).reduce((a, ok, p) => ok ? a.concat(p) : a, []));
      return view;
    }
    if (clash.length) return contra("observed transitions");
    let changed = true;
    while (changed) {
      changed = false;
      if (view) view.pass++;
      for (let k = lo - 1; k >= 0; k--) {
        for (const v of g.shells[k]) {
          if (X[v] >= 0) continue;
          const possible = candidates(v);
          let count = 0, only = -1;
          for (let p = 0; p < K; p++) if (possible[p]) { count++; only = p; }
          if (count === 0) { if (view) view.emptyAt = v; return contra("inward decode"); }
          if (count === 1) {
            X[v] = only;
            if (view) view.events.push([v, only, view.pass]);
            learn(children.get(v) || []);
            if (clash.length) return contra("inward decode");
            changed = true;
          }
        }
      }
    }
    const forced = hidden.filter(v => X[v] >= 0);
    let verdict = "PARTIAL";
    if (forced.length === hidden.length) {
      const full = new Int16Array(26 * K).fill(-1); let ok = true;
      for (const c of g.nc) {
        const cell = g.dir[c] * K + X[g.parent[c]];
        if (full[cell] === -1) full[cell] = X[c]; else if (full[cell] !== X[c]) { ok = false; break; }
      }
      verdict = ok ? "DETERMINED" : "CONTRADICTION";
    }
    const r = { method: "M1", verdict, budget_exhausted: false, hidden_voxels: hidden.length, forced: forced.length,
      rule_cells_read: read, rule_cells_read_fraction: frac182(read), faces_fully_observed: facesFull,
      face_rows_cells_read: faceCells,
      forced_coords: forced.map(v => [g.x[v], g.y[v], g.z[v]]), forced_colours: forced.map(v => X[v]) };
    if (view) Object.defineProperty(r, "view", { value: finishView(), enumerable: false });
    Object.defineProperty(r, "seconds", { value: elapsed(), enumerable: false });
    return r;
  }

  /* sg_m3_gauge.variants for the add family: count gauge shifts that keep the observed shells. */
  const GAUGE = { "S-R": [[8], 8, 8], "S-R1": [[9], 9, 9], "D": [[8, 9], 8, 9], "V": [[13], 13, 13] };
  function gaugeVariants(seed, observed, shift, size, keep) {
    const g = geometry(size), X = decode(seed, size);
    const obs = new Uint8Array(g.M); for (const k of observed) for (const i of g.shells[k]) obs[i] = 1;
    let count = 1; const kept = keep ? [X] : null;
    for (let s = 1; s < K; s++) {
      const alt = { kind: "add", core: (seed.core + s * shift) % K, rule: seed.rule.map(r => (((r - s) % K) + K) % K), exceptions: [] };
      const Y = decode(alt, size);
      let same = true, differs = false;
      for (let i = 0; i < g.M; i++) { if (obs[i]) { if (Y[i] !== X[i]) { same = false; break; } } else if (Y[i] !== X[i]) differs = true; }
      if (same && differs) { count++; if (kept) kept.push(Y); }
    }
    return keep ? { count, interiors: kept } : count;
  }

  /* json.dumps(obj, sort_keys=True, separators=(",", ":")) for these records. */
  const FLOAT_KEYS = new Set(["rule_cells_read_fraction"]);
  function canon(v, key) {
    if (Array.isArray(v)) return "[" + v.map(e => canon(e)).join(",") + "]";
    if (v && typeof v === "object") return "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k], k)).join(",") + "}";
    if (typeof v === "number" && FLOAT_KEYS.has(key) && Number.isInteger(v)) return v.toFixed(1);
    return JSON.stringify(v);
  }

  const api = { K, geometry, decode, shellOf, m1, gaugeVariants, GAUGE, canon, FACE_DIRS, frac182 };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LevisShell = api;
})(typeof window !== "undefined" ? window : globalThis);

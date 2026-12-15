/* LEVIS Demonstrator 0.1 — W2 pathways engine. JavaScript PORT of the pure functions of w2.py
   (prototype 0.6, LAB code, not promoted): primitive validation, exact integer composition,
   frame conjugation, apply, class_id, role_view and first_difference.
   Conformance: engine/recorded-w2.json (made by engine/py/record_w2.py from w2.py itself);
   see engine/check_w2.js. LAB receipts are NOT computed here: the page shows the receipts the
   real frozen LAB issued, recorded, for routes of up to three steps. Authority: NONE. */
(function (root) {
  "use strict";
  const PRIM = {
    "rot:1": [[0, -1], [1, 0]], "rot:-1": [[0, 1], [-1, 0]],
    "reflect:x": [[1, 0], [0, -1]], "reflect:y": [[-1, 0], [0, 1]],
    "reflect:diag": [[0, 1], [1, 0]], "reflect:antidiag": [[0, -1], [-1, 0]],
  };
  const I = [[1, 0], [0, 1]], FLIP = [[1, 0], [0, -1]];
  const CORNERS = { a: [1, 1], b: [-1, 1], c: [-1, -1], d: [1, -1] }, ROLES = ["a", "b", "c", "d"];
  const P_WITNESSES = [[1, 2], [1, 0], [0, 0]];
  const MAX_STEPS = 6;
  const z = v => v === 0 ? 0 : v; // no negative zero
  const mul = (a, b) => [0, 1].map(i => [0, 1].map(j => z(a[i][0] * b[0][j] + a[i][1] * b[1][j])));
  const vec = (a, v) => [0, 1].map(i => z(a[i][0] * v[0] + a[i][1] * v[1]));

  function compose(steps) {
    let m = I, t = [0, 0];
    for (const s of steps) {
      if (s.op === "translate") { t = [z(t[0] + s.dx), z(t[1] + s.dy)]; continue; }
      const a = PRIM[s.op + ":" + (s.op === "rot" ? s.k : s.axis)];
      m = mul(a, m); t = vec(a, t);
    }
    return { M: m, t };
  }
  function canonicalMap(steps, frame) {
    let { M, t } = compose(steps);
    if (frame === "y-down") { M = mul(FLIP, mul(M, FLIP)); t = vec(FLIP, t); }
    return { M: M.map(r => r.slice()), t: t.slice() };
  }
  const apply = (m, p) => [z(m.M[0][0] * p[0] + m.M[0][1] * p[1] + m.t[0]), z(m.M[1][0] * p[0] + m.M[1][1] * p[1] + m.t[1])];
  const canon = v => Array.isArray(v) ? "[" + v.map(canon).join(",") + "]"
    : (v && typeof v === "object") ? "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}"
    : JSON.stringify(v);
  /* class_id = sha256 of the canonical JSON of {"M","t"}; sha is supplied by the caller (sync in Node, async in browsers). */
  const classBytes = m => canon({ M: m.M, t: m.t });
  function roleView(rows) {
    const where = new Map(Object.entries(CORNERS).map(([r, v]) => [v.join(","), r]));
    const mapping = {}; ROLES.forEach((r, i) => { mapping[r] = where.has(rows[i].join(",")) ? where.get(rows[i].join(",")) : null; });
    const key = a => a.map(p => p.join(",")).sort().join(";");
    return [mapping, key(rows) === key(Object.values(CORNERS))];
  }
  function firstDifference(obj, rows, target) {
    for (let i = 0; i < Math.min(rows.length, target.length); i++) {
      if (rows[i][0] !== target[i][0] || rows[i][1] !== target[i][1]) return obj === "P" ? `witness ${i + 1} (${P_WITNESSES[i][0]},${P_WITNESSES[i][1]})` : `role ${ROLES[i]}`;
    }
    return null;
  }
  const equalMaps = (a, b) => canon(a) === canon(b);
  const api = { PRIM, CORNERS, ROLES, P_WITNESSES, MAX_STEPS, compose, canonicalMap, apply, canon, classBytes, roleView, firstDifference, equalMaps };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LevisW2 = api;
})(typeof window !== "undefined" ? window : globalThis);

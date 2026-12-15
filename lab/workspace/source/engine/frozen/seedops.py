#!/usr/bin/env python3
"""LEVIS seed-operations probe 0.1  (Claude, 13 December 2026)
LAB / EXPERIMENTAL. AUTHORITY_EFFECT: NONE. Capture-only research; nothing here is admitted.

Tests GPT's relayed hypothesis (13 December):  D(T_c(E(X))) = T(X)
  E collapses a 3D structure X to a seed, T_c transforms the seed, D rebuilds it,
  T is the same transformation done on the full structure.
Is the equality exact, for which transformations, and is the seed route cheaper than the
conventional ways of not materializing (a pose, a palette, chunked storage)?

Model (PREREG section 2): a cube lattice of side 2R+1 grown shell by shell from the center.
Every voxel has one parent, one step inward along each axis at the shell's maximum, and a
facet direction (one of 26: 6 faces, 12 edges, 8 corners). Its color is
  table family: rule[direction][parent color]            (a lookup table, 26 x K)
  add family:   (parent color + rule[direction]) mod K   ("numerical color interaction")
unless an exception overrides it. Exceptions are used as parents by the next shell.

  python seedops.py --selftest     gates only, small lattice (R=3), no measured quantities
  python seedops.py --run OUTDIR   full probe at R=16; exit 1 if any DERIVED gate fails
"""
import argparse
import hashlib
import itertools
import json
import lzma
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

K = 7
RNG_SEED = 20261213
NO_OVERRIDE = 255
DIRS = [v for v in itertools.product((-1, 0, 1), repeat=3) if v != (0, 0, 0)]
GROUP = [(perm, signs) for perm in itertools.permutations(range(3))
         for signs in itertools.product((1, -1), repeat=3)]


class Geometry:
    """Lattice, shells, parents and facet directions. asymmetric=True is the control:
    edge and corner voxels step inward only along their FIRST maximal axis."""

    def __init__(self, R, asymmetric=False):
        self.R, self.N = R, 2 * R + 1
        self.M = self.N ** 3
        c = np.indices((self.N,) * 3).reshape(3, -1).T.astype(np.int64) - R
        self.coords = c
        a = np.abs(c)
        self.d = a.max(1)
        on_max = (a == self.d[:, None]) & (self.d[:, None] > 0)
        if asymmetric:
            first = np.argmax(on_max, axis=1)
            keep = np.zeros_like(on_max)
            keep[np.arange(len(c)), first] = on_max[np.arange(len(c)), first]
            on_max = keep
        sig = np.where(on_max, np.sign(c), 0)
        code = (sig[:, 0] + 1) * 9 + (sig[:, 1] + 1) * 3 + (sig[:, 2] + 1)
        self.dir_of = np.where(code > 13, code - 1, code)
        self.center = int(self.flat(np.zeros((1, 3), np.int64))[0])
        self.dir_of[self.center] = -1
        self.parent = self.flat(c - sig)
        self.shells = [np.flatnonzero(self.d == k) for k in range(R + 1)]
        self.nc = np.flatnonzero(self.d > 0)

    def flat(self, c):
        R, N = self.R, self.N
        return ((c[..., 0] + R) * N + (c[..., 1] + R)) * N + (c[..., 2] + R)


# ---------------------------------------------------------------- D and E
def decode(s, G, only=None):
    X = np.zeros(G.M, np.uint8)
    override = np.full(G.M, NO_OVERRIDE, np.uint8)
    override[s["exc_idx"]] = s["exc_col"]
    X[G.center] = s["core"]
    for k in range(1, G.R + 1):
        idx = G.shells[k] if only is None else only[k]
        if idx.size == 0:
            continue
        p = X[G.parent[idx]]
        if s["kind"] == "table":
            v = s["rule"][G.dir_of[idx], p]
        else:
            v = (p + s["rule"][G.dir_of[idx]]) % K
        o = override[idx]
        X[idx] = np.where(o != NO_OVERRIDE, o, v)
    return X


def encode(X, G, kind):
    nc = G.nc
    xv = X[nc].astype(np.int64)
    pv = X[G.parent[nc]].astype(np.int64)
    dv = G.dir_of[nc]
    if kind == "table":
        key = dv * K + pv
        counts = np.bincount(key * K + xv, minlength=26 * K * K).reshape(26 * K, K)
        rule = counts.argmax(1).astype(np.uint8).reshape(26, K)
        pred = rule.reshape(-1)[key]
    else:
        counts = np.bincount(dv * K + (xv - pv) % K, minlength=26 * K).reshape(26, K)
        rule = counts.argmax(1).astype(np.uint8)
        pred = (pv + rule[dv]) % K
    miss = pred != xv
    return {"kind": kind, "core": int(X[G.center]), "rule": rule,
            "exc_idx": nc[miss], "exc_col": X[nc][miss].astype(np.uint8)}


def serialize(s, R):
    assert (2 * R + 1) ** 3 < 65536
    head = b"LSEED1" + bytes([0 if s["kind"] == "table" else 1, R, K, s["core"]])
    n = len(s["exc_idx"])
    return (head + s["rule"].astype(np.uint8).tobytes() + n.to_bytes(4, "little")
            + s["exc_idx"].astype("<u2").tobytes() + s["exc_col"].astype(np.uint8).tobytes())


def stored(b):
    """Bytes kept: the smaller of the plain bytes and their lzma (preset 9) form."""
    return min(len(b), len(lzma.compress(b, preset=9)))


def best_seed(X, G):
    seeds = [encode(X, G, kind) for kind in ("table", "add")]
    sizes = [stored(serialize(s, G.R)) for s in seeds]
    return seeds[int(np.argmin(sizes))], min(sizes)


# ---------------------------------------------------------------- transformations
def act(g, c):
    perm, signs = g
    return c[..., list(perm)] * np.array(signs)


def rotate_raw(X, g, G):
    Y = np.empty_like(X)
    Y[G.flat(act(g, G.coords))] = X
    return Y


def rotate_seed(s, g, G):
    image = [DIRS.index(tuple(int(t) for t in v)) for v in act(g, np.array(DIRS))]
    rule = np.empty_like(s["rule"])
    rule[image] = s["rule"]
    ei = G.flat(act(g, G.coords[s["exc_idx"]]))
    order = np.argsort(ei)
    return dict(s, rule=rule, exc_idx=ei[order], exc_col=s["exc_col"][order])


def recolor_seed_table(s, pi):
    rule = np.empty_like(s["rule"])
    rule[:, pi] = pi[s["rule"]]
    return dict(s, core=int(pi[s["core"]]), rule=rule, exc_col=pi[s["exc_col"]].astype(np.uint8))


def recolor_seed_add_affine(s, a, b):
    pi = (a * np.arange(K) + b) % K
    return dict(s, core=int(pi[s["core"]]), rule=((a * s["rule"].astype(np.int64)) % K).astype(np.uint8),
                exc_col=pi[s["exc_col"]].astype(np.uint8))


AFFINE = {tuple(((a * np.arange(K) + b) % K).tolist()) for a in range(1, K) for b in range(K)}


def rotate_z_nearest(X, theta, G):
    c = G.coords
    ct, st = np.cos(theta), np.sin(theta)
    sx = np.rint(ct * c[:, 0] + st * c[:, 1]).astype(np.int64)
    sy = np.rint(-st * c[:, 0] + ct * c[:, 1]).astype(np.int64)
    inside = (np.abs(sx) <= G.R) & (np.abs(sy) <= G.R)
    Y = np.zeros_like(X)
    src = G.flat(np.stack([sx, sy, c[:, 2]], 1)[inside])
    Y[inside] = X[src]
    return Y


# ---------------------------------------------------------------- partial inflation
def closure(G, targets):
    inc = np.zeros(G.M, bool)
    frontier = np.unique(targets)
    while frontier.size:
        inc[frontier] = True
        frontier = np.unique(G.parent[frontier])
        frontier = frontier[~inc[frontier]]
    return np.flatnonzero(inc)


def wide_cone(G, targets):
    """Data-free: dependency cone if a voxel depended on ALL its inward 26-neighbours."""
    offs = np.array([v for v in itertools.product((-1, 0, 1), repeat=3)])
    inc = np.zeros(G.M, bool)
    frontier = np.unique(targets)
    while frontier.size:
        inc[frontier] = True
        c = G.coords[frontier]
        nb = (c[:, None, :] + offs[None]).reshape(-1, 3)
        dv = np.repeat(G.d[frontier], len(offs))
        ok = (np.abs(nb).max(1) <= G.R)
        nb, dv = nb[ok], dv[ok]
        ok = np.abs(nb).max(1) == dv - 1
        nxt = np.unique(G.flat(nb[ok]))
        frontier = nxt[~inc[nxt]]
    return int(inc.sum())


def chunk_cost(G, lo, hi, size):
    total = 1
    for a in range(3):
        i0, i1 = lo[a] + G.R, hi[a] + G.R
        total *= sum(min((j + 1) * size, G.N) - j * size for j in range(i0 // size, i1 // size + 1))
    return total


def region(G, lo, hi):
    c = G.coords
    m = np.all((c >= np.array(lo)) & (c <= np.array(hi)), axis=1)
    return np.flatnonzero(m)


# ---------------------------------------------------------------- populations
def populations(G, rng, n):
    P = {}
    P["P1-table"] = [{"kind": "table", "core": int(rng.integers(K)),
                      "rule": rng.integers(0, K, (26, K)).astype(np.uint8),
                      "exc_idx": np.zeros(0, np.int64), "exc_col": np.zeros(0, np.uint8)} for _ in range(n)]
    P["P1-add"] = [{"kind": "add", "core": int(rng.integers(K)),
                    "rule": rng.integers(0, K, 26).astype(np.uint8),
                    "exc_idx": np.zeros(0, np.int64), "exc_col": np.zeros(0, np.uint8)} for _ in range(n)]
    X = {name: [decode(s, G) for s in seeds] for name, seeds in P.items()}
    levels = [e for e in (1, 10, 100, 1000, 3000, 10000) if e < G.nc.size // 2]
    for e in levels:
        X[f"P2-e{e}"] = []
        for s in P["P1-table"]:
            idx = np.sort(rng.choice(G.nc, e, replace=False))
            X[f"P2-e{e}"].append(decode(dict(s, exc_idx=idx, exc_col=rng.integers(0, K, e).astype(np.uint8)), G))
    X["P3-spheres"] = []
    for _ in range(n):
        V = np.zeros(G.M, np.uint8)
        for _ in range(int(rng.integers(6, 15))):
            ctr = rng.integers(-G.R, G.R + 1, 3)
            r = int(rng.integers(max(1, G.R // 5), max(2, G.R // 2) + 1))
            V[((G.coords - ctr) ** 2).sum(1) <= r * r] = int(rng.integers(1, K))
        X["P3-spheres"].append(V)
    X["P4-random"] = [rng.integers(0, K, G.M).astype(np.uint8) for _ in range(n)]
    return P, X, levels


# ---------------------------------------------------------------- the probe
def probe(R, n, sub, outdir=None, transfer=True):
    G = Geometry(R)
    rng = np.random.default_rng(RNG_SEED)
    t0 = time.perf_counter()
    P, X, levels = populations(G, rng, n)
    res, gates, times = {"R": R, "K": K, "M": G.M, "n_per_population": n}, {}, {}

    # M1 round trip and storage
    rt_ok, storage = True, {}
    for name, objs in X.items():
        seed_sizes, raw_sizes, exc_counts = [], [], []
        for x in objs:
            for kind in ("table", "add"):
                rt_ok &= bool(np.array_equal(decode(encode(x, G, kind), G), x))
            s, size = best_seed(x, G)
            seed_sizes.append(size)
            raw_sizes.append(stored(x.tobytes()))
            exc_counts.append(int(len(s["exc_idx"])))
        storage[name] = {"seed_bytes_median": float(np.median(seed_sizes)),
                         "raw_bytes_median": float(np.median(raw_sizes)),
                         "seed_smaller_fraction": float(np.mean(np.array(seed_sizes) < np.array(raw_sizes))),
                         "exceptions_median": float(np.median(exc_counts))}
    res["M1_storage"] = storage
    gates["G1_round_trip_exact_all_objects_both_families"] = rt_ok
    times["M1"] = time.perf_counter() - t0

    # M2 the 48 cube symmetries done on the seed
    t = time.perf_counter()
    rot = {}
    for name, kind in (("P1-table", "table"), ("P1-add", "add"), (f"P2-e{levels[min(2, len(levels) - 1)]}", "table"),
                       ("P3-spheres", "table"), ("P4-random", "table")):
        ok = 0
        for x in X[name][:sub]:
            s = encode(x, G, kind)
            for g in GROUP:
                ok += bool(np.array_equal(decode(rotate_seed(s, g, G), G), rotate_raw(x, g, G)))
        rot[name] = {"exact": ok, "of": sub * len(GROUP)}
    res["M2_rotation_on_seed"] = rot
    res["M2_cells_touched"] = {"seed_table": 26 * K, "seed_add": 26, "plus": "one per exception",
                               "pose_on_raw": 1, "materialized_raw": G.M}
    gates["G2_rotation_commutes_all"] = all(v["exact"] == v["of"] for v in rot.values())
    times["M2"] = time.perf_counter() - t

    # M3 asymmetric control: the inward step breaks the lattice symmetry
    t = time.perf_counter()
    GA = Geometry(R, asymmetric=True)
    sign_only_ok, axis_fail_objects, ra_ok = True, 0, True
    for s in P["P1-table"][:sub]:
        x = decode(s, GA)
        ra_ok &= bool(np.array_equal(decode(encode(x, GA, "table"), GA), x))
        sa = encode(x, GA, "table")
        failed = 0
        for g in GROUP:
            same = bool(np.array_equal(decode(rotate_seed(sa, g, GA), GA), rotate_raw(x, g, GA)))
            if g[0] == (0, 1, 2):
                sign_only_ok &= same
            else:
                failed += not same
        axis_fail_objects += failed == 40
    res["M3_asymmetric_control"] = {"round_trip_exact": ra_ok, "sign_only_symmetries_exact": sign_only_ok,
                                    "objects_where_all_40_axis_swapping_symmetries_fail": axis_fail_objects,
                                    "of": sub}
    gates["G3_control_round_trip_and_sign_only_exact"] = ra_ok and sign_only_ok
    times["M3"] = time.perf_counter() - t

    # M4 color permutations done on the seed
    t = time.perf_counter()
    tbl_ok = tbl_n = aff_ok = aff_n = nonaff_exc = nonaff_n = 0
    for x in X["P1-table"][:sub] + X["P3-spheres"][:sub]:
        s = encode(x, G, "table")
        for _ in range(5):
            pi = rng.permutation(K).astype(np.uint8)
            tbl_ok += bool(np.array_equal(decode(recolor_seed_table(s, pi), G), pi[x]))
            tbl_n += 1
    for x in X["P1-add"][:sub]:
        s = encode(x, G, "add")
        for _ in range(5):
            a, b = int(rng.integers(1, K)), int(rng.integers(0, K))
            pi = ((a * np.arange(K) + b) % K).astype(np.uint8)
            aff_ok += bool(np.array_equal(decode(recolor_seed_add_affine(s, a, b), G), pi[x]))
            aff_n += 1
        made = 0
        while made < 10:
            pi = rng.permutation(K).astype(np.uint8)
            if tuple(pi.tolist()) in AFFINE:
                continue
            made += 1
            nonaff_exc += len(encode(pi[x], G, "add")["exc_idx"]) > 0
            nonaff_n += 1
    res["M4_recolor_on_seed"] = {"table_family_any_permutation_exact": tbl_ok, "of": tbl_n,
                                 "add_family_affine_exact": aff_ok, "affine_of": aff_n,
                                 "add_family_nonaffine_needs_exceptions": nonaff_exc, "nonaffine_of": nonaff_n,
                                 "affine_permutations": len(AFFINE), "all_permutations": 5040}
    gates["G4_recolor_exact_where_closed"] = tbl_ok == tbl_n and aff_ok == aff_n
    times["M4"] = time.perf_counter() - t

    # M5 off-lattice rotation, 30 degrees about z and back, nearest neighbour
    t = time.perf_counter()
    off = {}
    mask = (G.coords[:, 0] ** 2 + G.coords[:, 1] ** 2) <= (G.R - 2) ** 2
    for name in ("P1-table", "P3-spheres"):
        fr = [float(np.mean(rotate_z_nearest(rotate_z_nearest(x, np.pi / 6, G), -np.pi / 6, G)[mask] != x[mask]))
              for x in X[name][:sub]]
        off[name] = {"changed_fraction_min": min(fr), "changed_fraction_median": float(np.median(fr))}
    res["M5_off_lattice_rotation_round_trip"] = off
    times["M5"] = time.perf_counter() - t

    # M6 partial inflation
    t = time.perf_counter()
    h = max(1, G.R // 8)
    regions = {"center": ((-h,) * 3, (h,) * 3),
               "face": ((G.R - 2 * h, -h, -h), (G.R, h, h)),
               "corner": ((G.R - 2 * h,) * 3, (G.R,) * 3)}
    part_ok, part = True, {}
    for rname, (lo, hi) in regions.items():
        tg = region(G, lo, hi)
        cl = closure(G, tg)
        only = [np.intersect1d(G.shells[k], cl) for k in range(G.R + 1)]
        for x in X["P1-table"][:sub] + X[f"P2-e{levels[min(2, len(levels) - 1)]}"][:sub]:
            s = encode(x, G, "table")
            part_ok &= bool(np.array_equal(decode(s, G, only)[tg], x[tg]))
        part[rname] = {"region_voxels": int(tg.size), "seed_thin_rule": int(cl.size),
                       "seed_wide_rule_cone": wide_cone(G, tg),
                       "chunks_8": chunk_cost(G, lo, hi, 8), "chunks_4": chunk_cost(G, lo, hi, 4)}
    res["M6_partial_inflation_voxels_materialized"] = part
    gates["G6_partial_values_exact"] = part_ok
    times["M6"] = time.perf_counter() - t

    # M7 recombination: two halves spliced at x = 0
    t = time.perf_counter()
    fr, comp_ok, self_zero = [], True, True
    seeds = P["P1-table"]
    for i in range(n):
        a, b = seeds[i], seeds[(i + 1) % n]
        xa, xb = decode(a, G), decode(b, G)
        xs = np.where(G.coords[:, 0] > 0, xa, xb)
        fr.append(len(encode(xs, G, "table")["exc_idx"]) / G.nc.size)
        comp_ok &= bool(np.array_equal(np.where(G.coords[:, 0] > 0, decode(a, G), decode(b, G)), xs))
    for i in range(min(5, n)):
        xa = decode(seeds[i], G)
        self_zero &= len(encode(np.where(G.coords[:, 0] > 0, xa, xa), G, "table")["exc_idx"]) == 0
    res["M7_splice"] = {"single_seed_exception_fraction_min": float(min(fr)),
                        "single_seed_exception_fraction_median": float(np.median(fr)),
                        "pairs_at_or_above_10pct": int(np.sum(np.array(fr) >= 0.10)), "pairs": n,
                        "composite_node_exact": comp_ok, "self_splice_zero_exceptions": self_zero}
    gates["G7_composite_exact_and_self_splice_clean"] = comp_ok and self_zero
    times["M7"] = time.perf_counter() - t

    # M8 rule-level edit leverage
    t = time.perf_counter()
    affected = []
    for s in seeds:
        x = decode(s, G)
        for _ in range(10):
            dd, cc = int(rng.integers(26)), int(rng.integers(K))
            rule = s["rule"].copy()
            rule[dd, cc] = (rule[dd, cc] + 1 + int(rng.integers(K - 1))) % K
            affected.append(int(np.sum(decode(dict(s, rule=rule), G) != x)))
    res["M8_one_rule_cell_edit_voxels_changed"] = {"median": float(np.median(affected)),
                                                    "zero_fraction": float(np.mean(np.array(affected) == 0)),
                                                    "max": int(max(affected)), "edits": len(affected)}
    times["M8"] = time.perf_counter() - t

    # M9 transfer: an independent pure-Python decoder in a fresh isolated process
    if transfer and outdir is not None:
        t = time.perf_counter()
        tdir = Path(outdir) / "transfer-seeds"
        tdir.mkdir(parents=True, exist_ok=True)
        expected = {}
        for name in ("P1-table", "P1-add", f"P2-e{levels[min(2, len(levels) - 1)]}", "P3-spheres", "P4-random"):
            for i, x in enumerate(X[name]):
                s, _ = best_seed(x, G)
                fid = f"{name}-{i:02d}"
                (tdir / f"{fid}.seed").write_bytes(serialize(s, R))
                expected[fid] = hashlib.sha256(x.tobytes()).hexdigest()
        here = Path(__file__).resolve().parent
        out = subprocess.run([sys.executable, "-I", "-B", str(here / "transfer_decoder.py"), str(tdir)],
                             capture_output=True, text=True, timeout=1800)
        got = json.loads(out.stdout) if out.returncode == 0 else {}
        match = sum(got.get(k) == v for k, v in expected.items())
        res["M9_transfer"] = {"exact": match, "of": len(expected), "decoder": "transfer_decoder.py, pure Python"}
        gates["G9_transfer_exact"] = match == len(expected)
        times["M9"] = time.perf_counter() - t
    times["total"] = time.perf_counter() - t0
    res["gates"] = gates
    return res, times


def verdicts(res):
    """The sealed predictions (PREREG section 4), evaluated mechanically."""
    st, part = res["M1_storage"], res["M6_partial_inflation_voxels_materialized"]
    v = {}
    v["S1 DERIVED  P1-table: seed smaller than raw for every object"] = st["P1-table"]["seed_smaller_fraction"] == 1.0
    v["S2 DERIVED  P4-random: seed never smaller than raw"] = st["P4-random"]["seed_smaller_fraction"] == 0.0
    v["S3 JUDGMENT P3-spheres: raw smaller than seed for >= 80%"] = st["P3-spheres"]["seed_smaller_fraction"] <= 0.20
    v["S4 JUDGMENT P2: seed smaller at e=1000, larger at e=10000 (medians)"] = (
        st["P2-e1000"]["seed_bytes_median"] < st["P2-e1000"]["raw_bytes_median"]
        and st["P2-e10000"]["seed_bytes_median"] > st["P2-e10000"]["raw_bytes_median"])
    for g, ok in res["gates"].items():
        v[f"{g} DERIVED gate"] = ok
    m3 = res["M3_asymmetric_control"]
    v["C1 JUDGMENT control: all 40 axis-swapping symmetries fail on >= 90% of objects"] = (
        m3["objects_where_all_40_axis_swapping_symmetries_fail"] >= 0.9 * m3["of"])
    m4 = res["M4_recolor_on_seed"]
    v["R1 JUDGMENT add family: non-affine recolor needs exceptions in >= 95%"] = (
        m4["add_family_nonaffine_needs_exceptions"] >= 0.95 * m4["nonaffine_of"])
    m5 = res["M5_off_lattice_rotation_round_trip"]
    v["L1 JUDGMENT 30-degree round trip changes >= 5% (P1) and >= 1% (P3) in every object"] = (
        m5["P1-table"]["changed_fraction_min"] >= 0.05 and m5["P3-spheres"]["changed_fraction_min"] >= 0.01)
    v["Q1 DERIVED  center region: thin-rule seed materializes fewer voxels than 8^3 chunks"] = (
        part["center"]["seed_thin_rule"] < part["center"]["chunks_8"])
    v["Q2 JUDGMENT corner region: wide-rule cone > 25% of the volume"] = part["corner"]["seed_wide_rule_cone"] > 0.25 * res["M"]
    m7 = res["M7_splice"]
    v["K1 JUDGMENT splice: single seed needs >= 10% exceptions in >= 90% of pairs"] = (
        m7["pairs_at_or_above_10pct"] >= 0.9 * m7["pairs"])
    v["E1 JUDGMENT one rule-cell edit changes >= 50 voxels (median)"] = (
        res["M8_one_rule_cell_edit_voxels_changed"]["median"] >= 50)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--run", metavar="OUTDIR")
    a = ap.parse_args()
    if a.selftest:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            res, _ = probe(3, 4, 2, outdir=tmp)
        bad = [g for g, ok in res["gates"].items() if not ok]
        print(f"selftest R=3: {len(res['gates']) - len(bad)}/{len(res['gates'])} gates hold" + (f"; FAILED {bad}" if bad else ""))
        return 1 if bad else 0
    if a.run:
        out = Path(a.run)
        out.mkdir(parents=True, exist_ok=True)
        res, times = probe(16, 40, 10, outdir=out)
        res["verdicts"] = verdicts(res)
        res["environment"] = {"python": sys.version.split()[0], "numpy": np.__version__}
        (out / "results-0.1.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
        (out / "timings-0.1.json").write_text(json.dumps(times, indent=1) + "\n")
        for name, ok in res["verdicts"].items():
            print(("PASS  " if ok else "FAIL  ") + name)
        return 1 if not all(res["gates"].values()) else 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())

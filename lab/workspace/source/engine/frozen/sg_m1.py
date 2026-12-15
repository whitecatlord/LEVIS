"""LEVIS seed-ops shell growth (plan r3): M1, DIRECT ALGEBRA (conventional). FROZEN 0.1.

Applies only when two ADJACENT shells k and k+1 are observed (conditions D and C; the builder
cannot tell them apart). Model: the zero-exception TABLE family, child = rule[dir][parent].
  1 Read rule cells from every observed transition, shell k -> shell k+1:
    rule[dir(child)][colour(parent)] = colour(child). Two different values for one cell means
    no zero-exception table fits: CONTRADICTION.
  2 Decode inward, repeatedly, shell by shell. For each hidden voxel v, keep every colour p not
    ruled out by a child c of v with known colour and known cell rule[dir(c)][p]. A single
    remaining colour is FORCED. Every newly forced voxel adds its own transitions to the table
    and is checked for clashes.
  3 If every hidden voxel is forced, check that ONE table explains every transition in the
    lattice. If so, the interior is DETERMINED; a clash means CONTRADICTION.
Every forced value is implied by the observations under the model, so the method is sound. It is
not complete: voxels it cannot decide are left to M2. Verdicts: DETERMINED, CONTRADICTION,
PARTIAL, NOT_APPLICABLE.
"""
import time

import numpy as np

from sg_common import K, coords_of, geometry, shell_index


def run(shells, budget_seconds=60.0):
    t0 = time.perf_counter()
    ks = sorted(shells)
    if len(ks) != 2 or ks[1] != ks[0] + 1:
        return {"method": "M1", "verdict": "NOT_APPLICABLE", "reason": "needs exactly two adjacent observed shells"}
    lo, hi = ks
    g = geometry(hi)
    X = np.full(g["M"], -1, np.int64)
    for k in ks:
        X[shell_index(g, k)] = shells[k]
    hidden = np.flatnonzero(g["d"] < lo)
    table = -np.ones((26, K), np.int64)
    clash = []

    def learn(children):
        for c in children:
            p = X[g["parent"][c]]
            if p < 0 or X[c] < 0:
                continue
            d = g["dir"][c]
            if table[d, p] == -1:
                table[d, p] = X[c]
            elif table[d, p] != X[c]:
                clash.append(int(c))

    learn(shell_index(g, hi))
    read_cells = int((table >= 0).sum())
    codes = [i + (i >= 13) for i in range(26)]
    face_dirs = [i for i, c in enumerate(codes) if sum(v != 1 for v in (c // 9, (c // 3) % 3, c % 3)) == 1]
    faces_full = sum(bool((table[f] >= 0).all()) for f in face_dirs)
    face_cells = [int((table[f] >= 0).sum()) for f in face_dirs]
    if clash:
        return {"method": "M1", "verdict": "CONTRADICTION", "stage": "observed transitions",
                "rule_cells_read": read_cells, "faces_fully_observed": faces_full, "face_rows_cells_read": face_cells,
                "seconds": round(time.perf_counter() - t0, 4)}
    children = {}
    for c in g["nc"]:
        children.setdefault(int(g["parent"][c]), []).append(int(c))
    changed, timed_out = True, False
    while changed:
        changed = False
        for k in range(lo - 1, -1, -1):
            if time.perf_counter() - t0 > budget_seconds:
                timed_out = True
                break
            for v in shell_index(g, k):
                if X[v] >= 0:
                    continue
                possible = np.ones(K, bool)
                for c in children.get(int(v), ()):
                    if X[c] < 0:
                        continue
                    row = table[g["dir"][c]]
                    possible &= (row < 0) | (row == X[c])
                if not possible.any():
                    return {"method": "M1", "verdict": "CONTRADICTION", "stage": "inward decode",
                            "rule_cells_read": read_cells, "faces_fully_observed": faces_full, "face_rows_cells_read": face_cells,
                            "seconds": round(time.perf_counter() - t0, 4)}
                if possible.sum() == 1:
                    X[v] = int(np.flatnonzero(possible)[0])
                    learn(children.get(int(v), ()))
                    if clash:
                        return {"method": "M1", "verdict": "CONTRADICTION", "stage": "inward decode",
                                "rule_cells_read": read_cells, "faces_fully_observed": faces_full, "face_rows_cells_read": face_cells,
                                "seconds": round(time.perf_counter() - t0, 4)}
                    changed = True
        if timed_out:
            break
    forced = hidden[X[hidden] >= 0]
    verdict = "PARTIAL"
    if forced.size == hidden.size:
        full = -np.ones((26, K), np.int64)
        ok = True
        for c in g["nc"]:
            d, p = g["dir"][c], X[g["parent"][c]]
            if full[d, p] == -1:
                full[d, p] = X[c]
            elif full[d, p] != X[c]:
                ok = False
                break
        verdict = "DETERMINED" if ok else "CONTRADICTION"
    return {"method": "M1", "verdict": verdict, "budget_exhausted": timed_out,
            "hidden_voxels": int(hidden.size), "forced": int(forced.size),
            "rule_cells_read": read_cells, "rule_cells_read_fraction": round(read_cells / (26 * K), 4),
            "faces_fully_observed": faces_full, "face_rows_cells_read": face_cells,
            "forced_coords": coords_of(g, forced), "forced_colours": X[forced].astype(int).tolist(),
            "seconds": round(time.perf_counter() - t0, 4)}

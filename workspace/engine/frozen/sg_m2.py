"""LEVIS seed-ops shell growth (plan r3): M2, CP-SAT BACKBONE (conventional). FROZEN 0.1.

Adapted from seed-ops 0.2 recover_cpsat.solve_one. The model, constraints and backbone procedure
are unchanged. The difference: ANY set of observed shells is fixed as constants, and every voxel
in an unobserved shell is hidden.
  Model: the zero-exception TABLE family. One integer variable per hidden voxel and per rule
  cell; one element constraint child = rule[dir][parent] per non-centre voxel.
  Phase A  feasibility. INFEASIBLE means CONTRADICTION.
  Phase B  backbone. Repeatedly ask for an interior differing from the first one on a voxel not
           yet proven free. When none exists, the remaining voxels are FORCED.
Plan r3 fields:
  VERDICT   DETERMINED (backbone complete, zero free) | AMBIGUOUS (>= 2 distinct interiors found;
            it stands even if the backbone later times out) | CONTRADICTION | UNDECIDED
  BACKBONE  COMPLETE | INCOMPLETE
  COMPATIBLE INTERIORS: distinct interiors found, a LOWER BOUND, capped.
The budget is wall time from reading the observation (done by the caller, whose start time is
passed in) to the end of the last solver call. It includes model construction and every call.
"""
import hashlib
import time

import numpy as np
from ortools.sat.python import cp_model

from sg_common import K, coords_of, geometry, shell_index


def run(shells, t_start, budget_seconds, cap=64, workers=2):
    hi = max(shells)
    g = geometry(hi)
    M = g["M"]
    value = np.full(M, -1, np.int64)
    for k, v in shells.items():
        value[shell_index(g, k)] = v
    observed = value >= 0
    m = cp_model.CpModel()
    X = [m.new_constant(int(value[i])) if observed[i] else m.new_int_var(0, K - 1, f"x{i}") for i in range(M)]
    T = [[m.new_int_var(0, K - 1, f"t{d}_{a}") for a in range(K)] for d in range(26)]
    for v in g["nc"]:
        m.add_element(X[g["parent"][v]], T[g["dir"][v]], X[v])
    hidden = np.flatnonzero(~observed)
    t_model = time.perf_counter()
    cost = {"solves": 0, "branches": 0, "conflicts": 0, "solver_seconds": 0.0}

    def solve():
        left = budget_seconds - (time.perf_counter() - t_start)
        if left <= 0.5:
            return None, None
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = left
        s.parameters.num_workers = workers
        a = time.perf_counter()
        st = s.solve(m)
        cost["solver_seconds"] += time.perf_counter() - a
        cost["solves"] += 1
        cost["branches"] += s.num_branches
        cost["conflicts"] += s.num_conflicts
        return st, s

    found = set()
    out = {"method": "M2", "observed_shells": sorted(shells), "hidden_voxels": int(hidden.size),
           "cap": cap, "workers": workers, "budget_seconds": budget_seconds}
    st, s = solve()

    def finish(**kw):
        out.update(kw)
        out.update({"compatible_interiors_found": len(found),
                    "model_seconds": round(t_model - t_start, 4),
                    "solver_seconds": round(cost["solver_seconds"], 4),
                    "total_seconds": round(time.perf_counter() - t_start, 4),
                    "solves": cost["solves"], "branches": cost["branches"], "conflicts": cost["conflicts"]})
        return out

    if st == cp_model.INFEASIBLE:
        return finish(verdict="CONTRADICTION", backbone="COMPLETE", forced=None, proven_free=None)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return finish(verdict="UNDECIDED", backbone="INCOMPLETE", forced=None, proven_free=None,
                      stopped_by="budget before feasibility was decided")
    ref = np.array([s.value(X[i]) for i in range(M)], np.uint8)
    found.add(hashlib.sha256(ref[hidden].tobytes()).hexdigest())
    open_ = hidden.copy()
    complete = False
    while True:
        lits = []
        for v in open_:
            b = m.new_bool_var("")
            m.add(X[v] != int(ref[v])).only_enforce_if(b)
            lits.append(b)
        m.add_bool_or(lits)
        st, s = solve()
        if st is None or st == cp_model.UNKNOWN:
            break
        if st == cp_model.INFEASIBLE:
            complete = True
            break
        y = np.array([s.value(X[i]) for i in range(M)], np.uint8)
        if len(found) < cap:
            found.add(hashlib.sha256(y[hidden].tobytes()).hexdigest())
        open_ = open_[y[open_] == ref[open_]]
        if open_.size == 0:
            complete = True
            break
    freed = int(hidden.size - open_.size)
    if len(found) >= 2:
        verdict = "AMBIGUOUS"
    elif complete:
        verdict = "DETERMINED"
    else:
        verdict = "UNDECIDED"
    result = dict(verdict=verdict, backbone="COMPLETE" if complete else "INCOMPLETE",
                  proven_free=freed, reference_interior_sha256=hashlib.sha256(ref[hidden].tobytes()).hexdigest())
    if complete:
        result.update(forced=int(open_.size), forced_fraction=round(open_.size / hidden.size, 6),
                      forced_coords=coords_of(g, open_), forced_colours=ref[open_].astype(int).tolist())
    else:
        result.update(forced=None, forced_fraction=None, unresolved=int(open_.size))
    return finish(**result)

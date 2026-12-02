"""Collision rotation: do separate searches find each other, and does the scramble control tell meaning from chance?

    python -I collide.py LEVIS_PACKAGE_DIR OUT_DIR

Definitions, forecasts and the kill rule are in FORECAST_BEFORE_RUN.md, written and hashed before this ran.
LEVIS is imported read-only. One wrapper is placed around transfer._Search.judge in this process only, to keep
the output vector of every candidate the search evaluates. The search itself is unchanged: record=True makes
the set of candidates independent of the answers, so one search per task serves the real answers and all 199
shuffles.
"""
import hashlib
import json
import random
import re
import sys
import time
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
K = 199
ALPHA_C = 0.01
LIB_NAME = re.compile(r'\bL_[A-Za-z0-9_]+')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def numeric(v):
    return type(v) in (int, float) and abs(v) < 2 ** 52 and v == v


def record_search(task, lib, transfer):
    """Run the whole-function search once (record=True) and keep every numeric output vector with its names."""
    kept = []
    orig = transfer._Search.judge

    def judge(self, Z, expr, chain, cost, lib_id):
        r = orig(self, Z, expr, chain, cost, lib_id)
        if all(numeric(z) for z in Z):
            kept.append((expr, chain, tuple(LIB_NAME.findall(expr)), [float(z) for z in Z]))
        return r
    transfer._Search.judge = judge
    try:
        t0 = time.monotonic()
        found, s, _ = transfer.search(task, lib, record=True)
        secs = time.monotonic() - t0
    finally:
        transfer._Search.judge = orig
    return kept, {'evaluations': s.evals, 'exhausted': s.exhausted, 'lone_full_fits': len(found),
                  'numeric_candidates': len(kept), 'seconds': round(secs, 2)}


class Scorer:
    """Monotone closeness of every stored candidate to an answer vector, vectorised."""

    def __init__(self, kept, n):
        self.pairs = list(combinations(range(n), 2))
        Y = np.array([k[3] for k in kept], dtype=float) if kept else np.zeros((0, n))
        i, j = np.array([p[0] for p in self.pairs]), np.array([p[1] for p in self.pairs])
        self.SY = np.sign(Y[:, i] - Y[:, j]).astype(np.int8)
        self.i, self.j = i, j
        names = sorted({nm for k in kept for nm in k[2]})
        self.names = names
        self.M = np.array([[nm in k[2] for k in kept] for nm in names], dtype=np.int32).reshape(len(names), len(kept))

    def close(self, e):
        """Boolean per candidate: e is a monotone (either direction) function of the candidate's outputs."""
        e = np.asarray(e, dtype=float)
        SE = np.sign(e[self.i] - e[self.j]).astype(np.int8)
        same_y = self.SY == 0
        ok_eq = ~same_y | (SE == 0)                       # equal y must give equal e
        up = np.all(ok_eq & (same_y | (SE == 0) | (SE == self.SY)), axis=1)
        down = np.all(ok_eq & (same_y | (SE == 0) | (SE == -self.SY)), axis=1)
        return up | down

    def trail(self, close):
        hit = self.M @ close.astype(np.int32)
        return {nm for nm, h in zip(self.names, hit) if h > 0}


def affine(y, e):
    """(a, b) with e = a*y + b exactly on every example, a and b integers and a != 0; else None."""
    pts = [(Fraction(a), Fraction(b)) for a, b in zip(y, e)]
    base = pts[0]
    other = next((p for p in pts if p[0] != base[0]), None)
    if other is None:
        return None
    a = (other[1] - base[1]) / (other[0] - base[0])
    b = base[1] - a * base[0]
    if a == 0 or a.denominator != 1 or b.denominator != 1:
        return None
    if any(a * yy + b != ee for yy, ee in pts):
        return None
    return int(a), int(b)


def main():
    pkg = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(pkg))
    sys.path.insert(0, str(HERE))
    from assoc import library, transfer
    from sphere import run
    import pool
    run_record = {'forecast_sha256': sha(HERE / 'FORECAST_BEFORE_RUN.md'), 'pool_sha256': sha(HERE / 'pool.py'),
                  'collide_sha256': sha(Path(__file__)), 'python': sys.version.split()[0],
                  'levis_files_sha256': {str(p.relative_to(pkg)): sha(p) for p in
                                         sorted(list((pkg / 'assoc').glob('*.py')) + list((pkg / 'sphere').glob('*.py')))},
                  'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    (out / 'RUN_RECORD.json').write_text(json.dumps(run_record, indent=1) + '\n', encoding='utf-8')
    seed, _ = library.build_seed()
    lib = library.Library(seed)
    tasks = pool.build()
    per = {}
    t_all = time.monotonic()
    for t in tasks:
        kept, info = record_search(t, lib, transfer)
        e = [ex['expected']['value'] for ex in t['examples']]
        sc = Scorer(kept, len(e))
        t1 = time.monotonic()
        real_close = sc.close(e)
        real_trail = sc.trail(real_close)
        rng = random.Random(f'shuffle:{t["id"]}')
        hits = {nm: 0 for nm in real_trail}
        for _ in range(K):
            perm = list(e)
            rng.shuffle(perm)
            tr = sc.trail(sc.close(perm))
            for nm in real_trail:
                hits[nm] += nm in tr
        pvals = {nm: (1 + hits[nm]) / (K + 1) for nm in real_trail}
        info['shuffle_seconds'] = round(time.monotonic() - t1, 2)
        # proposals: every monotone-close candidate whose residual is affine with integer a != 0, b
        tg = transfer._with_library(t, lib)
        props = []
        idx = np.nonzero(real_close)[0]
        for ci in idx:
            expr, chain, names, y = kept[ci]
            fit = affine(y, e)
            if fit is None:
                continue
            a, b = fit
            try:
                fn = run.define(transfer._source(t, expr), t['name'], tg['globals'])
                right = 0
                for x, g in zip(t['fresh'], t['gold_fresh']):
                    k, v, _ = run.outcome(fn, [x])
                    if k == 'ok' and numeric(v) and run.canon(run.loose(a * v + b)) == run.canon(run.loose(g)):
                        right += 1
            except Exception as ex:
                right = -1
            props.append({'expr': expr, 'names': list(names), 'a': a, 'b': b,
                          'correct_on_fresh': right == len(t['fresh']), 'fresh_right': right})
        per[t['id']] = {'group': t['group'], 'family': t['family'], 'core': t['core'], 'twist': t['twist'],
                        'vocabulary_names_it': t['vocabulary_names_it'], 'search': info,
                        'raw_trail': sorted(real_trail), 'p': pvals,
                        'meaningful': sorted(nm for nm, p in pvals.items() if p <= ALPHA_C),
                        'proposals': props}
        print(f"{t['id']:<10} {t['group']:<8} cands {info['numeric_candidates']:>6} raw {len(real_trail):>3} "
              f"meaningful {len(per[t['id']]['meaningful']):>2} proposals {len(props):>4} "
              f"(correct {sum(p['correct_on_fresh'] for p in props)}) search {info['seconds']}s "
              f"shuffles {info['shuffle_seconds']}s full-fits {info['lone_full_fits']}", flush=True)
    (out / 'PER_TASK.json').write_text(json.dumps(per, indent=1) + '\n', encoding='utf-8')
    res = analyse(per)
    res['total_seconds'] = round(time.monotonic() - t_all, 1)
    (out / 'RESULTS.json').write_text(json.dumps(res, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(res['summary'], indent=1))


def _pr(pairs, same):
    tp = sum(1 for p in pairs if p in same)
    return {'collisions': len(pairs), 'same_family': tp, 'precision': round(tp / len(pairs), 3) if pairs else None,
            'recall': round(tp / len(same), 3)}


def analyse(per):
    ids = sorted(per)
    same = {(a, b) for a, b in combinations(ids, 2)
            if per[a]['family'] is not None and per[a]['family'] == per[b]['family']}
    raw, mean, where = set(), set(), {}
    for a, b in combinations(ids, 2):
        if set(per[a]['raw_trail']) & set(per[b]['raw_trail']):
            raw.add((a, b))
        shared = set(per[a]['meaningful']) & set(per[b]['meaningful'])
        if shared:
            mean.add((a, b))
            where[(a, b)] = sorted(shared)
    # corroborated proposals: both tasks of a meaningful collision at L propose the same (a, b) on L
    corro = []
    for (a, b), names in where.items():
        for nm in names:
            pa = {(p['a'], p['b']) for p in per[a]['proposals'] if nm in p['names']}
            pb = {(p['a'], p['b']) for p in per[b]['proposals'] if nm in p['names']}
            for ab in sorted(pa & pb):
                for tid in (a, b):
                    for p in per[tid]['proposals']:
                        if nm in p['names'] and (p['a'], p['b']) == ab:
                            corro.append({'task': tid, 'with': b if tid == a else a, 'at': nm, 'a': ab[0], 'b': ab[1],
                                          'expr': p['expr'], 'correct_on_fresh': p['correct_on_fresh']})
    uniq = {}
    for r in corro:
        uniq.setdefault((r['task'], r['expr'], r['a'], r['b']), r)
    corro = list(uniq.values())
    lone = [dict(p, task=t) for t in ids for p in per[t]['proposals']]

    def rate(rows):
        return {'proposals': len(rows), 'correct': sum(r['correct_on_fresh'] for r in rows),
                'wrong': sum(not r['correct_on_fresh'] for r in rows),
                'tasks_with_any': len({r['task'] for r in rows}),
                'tasks_with_a_correct_one': len({r['task'] for r in rows if r['correct_on_fresh']}),
                'tasks_with_a_wrong_one': len({r['task'] for r in rows if not r['correct_on_fresh']})}
    groups = {}
    for g in ('FAMILY', 'NOISE', 'LOWINFO'):
        ts = [t for t in ids if per[t]['group'] == g]
        groups[g] = {'tasks': len(ts),
                     'raw_trail_median': float(np.median([len(per[t]['raw_trail']) for t in ts])),
                     'tasks_with_meaningful_nearfit': sum(1 for t in ts if per[t]['meaningful']),
                     'lone': rate([r for r in lone if per[r['task']]['group'] == g]),
                     'corroborated': rate([r for r in corro if per[r['task']]['group'] == g])}
    freq_raw, freq_mean = {}, {}
    for t in ids:
        for nm in per[t]['raw_trail']:
            freq_raw[nm] = freq_raw.get(nm, 0) + 1
        for nm in per[t]['meaningful']:
            freq_mean[nm] = freq_mean.get(nm, 0) + 1
    fams = {}
    for f in sorted({per[t]['family'] for t in ids if per[t]['family']}):
        ts = [t for t in ids if per[t]['family'] == f]
        fams[f] = {'core': per[ts[0]]['core'], 'twist': per[ts[0]]['twist'],
                   'vocabulary_names_it': per[ts[0]]['vocabulary_names_it'],
                   'meaningful_collisions_inside': sum(1 for p in mean if p[0] in ts and p[1] in ts),
                   'shared_points': sorted({nm for p in mean if p[0] in ts and p[1] in ts for nm in where[p]}),
                   'corroborated_correct': sum(1 for r in corro if r['task'] in ts and r['correct_on_fresh']),
                   'corroborated_wrong': sum(1 for r in corro if r['task'] in ts and not r['correct_on_fresh']),
                   'lone_correct': sum(1 for r in lone if r['task'] in ts and r['correct_on_fresh'])}
    summary = {'raw': _pr(raw, same), 'meaningful': _pr(mean, same), 'same_family_pairs': len(same),
               'all_pairs': len(ids) * (len(ids) - 1) // 2, 'groups': groups, 'families': fams,
               'top_raw_points': sorted(freq_raw.items(), key=lambda kv: -kv[1])[:10],
               'top_meaningful_points': sorted(freq_mean.items(), key=lambda kv: -kv[1])[:10],
               'false_meaningful_collisions': sorted([list(p) + where[p] for p in mean if p not in same])[:20]}
    return {'summary': summary, 'corroborated': corro}


if __name__ == '__main__':
    main()

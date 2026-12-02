"""Collision rotation, run 3: what keeps forming when the surroundings change?

    python -I collide3.py LEVIS_PACKAGE_DIR OUT_DIR

Definitions, forecasts and limits: FORECAST_RUN3.md (written before this ran). Run 2's procedure (collide2.py,
collide.py) repeated in 8 worlds: 2 probe skies x 4 input regions. The same pool rule (pool.py) chooses the
families; each region draws new examples from each task's own generating rule.
"""
import json
import random
import sys
import time
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collide  # noqa: E402
import collide2  # noqa: E402
import pool  # noqa: E402

SKIES = ('sky3:A', 'sky3:B')
REGIONS = {'SHORT': (1, 2, -5, 9), 'LONG': (6, 12, -5, 9), 'NEGATIVE': (1, 7, -9, -1), 'MIXED': (1, 7, -9, 9)}
STABLE = 0.8
N_EX = 8


def draw(rng, region, n):
    lo_n, hi_n, lo, hi = REGIONS[region]
    return [[rng.randint(lo, hi) for _ in range(rng.randint(lo_n, hi_n))] for _ in range(n)]


def sky(seed):
    rng = random.Random(seed)
    return [[rng.randint(-5, 9) for _ in range(rng.randint(1, 7))] for _ in range(collide2.SKY_N)]


def rules():
    """The pool's tasks with their generating rules (same family draw as pool.build)."""
    pick = random.Random(pool.SEED)
    cores = pick.sample(sorted(pool.CORES), pool.FAMILIES)
    out = []
    for f in range(pool.FAMILIES):
        core, (tw_name, tw, named) = pool.CORES[cores[f]], pool.TWISTS[f]
        struct = 'LEN' if cores[f] in ('builtins.len', 'operator.length_hint') else f'F{f + 1}'
        for m in range(pool.MEMBERS):
            out.append({'id': f'fam{f + 1}_m{m + 1}', 'group': 'FAMILY', 'family': f + 1, 'structure': struct,
                        'core': cores[f], 'twist': tw_name, 'rule': lambda x, c=core, t=tw: t(c(x))})
    for k in range(pool.NOISE):
        out.append({'id': f'noise{k + 1}', 'group': 'NOISE', 'family': None, 'structure': None, 'rule': None})
    for k in range(pool.LOWINFO):
        out.append({'id': f'lowinfo{k + 1}', 'group': 'LOWINFO', 'family': None, 'structure': None,
                    'rule': lambda x: 1 if max(x) > 0 else 0})
    return out


def make_task(r, region):
    rng = random.Random(f'{pool.SEED}:{r["id"]}:{region}')
    xs = draw(rng, region, N_EX)
    if r['rule'] is None:
        ans = random.Random(f'{pool.SEED}:{r["id"]}:{region}:answers')
        ys = [ans.randint(0, 20) for _ in xs]
    else:
        ys = [r['rule'](x) for x in xs]
    return {'id': r['id'], 'name': r['id'], 'source': f'def {r["id"]}(xs):\n    return 0\n',
            'examples': [{'args': [x], 'expected': {'value': y}} for x, y in zip(xs, ys)], 'globals': {}}


def fresh(r):
    rng = random.Random(f'{pool.SEED}:{r["id"]}:fresh3')
    xs = [x for reg in REGIONS for x in draw(rng, reg, 5)]
    if r['rule'] is None:
        ans = random.Random(f'{pool.SEED}:{r["id"]}:fresh3:answers')
        return xs, [ans.randint(0, 20) for _ in xs]
    return xs, [r['rule'](x) for x in xs]


def reproduces(fn, a, b, task, run):
    for ex in task['examples']:
        v = collide2.call(fn, ex['args'][0])
        if not collide.numeric(v) or run.canon(run.loose(a * v + b)) != run.canon(run.loose(ex['expected']['value'])):
            return False
    return True


def main():
    pkg = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(pkg))
    from assoc import library, transfer
    from sphere import run
    rec = {k: collide.sha(HERE / f) for k, f in (('forecast_run3_sha256', 'FORECAST_RUN3.md'),
                                                 ('collide3_sha256', 'collide3.py'), ('collide2_sha256', 'collide2.py'),
                                                 ('collide_sha256', 'collide.py'), ('pool_sha256', 'pool.py'))}
    rec.update({'python': sys.version.split()[0], 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'levis_files_sha256': {str(p.relative_to(pkg)): collide.sha(p) for p in
                                       sorted(list((pkg / 'assoc').glob('*.py')) + list((pkg / 'sphere').glob('*.py')))}})
    (out / 'RUN_RECORD.json').write_text(json.dumps(rec, indent=1) + '\n', encoding='utf-8')
    seed, _ = library.build_seed()
    lib = library.Library(seed)
    R = rules()
    g = dict(transfer._with_library(make_task(R[0], 'MIXED'), lib)['globals'])
    g['__builtins__'] = {}
    skies = {s: sky(s) for s in SKIES}
    worlds = {}               # (sky, region) -> {tid: {'meaningful': set, 'props': [...]}}
    tasks_in = {}             # region -> {tid: task}
    looks = 0
    t0 = time.monotonic()
    for region in REGIONS:
        tasks_in[region] = {r['id']: make_task(r, region) for r in R}
        for r in R:
            t = tasks_in[region][r['id']]
            kept, info = collide.record_search(t, lib, transfer)
            e = [ex['expected']['value'] for ex in t['examples']]
            fns = [collide2.compile_chain(k[0], g) for k in kept]
            sc = collide.Scorer(kept, len(e))
            close = sc.close(e)
            perms = []
            rng = random.Random(f'shuffle:{r["id"]}:{region}')
            for _ in range(collide.K):
                pm = list(e)
                rng.shuffle(pm)
                perms.append(sc.close(pm))
            props = []
            for ci in np.nonzero(close)[0]:
                fit = collide.affine(kept[ci][3], e)
                if fit:
                    props.append((int(ci), kept[ci][0], fit[0], fit[1]))
            for s in SKIES:
                keys = [collide2.point([collide2.call(fn, x) for x in skies[s]]) for fn in fns]
                pts = sorted(set(keys), key=repr)
                pid = {k: i for i, k in enumerate(pts)}
                M = np.zeros((len(pts), len(kept)), dtype=np.int32)
                for ci, k in enumerate(keys):
                    M[pid[k], ci] = 1
                sc.names, sc.M = [json.dumps(k) for k in pts], M
                trail = sc.trail(close)
                hits = {p: 0 for p in trail}
                for pc in perms:
                    tr = sc.trail(pc)
                    for p in trail:
                        hits[p] += p in tr
                looks += len(trail)
                mean = {p for p in trail if (1 + hits[p]) / (collide.K + 1) <= collide.ALPHA_C}
                worlds.setdefault((s, region), {})[r['id']] = {
                    'meaningful': mean, 'props': [(ci, ex, a, b, json.dumps(keys[ci])) for ci, ex, a, b in props],
                    'fns': fns}
            print(f"{region:<8} {r['id']:<10} cands {info['numeric_candidates']:>6} close {int(close.sum()):>5} "
                  f"meaningful(skyA/B) {len(worlds[(SKIES[0], region)][r['id']]['meaningful'])}/"
                  f"{len(worlds[(SKIES[1], region)][r['id']]['meaningful'])} props {len(props)} "
                  f"search {info['seconds']}s", flush=True)
    ids = [r['id'] for r in R]
    meta = {r['id']: r for r in R}
    pair_hits = {p: 0 for p in combinations(ids, 2)}
    cross_seen = {}           # (task, partner, expr, a, b) -> worlds where it cross-predicted
    for w, per in worlds.items():
        region = w[1]
        for a, b in combinations(ids, 2):
            shared = per[a]['meaningful'] & per[b]['meaningful']
            if not shared:
                continue
            pair_hits[(a, b)] += 1
            for src, dst in ((a, b), (b, a)):
                for ci, ex, aa, bb, pt in per[src]['props']:
                    if pt in shared and reproduces(per[src]['fns'][ci], aa, bb, tasks_in[region][dst], run):
                        cross_seen.setdefault((src, dst, ex, aa, bb), []).append(list(w))
    nw = len(worlds)
    stability = {p: h / nw for p, h in pair_hits.items()}
    same = {p for p in pair_hits if meta[p[0]]['structure'] and meta[p[0]]['structure'] == meta[p[1]]['structure']}
    inv = {p for p, s in stability.items() if s >= STABLE}
    tp = len(inv & same)
    # stable proposals: re-evaluated in every world, on the task's and the partner's own examples there
    stable_props = []
    for (src, dst, ex, aa, bb), ws in sorted(cross_seen.items()):
        fn = collide2.compile_chain(ex, g)
        held = 0
        for (s, region) in worlds:
            held += (reproduces(fn, aa, bb, tasks_in[region][src], run) and
                     reproduces(fn, aa, bb, tasks_in[region][dst], run))
        frac = held / nw
        right = 0
        for tid in (src, dst):
            xs, gold = fresh(meta[tid])
            for x, y in zip(xs, gold):
                v = collide2.call(fn, x)
                right += collide.numeric(v) and run.canon(run.loose(aa * v + bb)) == run.canon(run.loose(y))
        stable_props.append({'task': src, 'partner': dst, 'expr': ex, 'a': aa, 'b': bb, 'cross_predicted_in': len(ws),
                             'reproduces_in_worlds': held, 'stable': frac >= STABLE, 'fresh_right_of_40': right,
                             'correct': right == 40})

    def task_rate(rows):
        ts = {r['task'] for r in rows}
        wrong = {r['task'] for r in rows if not r['correct']}
        return {'rows': len(rows), 'tasks_with_any': len(ts), 'tasks_with_a_wrong_one': len(wrong),
                'tasks_with_only_correct': len(ts - wrong), 'wrong_rows': sum(not r['correct'] for r in rows)}
    st = [r for r in stable_props if r['stable']]
    summary = {
        'worlds': nw, 'looks_scored': looks, 'same_structure_pairs': len(same),
        'candidate_invariants': {'pairs': len(inv), 'same_structure': tp,
                                 'precision': round(tp / len(inv), 3) if inv else None,
                                 'recall': round(tp / len(same), 3)},
        'invariants_outside_structure': sorted([list(p) + [stability[p]] for p in inv - same]),
        'fam1_x_fam6_stability': {f'{a}~{b}': stability[(a, b)] for a, b in pair_hits
                                  if {a[:4], b[:4]} == {'fam1', 'fam6'} and stability[(a, b)] > 0},
        'decoys_in_an_invariant': sorted({t for p in inv for t in p if meta[t]['group'] != 'FAMILY'}),
        'same_structure_stability': {f'{a}~{b}': stability[(a, b)] for a, b in sorted(same)},
        'cross_predicted_any_world': task_rate(stable_props),
        'stable_proposals': task_rate(st),
        'family5_max_lookalikes': sorted({(r['expr'], r['reproduces_in_worlds'], r['stable']) for r in stable_props
                                          if r['task'].startswith('fam5') and any(
                                              k in r['expr'] for k in ('L_builtins_abs(L_builtins_max',
                                                                       'L_math_gcd(L_builtins_max',
                                                                       'L_math_lcm(L_builtins_max'))}),
        'families_with_a_correct_stable_proposal': sorted({meta[r['task']]['family'] for r in st if r['correct']}),
        'seconds': round(time.monotonic() - t0, 1)}
    (out / 'RESULTS.json').write_text(json.dumps({'summary': summary, 'pair_stability': {f'{a}~{b}': s for (a, b), s in
                                                                                          stability.items() if s > 0},
                                                  'proposals': stable_props}, indent=1, default=list) + '\n',
                                      encoding='utf-8')
    print(json.dumps(summary, indent=1, default=list))


if __name__ == '__main__':
    main()

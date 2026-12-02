"""Collision rotation, run 2: crossings at behaviours on a common sky, corroboration by cross-prediction.

    python -I collide2.py LEVIS_PACKAGE_DIR OUT_DIR

Definitions, forecasts and the kill rule: FORECAST_RUN2.md (written after run 1 failed, before this ran).
The search, the pool, the closeness rule and the scramble control are run 1's (collide.py, pool.py), unchanged.
"""
import copy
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

SKY_N = 24
ALPHA_C = collide.ALPHA_C
K = collide.K


def sky():
    rng = random.Random('sky:20261202')
    return [[rng.randint(-5, 9) for _ in range(rng.randint(1, 7))] for _ in range(SKY_N)]


def compile_chain(expr, g):
    return eval('lambda xs: ' + expr, g)


def call(fn, x):
    try:
        v = fn(copy.deepcopy(x))
    except BaseException as e:                    # a library resource limit is a BaseException (StepLimit)
        if isinstance(e, KeyboardInterrupt):
            raise
        return ('ERR',)
    return v


def point(outs):
    """Rank pattern on the sky, read upward or downward, whichever is smaller. Errors and non-numbers marked."""
    nums = sorted({v for v in outs if collide.numeric(v)})
    rank = {v: i for i, v in enumerate(nums)}
    up = tuple(rank[v] if collide.numeric(v) else (-1 if v == ('ERR',) else -2) for v in outs)
    top = len(nums) - 1
    down = tuple(top - r if r >= 0 else r for r in up)
    return min(up, down)


def main():
    pkg = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(pkg))
    from assoc import library, transfer
    from sphere import run
    import pool
    rec = {'forecast_run2_sha256': collide.sha(HERE / 'FORECAST_RUN2.md'),
           'forecast_run1_sha256': collide.sha(HERE / 'FORECAST_BEFORE_RUN.md'),
           'collide2_sha256': collide.sha(Path(__file__)), 'collide_sha256': collide.sha(HERE / 'collide.py'),
           'pool_sha256': collide.sha(HERE / 'pool.py'), 'python': sys.version.split()[0],
           'levis_files_sha256': {str(p.relative_to(pkg)): collide.sha(p) for p in
                                  sorted(list((pkg / 'assoc').glob('*.py')) + list((pkg / 'sphere').glob('*.py')))},
           'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    (out / 'RUN_RECORD.json').write_text(json.dumps(rec, indent=1) + '\n', encoding='utf-8')
    seed, _ = library.build_seed()
    lib = library.Library(seed)
    SKY = sky()
    tasks = {t['id']: t for t in pool.build()}
    per, fns = {}, {}
    t_all = time.monotonic()
    for tid, t in tasks.items():
        kept, info = collide.record_search(t, lib, transfer)
        g = dict(transfer._with_library(t, lib)['globals'])
        g['__builtins__'] = {}
        t1 = time.monotonic()
        keys, chain_fn = [], []
        for expr, chain, names, y in kept:
            fn = compile_chain(expr, g)
            chain_fn.append(fn)
            keys.append(point([call(fn, x) for x in SKY]))
        info['sky_seconds'] = round(time.monotonic() - t1, 2)
        e = [ex['expected']['value'] for ex in t['examples']]
        sc = collide.Scorer(kept, len(e))
        pts = sorted(set(keys), key=repr)
        pid = {k: i for i, k in enumerate(pts)}
        sc.names = [f'P{i}' for i in range(len(pts))]
        M = np.zeros((len(pts), len(kept)), dtype=np.int32)
        for ci, k in enumerate(keys):
            M[pid[k], ci] = 1
        sc.M = M
        close = sc.close(e)
        trail = sc.trail(close)
        rng = random.Random(f'shuffle:{tid}')
        hits = {p: 0 for p in trail}
        for _ in range(K):
            perm = list(e)
            rng.shuffle(perm)
            tr = sc.trail(sc.close(perm))
            for p in trail:
                hits[p] += p in tr
        pv = {p: (1 + hits[p]) / (K + 1) for p in trail}
        # points as portable keys (the rank pattern itself), so tasks can be compared
        name_of = {f'P{i}': json.dumps(k) for i, k in enumerate(pts)}
        props = []
        for ci in np.nonzero(close)[0]:
            fit = collide.affine(kept[ci][3], e)
            if fit is None:
                continue
            a, b = fit
            fresh_right = 0
            for x, gold in zip(t['fresh'], t['gold_fresh']):
                v = call(chain_fn[ci], x)
                if collide.numeric(v) and run.canon(run.loose(a * v + b)) == run.canon(run.loose(gold)):
                    fresh_right += 1
            props.append({'ci': int(ci), 'expr': kept[ci][0], 'point': json.dumps(keys[ci]), 'a': a, 'b': b,
                          'correct_on_own_fresh': fresh_right == len(t['fresh'])})
        fns[tid] = (chain_fn, kept)
        per[tid] = {'group': t['group'], 'family': t['family'], 'core': t['core'], 'twist': t['twist'],
                    'search': info, 'raw_points': sorted(name_of[p] for p in trail),
                    'meaningful_points': sorted(name_of[p] for p in trail if pv[p] <= ALPHA_C),
                    'min_p': min(pv.values()) if pv else None, 'proposals': props,
                    'chains_at_meaningful_points': {name_of[p]: sorted({kept[ci][0] for ci in range(len(kept))
                                                                        if pid[keys[ci]] == int(p[1:]) and close[ci]})[:6]
                                                    for p in trail if pv[p] <= ALPHA_C}}
        print(f"{tid:<10} {t['group']:<8} raw {len(trail):>3} meaningful {len(per[tid]['meaningful_points']):>2} "
              f"proposals {len(props):>4} search {info['seconds']}s sky {info['sky_seconds']}s", flush=True)
    # cross-prediction
    ids = sorted(per)
    same = {(a, b) for a, b in combinations(ids, 2)
            if per[a]['family'] is not None and per[a]['family'] == per[b]['family']}
    raw, mean, where = set(), set(), {}
    for a, b in combinations(ids, 2):
        if set(per[a]['raw_points']) & set(per[b]['raw_points']):
            raw.add((a, b))
        sh = set(per[a]['meaningful_points']) & set(per[b]['meaningful_points'])
        if sh:
            mean.add((a, b))
            where[(a, b)] = sorted(sh)
    cross = []
    for (a, b), pts_ in where.items():
        for src, dst in ((a, b), (b, a)):
            chain_fn, _ = fns[src]
            for pr in per[src]['proposals']:
                if pr['point'] not in pts_:
                    continue
                fn = chain_fn[pr['ci']]
                ok_dst = all(collide.numeric(v := call(fn, ex['args'][0])) and
                             run.canon(run.loose(pr['a'] * v + pr['b'])) == run.canon(run.loose(ex['expected']['value']))
                             for ex in tasks[dst]['examples'])
                if not ok_dst:
                    continue
                right = 0
                for tt in (tasks[src], tasks[dst]):
                    for x, gold in zip(tt['fresh'], tt['gold_fresh']):
                        v = call(fn, x)
                        right += collide.numeric(v) and run.canon(run.loose(pr['a'] * v + pr['b'])) == run.canon(run.loose(gold))
                cross.append({'task': src, 'predicted': dst, 'expr': pr['expr'], 'a': pr['a'], 'b': pr['b'],
                              'correct_on_both_fresh': right == 40, 'fresh_right_of_40': right})

    def task_rate(rows, key):
        ts = {r['task'] for r in rows}
        wrong = {r['task'] for r in rows if not r[key]}
        return {'rows': len(rows), 'tasks_with_any': len(ts), 'tasks_with_a_wrong_one': len(wrong),
                'tasks_with_only_correct': len(ts - wrong), 'wrong_rows': sum(not r[key] for r in rows)}
    lone = [dict(p, task=t) for t in ids for p in per[t]['proposals']]
    decoys = [t for t in ids if per[t]['group'] != 'FAMILY']
    fam_detail = {}
    for f in sorted({per[t]['family'] for t in ids if per[t]['family']}):
        ts = [t for t in ids if per[t]['family'] == f]
        fam_detail[f] = {'core': per[ts[0]]['core'], 'twist': per[ts[0]]['twist'],
                         'meaningful_pairs_inside': sum(1 for p in mean if p[0] in ts and p[1] in ts),
                         'meaningful_pairs_outside': sum(1 for p in mean if (p[0] in ts) != (p[1] in ts)),
                         'cross_predicted': task_rate([r for r in cross if r['task'] in ts], 'correct_on_both_fresh'),
                         'lone': task_rate([r for r in lone if r['task'] in ts], 'correct_on_own_fresh')}
    summary = {'raw': collide._pr(raw, same), 'meaningful': collide._pr(mean, same),
               'decoys_in_a_meaningful_collision': sorted({t for p in mean for t in p if t in decoys}),
               'lone_family': task_rate([r for r in lone if per[r['task']]['group'] == 'FAMILY'], 'correct_on_own_fresh'),
               'lone_decoys': task_rate([r for r in lone if per[r['task']]['group'] != 'FAMILY'], 'correct_on_own_fresh'),
               'cross_predicted': task_rate(cross, 'correct_on_both_fresh'), 'families': fam_detail,
               'false_meaningful_collisions': [[p[0], p[1], len(where[p])] for p in sorted(mean - same)],
               'twins_len_length_hint': point([call(compile_chain('L_builtins_len(xs)', g), x) for x in SKY]) ==
               point([call(compile_chain('L_operator_length_hint(xs)', g), x) for x in SKY]),
               'total_seconds': round(time.monotonic() - t_all, 1)}
    (out / 'PER_TASK.json').write_text(json.dumps(per, indent=1, default=str) + '\n', encoding='utf-8')
    (out / 'RESULTS.json').write_text(json.dumps({'summary': summary, 'cross_predicted': cross}, indent=1) + '\n',
                                      encoding='utf-8')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()

"""A1 harness: does matching by shape find a cross-discipline equivalent more often than matching by words?

    python -I -m assoc.a1 PAIRS.json OUT.json

PAIRS.json is written blind by Codex: [{"target": {task}, "equivalent": "<library qual>"}, ...]. Each target
is a task in the sphere's shape (name, source, examples). For each, the library is ranked twice:
  shape  fingerprint order (fingerprint.py), names and docs never seen
  words  BM25 over the library's names and first doc lines, with the target's name and source identifiers
         as the query (Robertson & Zaragoza 2009, k1 = 1.5, b = 0.75; written from the formula)
A hit is the equivalent in the top 5. The decision is a one-sided exact McNemar test at alpha 0.05 on the
pairs where the two methods disagree (b: shape hit, words miss; c: words hit, shape miss).
"""
import json
import math
import re
import sys
from collections import Counter
from math import comb

from . import fingerprint

ALPHA = 0.05
TOP = 5


def tokens(text):
    parts = re.findall(r'[A-Za-z][a-z]*|[0-9]+', text or '')
    return [p.lower() for p in parts if len(p) > 1]


def bm25_rank(query, docs, k1=1.5, b=0.75):
    n = len(docs)
    avg = sum(len(d) for d in docs) / n if n else 0
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in query:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append((-s, i))
    return [i for _, i in sorted(scores)]


def shape_rank(task, entries):
    tfp = fingerprint.target_fingerprint(task)
    tw = tfp.get('wl')
    scored = []
    for i, e in enumerate(entries):
        s = fingerprint.order_score(e, tfp, task)
        if e.get('source'):
            s += fingerprint.wl_similarity(tw, fingerprint.wl_labels(e['source']))
        scored.append((-s, e['qual'], i))
    return [i for _, _, i in sorted(scored)]


def mcnemar_one_sided(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return sum(comb(n, k) for k in range(b, n + 1)) / 2 ** n


def run_pairs(pairs, entries):
    rows = []
    docs = [tokens(e['qual'] + ' ' + e.get('doc', '')) for e in entries]
    quals = [e['qual'] for e in entries]
    for p in pairs:
        t = p['target']
        want = p['equivalent']
        if want not in quals:
            rows.append({'target': t.get('name'), 'error': 'EQUIVALENT_NOT_IN_LIBRARY'})
            continue
        k = quals.index(want)
        s_rank = shape_rank(t, entries).index(k) + 1
        w_rank = bm25_rank(tokens(t.get('name', '') + ' ' + t.get('source', '')), docs).index(k) + 1
        rows.append({'target': t.get('name'), 'equivalent': want, 'shape_rank': s_rank, 'words_rank': w_rank,
                     'shape_hit': s_rank <= TOP, 'words_hit': w_rank <= TOP})
    ok = [r for r in rows if 'error' not in r]
    b = sum(r['shape_hit'] and not r['words_hit'] for r in ok)
    c = sum(r['words_hit'] and not r['shape_hit'] for r in ok)
    p = mcnemar_one_sided(b, c)
    return {'pairs': len(pairs), 'scored': len(ok), 'shape_hits': sum(r['shape_hit'] for r in ok),
            'words_hits': sum(r['words_hit'] for r in ok), 'b_shape_only': b, 'c_words_only': c,
            'p_one_sided': p, 'decision': 'SHAPE_BEATS_WORDS' if p < ALPHA else 'NO_LARGE_EFFECT_SHOWN',
            'note': 'A non-significant result means no large effect was shown, not that there is no effect.',
            'rows': rows}


def main(argv=None):
    argv = argv or sys.argv[1:]
    from . import library
    seed, _ = library.build_seed()
    pairs = json.loads(open(argv[0], encoding='utf-8').read())
    out = run_pairs(pairs, seed)
    open(argv[1], 'w', encoding='utf-8').write(json.dumps(out, indent=1) + '\n')
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}))


if __name__ == '__main__':
    main()

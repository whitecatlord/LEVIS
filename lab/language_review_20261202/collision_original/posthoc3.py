"""Run 3, read after the fact (NOT a pass): stability counted only over the worlds where the scramble test could speak.

A world is checkable for a pair when both tasks' answers there have at least 1/ALPHA = 100 distinct pairings;
with fewer, p can never reach 0.01, so no crossing can be meaningful there whatever the truth (the same
arithmetic as coincidence.py). Run 3 counted those silent worlds as 'did not re-form'.
"""
import json
import math
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collide3  # noqa: E402

res = json.loads((HERE / 'OUT_RUN3' / 'RESULTS.json').read_text())
stab = res['pair_stability']
R = collide3.rules()
meta = {r['id']: r for r in R}


def pairings(e):
    n = math.factorial(len(e))
    for c in Counter(e).values():
        n //= math.factorial(c)
    return n


speak = {}
for r in R:
    for region in collide3.REGIONS:
        t = collide3.make_task(r, region)
        speak[(r['id'], region)] = pairings([ex['expected']['value'] for ex in t['examples']]) >= 100
ids = [r['id'] for r in R]
same = {(a, b) for a, b in combinations(ids, 2) if meta[a]['structure'] and meta[a]['structure'] == meta[b]['structure']}
rows, inv = {}, set()
for a, b in combinations(ids, 2):
    checkable = 2 * sum(speak[(a, rg)] and speak[(b, rg)] for rg in collide3.REGIONS)
    hits = round(stab.get(f'{a}~{b}', 0) * 8)
    s = hits / checkable if checkable else None
    rows[f'{a}~{b}'] = {'hits': hits, 'checkable_worlds': checkable, 'stability_when_checkable': s}
    if checkable >= 4 and s is not None and s >= 0.8:
        inv.add((a, b))
tp = len(inv & same)
out = {'note': 'POST HOC. Not a pass of R3-F1; it shows what the next stability rule must count.',
       'silent_task_regions': sorted(f'{t}:{rg}' for (t, rg), ok in speak.items() if not ok and meta[t]['group'] == 'FAMILY'),
       'invariants': len(inv), 'same_structure': tp, 'precision': round(tp / len(inv), 3) if inv else None,
       'recall': round(tp / len(same), 3), 'outside_structure': sorted(f'{a}~{b}' for a, b in inv - same),
       'same_structure_detail': {f'{a}~{b}': rows[f'{a}~{b}'] for a, b in sorted(same)},
       'fam1_x_fam6': {k: v for k, v in rows.items() if {k[:4], k.split('~')[1][:4]} == {'fam1', 'fam6'} and v['hits']}}
(HERE / 'OUT_RUN3' / 'POSTHOC_CHECKABLE_WORLDS.json').write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
print(json.dumps({k: v for k, v in out.items() if k != 'same_structure_detail'}, indent=1))
print({k: (v['hits'], v['checkable_worlds']) for k, v in out['same_structure_detail'].items()})

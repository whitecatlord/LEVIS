"""Association at a seam of the sphere tree: fill a missing stage with a library sphere, wrapped.

The tree's own fill_gap (sphere/tree.py) rebuilds a missing stage from the small expression language.
When that finds nothing, this offers library spheres in the same wrapper forms as transfer.py (inner
adapter, core, inverse) and keeps only the stages whose whole pipeline reproduces the parent's numbers
AND whose neighbours' rules accept them. Same budget honesty: running out is INCOMPLETE.
"""
from sphere import run, tree

from . import basis, transfer


def fill_gap(stages, table, position, lib, budget=20_000):
    if not isinstance(position, int) or not 0 <= position <= len(stages):
        return [], [{'refused': 'POSITION_OUT_OF_RANGE'}], {'incomplete': False}
    if not table:
        return [], [], {'incomplete': False}
    seam_in = []
    for inp, _ in table:
        try:
            seam_in.append(tree.run_pipeline(stages[:position], inp)[-1])
        except Exception as e:
            return [], [{'refused': 'SEAM_RAISED', 'raised': type(e).__name__}], {'incomplete': False}
    unary = [e for e in lib.entries() if e['arity'] == 1]
    inners = [('identity', None, None)] + [(n, f, inv) for n, (f, inv) in sorted(basis.IN_ADAPTERS.items())]
    found, rejected, tried, seen = [], [], 0, set()
    for a_name, a_fn, inv in inners:
        for e in unary:
            for mapped in (False, True):
                for outer in ((None, None), (inv, basis.IN_ADAPTERS[inv][0]) if inv else (None, None)):
                    tried += 1
                    if tried > budget:
                        return found, rejected, {'incomplete': True, 'tried': tried}

                    def stage_fn(x, a_fn=a_fn, f=e['fn'], mapped=mapped, o=outer[1]):
                        v = a_fn(x) if a_fn else x
                        v = basis.hs_map(f, v) if mapped else f(v)
                        return o(v) if o else v
                    outs = [transfer.apply(stage_fn, v) for v in seam_in]
                    key = run.canon([list(o) if transfer._is_err(o) else o for o in outs])
                    if key in seen or all(transfer._is_err(o) for o in outs):
                        continue
                    seen.add(key)
                    label = (f"{(outer[0] + ' . ') if outer[0] else ''}{'map ' if mapped else ''}{e['qual']}"
                             f"{(' . ' + a_name) if a_fn else ''}")
                    st = tree.Sphere(f'assoc<{label}>', fn=stage_fn)
                    state, rep = tree.locate(stages[:position] + [st] + stages[position:], table)
                    if state == 'SUPPORTED':
                        found.append({'stage': label, 'basis': 'ASSOCIATION'})
                    elif rep.get('rule'):
                        rejected.append({'stage': label, 'refused_by': rep['before'], 'rule': rep['rule']})
    return found, rejected, {'incomplete': False, 'tried': tried}

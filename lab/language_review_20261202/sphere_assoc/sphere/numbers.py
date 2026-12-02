"""The numbers: edge inputs grown from the examples, and shrinking an input to its simplest form.

edge_inputs: start from each example's arguments and change one argument at a
time to a nearby or boundary value (0, 1, -1, empty, one element, reversed,
one cell changed). Deterministic order, deduplicated, capped.

shrink: given a property that holds for some input (e.g. "these two candidates
disagree here"), keep simplifying the input while the property still holds:
drop list elements, move integers toward 0, shorten strings. This is a small
greedy cousin of delta debugging (Zeller, ISSTA 2000).
"""
import copy


def _int_variants(v, seen):
    out = [0, 1, -1, 2, v + 1, v - 1, v * 2]
    out += [s for s in seen if isinstance(s, int) and not isinstance(s, bool)][:6]
    return [x for x in dict.fromkeys(out) if x != v and abs(x) <= 10 ** 6]


def variants(v, seen=(), depth=0):
    if isinstance(v, bool):
        return [not v]
    if isinstance(v, int):
        return _int_variants(v, seen)
    if isinstance(v, float):
        return [0.0, 1.0, -1.0, v + 1, v / 2]
    if isinstance(v, str):
        out = ['', v[:1], v[:-1], v[1:], v + v[:1], v.upper(), ' ' + v]
        return [x for x in dict.fromkeys(out) if x != v]
    if isinstance(v, (list, tuple)):
        mk = type(v)
        out = [mk(), mk(v[:1]), mk(v[::-1]), mk(v[:-1]), mk(list(v) + list(v[-1:]))]
        if depth < 2:
            for i, item in enumerate(v):
                for alt in variants(item, seen, depth + 1)[:4]:
                    w = list(v)
                    w[i] = alt
                    out.append(mk(w))
        return [x for x in _dedupe(out) if x != v]
    if isinstance(v, dict):
        out = [{}]
        for k in list(v)[:3]:
            w = dict(v)
            del w[k]
            out.append(w)
        return [x for x in _dedupe(out) if x != v]
    return []


def _dedupe(items):
    seen, out = set(), []
    for x in items:
        r = repr(x)
        if r not in seen:
            seen.add(r)
            out.append(x)
    return out


def _ints_in(v, acc):
    if isinstance(v, bool):
        return acc
    if isinstance(v, int):
        acc.append(v)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _ints_in(x, acc)
    elif isinstance(v, dict):
        for x in v.values():
            _ints_in(x, acc)
    return acc


def edge_inputs(example_args, cap=400):
    seen_ints = []
    for args in example_args:
        for a in args:
            _ints_in(a, seen_ints)
    out = [list(a) for a in example_args]
    for args in example_args:
        for pos, a in enumerate(args):
            for alt in variants(a, seen_ints):
                new = copy.deepcopy(list(args))
                new[pos] = alt
                out.append(new)
    return _dedupe(out)[:cap]


def _simpler(v):
    if isinstance(v, bool):
        return [False] if v else []
    if isinstance(v, int):
        c = [0] if v != 0 else []
        if abs(v) > 1:
            c += [v // 2, v - 1 if v > 0 else v + 1]
        return c
    if isinstance(v, str):
        return [v[:i] + v[i + 1:] for i in range(len(v))][:8]
    if isinstance(v, (list, tuple)):
        mk = type(v)
        c = [mk(list(v[:i]) + list(v[i + 1:])) for i in range(len(v))]
        for i, item in enumerate(v):
            for s in _simpler(item)[:2]:
                w = list(v)
                w[i] = s
                c.append(mk(w))
        return c
    return []


def shrink(args, holds, budget=400):
    """Simplify args while holds(args) stays True. Returns the simplest args found."""
    cur = copy.deepcopy(list(args))
    steps = 0
    progress = True
    while progress and steps < budget:
        progress = False
        for pos in range(len(cur)):
            for s in _simpler(cur[pos]):
                steps += 1
                trial = copy.deepcopy(cur)
                trial[pos] = s
                try:
                    ok = holds(trial)
                except Exception:
                    ok = False
                if ok:
                    cur = trial
                    progress = True
                    break
                if steps >= budget:
                    return cur
            if progress:
                break
    return cur

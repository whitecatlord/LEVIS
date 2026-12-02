"""Rebuild from the numbers up: bottom-up expression enumeration with observational equivalence.

Given the values the in-scope variables actually held at one place in the code
(one environment per time that place ran), list every expression up to a size
limit, smallest first. Two expressions that give the same values in every
environment are the same as far as these numbers can tell, so only the first
(smallest) is kept. That pruning is "observational equivalence" (see Solar-Lezama,
Introduction to Program Synthesis, lecture 3; Udupa et al. TRANSIT; Albarghouthi
et al. Escher). Written fresh here, standard library only.

The operator list below is fixed and declared. It was chosen before the fresh
N01-N12 task files were opened; see FREEZE.json.
"""
import operator

ERR = '<ERR>'
MAX_LEN = 1000
MAX_INT = 10 ** 12


def _ok(v):
    if isinstance(v, bool) or v is None:
        return True
    if isinstance(v, int):
        return abs(v) <= MAX_INT
    if isinstance(v, (str, list, tuple, dict, set, frozenset)):
        return len(v) <= MAX_LEN
    return isinstance(v, float)


def _mul(a, b):
    # v1.2: refuse a repetition longer than MAX_LEN before building it; _ok() would refuse it after.
    for s_, n in ((a, b), (b, a)):
        if isinstance(s_, (str, list, tuple)) and isinstance(n, int) and len(s_) * max(n, 0) > MAX_LEN:
            raise OverflowError
    return a * b


def _seq(a):
    return isinstance(a, (list, tuple, str))


def _num(a):
    return isinstance(a, (int, float)) and not isinstance(a, bool)


UNARY = [
    ('not', '(not {0})', lambda a: not a, lambda a: True),
    ('neg', '(-{0})', operator.neg, _num),
    ('abs', 'abs({0})', abs, _num),
    ('len', 'len({0})', len, lambda a: isinstance(a, (list, tuple, str, dict, set))),
    ('sum', 'sum({0})', sum, lambda a: isinstance(a, (list, tuple)) and all(_num(x) for x in a)),
    ('min', 'min({0})', min, lambda a: _seq(a) and len(a) > 0),
    ('max', 'max({0})', max, lambda a: _seq(a) and len(a) > 0),
    ('sorted', 'sorted({0})', sorted, lambda a: isinstance(a, (list, tuple, str, set))),
    ('rev', '{0}[::-1]', lambda a: a[::-1], _seq),
    ('truthy', '[v for v in {0} if v]', lambda a: [v for v in a if v], lambda a: isinstance(a, (list, tuple))),
    ('uniq', 'sorted(set({0}))', lambda a: sorted(set(a)), lambda a: isinstance(a, (list, tuple, str))),
]

BINARY = [
    ('+', '({0} + {1})', operator.add),
    ('-', '({0} - {1})', operator.sub),
    ('*', '({0} * {1})', lambda a, b: _mul(a, b)),
    ('//', '({0} // {1})', operator.floordiv),
    ('%', '({0} % {1})', operator.mod),
    ('==', '({0} == {1})', operator.eq),
    ('!=', '({0} != {1})', operator.ne),
    ('<', '({0} < {1})', operator.lt),
    ('<=', '({0} <= {1})', operator.le),
    ('>', '({0} > {1})', operator.gt),
    ('>=', '({0} >= {1})', operator.ge),
    ('and', '({0} and {1})', lambda a, b: a and b),
    ('or', '({0} or {1})', lambda a, b: a or b),
    ('in', '({0} in {1})', lambda a, b: a in b),
    ('idx', '{0}[{1}]', lambda a, b: a[b]),
    ('take', '{0}[:{1}]', lambda a, b: a[:b]),
    ('drop', '{0}[{1}:]', lambda a, b: a[b:]),
    ('min2', 'min({0}, {1})', min),
    ('max2', 'max({0}, {1})', max),
]

DEFAULT_CONSTS = (0, 1, 2, -1, True, False)
DATA_TYPES = (bool, int, float, str, list, tuple, dict, set, frozenset, type(None))


def _apply(fn, vecs, guard=None):
    out = []
    bad = 0
    for vals in zip(*vecs):
        try:
            if guard is not None and not guard(*vals):
                raise TypeError
            v = fn(*vals)
            if not _ok(v):
                raise OverflowError
        except Exception:
            v = ERR
            bad += 1
        out.append(v)
    if bad == len(out):
        return None
    return tuple(out)


def _sig(vec):
    out = []
    for v in vec:
        try:
            out.append(repr(v))
        except ValueError:      # an int too long for decimal text
            out.append(f'int_hex({hex(v)})')
    return tuple(out)


def terminals(envs, consts=DEFAULT_CONSTS, extra=()):
    names = [n for n in envs[0] if all(n in e for e in envs)]
    items = []
    for n in sorted(names):
        vec = tuple(e[n] for e in envs)
        if all(isinstance(v, DATA_TYPES) for v in vec):
            items.append((n, vec))
    items += list(extra)
    for c in consts:
        items.append((repr(c), tuple(c for _ in envs)))
    return items


def enumerate_exprs(envs, consts=DEFAULT_CONSTS, max_size=3, cap=6000, extra=(), equivalents=0):
    """Yield (source, size, value_vector) smallest first, one per observational class.

    equivalents=k also yields up to k more members of a class found at the same size as its
    first member. They are never used as building blocks (so growth stays pruned), but they are
    offered as candidates: on a handful of observed values the wrong member of a class can come
    first (v1 lost `v >= target` to `v == target` this way on Codex's N03).
    """
    if not envs:
        return
    seen = set()
    first_size = {}
    extra_count = {}
    by_size = {}
    level = []
    for src, vec in terminals(envs, consts, extra):
        s = _sig(vec)
        if s not in seen:
            seen.add(s)
            first_size[s] = 1
            level.append((src, vec))
            yield src, 1, vec
    by_size[1] = level
    total = len(level)
    for size in range(2, max_size + 1):
        level = []
        for name, fmt, fn, guard in UNARY:
            for src, vec in by_size.get(size - 1, []):
                out = _apply(fn, [vec], guard)
                if out is None:
                    continue
                s = _sig(out)
                if s in seen:
                    if equivalents and first_size.get(s) == size and extra_count.get(s, 0) < equivalents:
                        extra_count[s] = extra_count.get(s, 0) + 1
                        yield fmt.format(src), size, out
                    continue
                seen.add(s)
                first_size[s] = size
                item = (fmt.format(src), out)
                level.append(item)
                yield item[0], size, out
                total += 1
                if total >= cap:
                    return
        for name, fmt, fn in BINARY:
            for s1 in range(1, size - 1):
                s2 = size - 1 - s1
                for src_a, va in by_size.get(s1, []):
                    for src_b, vb in by_size.get(s2, []):
                        out = _apply(fn, [va, vb])
                        if out is None:
                            continue
                        s = _sig(out)
                        if s in seen:
                            if equivalents and first_size.get(s) == size and extra_count.get(s, 0) < equivalents:
                                extra_count[s] = extra_count.get(s, 0) + 1
                                yield fmt.format(src_a, src_b), size, out
                            continue
                        seen.add(s)
                        first_size[s] = size
                        item = (fmt.format(src_a, src_b), out)
                        level.append(item)
                        yield item[0], size, out
                        total += 1
                        if total >= cap:
                            return
        by_size[size] = level


def synthesize(envs, targets, consts=DEFAULT_CONSTS, max_size=3, cap=6000, extra=()):
    """Every class whose values equal the target numbers exactly, smallest first."""
    want = _sig(targets)
    return [(src, size) for src, size, vec in enumerate_exprs(envs, consts, max_size, cap, extra)
            if _sig(vec) == want]

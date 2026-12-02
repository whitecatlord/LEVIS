"""Shape fingerprints, in four tiers. They only ORDER the search; they never decide anything.

  1 type     what kind of value goes in and comes out (grid, list, int, ...), domain names stripped
  2 laws     invariant templates that hold on every observed pair (after Daikon's templates:
             Ernst et al. 2007); for library spheres, also idempotent and own-inverse (QuickSpec-style
             laws found by testing: Claessen, Smallbone & Hughes 2010)
  3 probes   agreement on the target's own example inputs, exact and with values renamed
  4 wiring   Weisfeiler-Lehman subtree labels of the source's syntax tree (Shervashidze et al. 2011),
             written here from the published algorithm so LEVIS stays standard-library only

Names, docstrings and discipline labels never enter a fingerprint.
"""
import ast
import hashlib
from collections import Counter

from sphere import run


def kind(v):
    if isinstance(v, bool):
        return 'bool'
    if isinstance(v, int):
        return 'int'
    if isinstance(v, float):
        return 'float'
    if isinstance(v, str):
        return 'str'
    if isinstance(v, list) and v and all(isinstance(r, list) for r in v):
        return 'grid'
    if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        return 'strlist'
    if isinstance(v, (list, tuple)):
        return 'list'
    if isinstance(v, dict):
        return 'dict'
    if isinstance(v, (set, frozenset)):
        return 'set'
    if v is None:
        return 'none'
    return 'other'


def _seq(v):
    return isinstance(v, (list, tuple, str))


def _sorted_ok(v):
    try:
        return list(v) == sorted(v)
    except TypeError:
        return None


def _multiset(v):
    try:
        return sorted(run.canon(x) for x in v)
    except TypeError:
        return None


# Each template: (name, test(x, y) -> True / False / None for not applicable)
TEMPLATES = [
    ('SAME_LENGTH', lambda x, y: (len(x) == len(y)) if _seq(x) and _seq(y) else None),
    ('PERMUTATION', lambda x, y: (_multiset(x) == _multiset(y)) if _seq(x) and _seq(y) else None),
    ('SUBSET', lambda x, y: (all(e in x for e in y)) if _seq(x) and _seq(y) else None),
    ('SHORTER_OR_EQUAL', lambda x, y: (len(y) <= len(x)) if _seq(x) and _seq(y) else None),
    ('OUT_SORTED', lambda x, y: _sorted_ok(y) if _seq(y) else None),
    ('PICKS_AN_ELEMENT', lambda x, y: (y in x) if _seq(x) and not _seq(y) and len(x) > 0 else None),
    ('NUMBER_OUT', lambda x, y: isinstance(y, (int, float)) and not isinstance(y, bool)),
    ('BOOL_OUT', lambda x, y: isinstance(y, bool)),
    ('SAME_GRID_SHAPE', lambda x, y: ([len(r) for r in x] == [len(r) for r in y])
     if kind(x) == 'grid' and kind(y) == 'grid' else None),
]


def laws(pairs):
    """Templates that apply to at least one pair and hold on every pair they apply to."""
    out = set()
    for name, test in TEMPLATES:
        seen = False
        held = True
        for x, y in pairs:
            try:
                r = test(x, y)
            except Exception:
                r = None
            if r is None:
                continue
            seen = True
            if not r:
                held = False
                break
        if seen and held:
            out.add(name)
    return out


def library_laws(fn, probe_values):
    """Laws of a unary library sphere on the probes, plus IDEMPOTENT and OWN_INVERSE where they hold."""
    from .transfer import _is_err, apply     # guarded: the probes are shared constants and must stay intact
    pairs = []
    twice = []
    for x in probe_values:
        y = apply(fn, x)
        if _is_err(y):
            continue
        pairs.append((x, y))
        z = apply(fn, y)
        if not _is_err(z):
            twice.append((x, y, z))
    found = laws(pairs)
    if twice and all(run.canon(z) == run.canon(y) for _, y, z in twice):
        found.add('IDEMPOTENT')
    if twice and all(run.canon(z) == run.canon(x) for x, _, z in twice):
        found.add('OWN_INVERSE')
    return found, pairs


def renamed(v):
    """Values renamed by first appearance: [7, 3, 7] and [1, 9, 1] both become [a, b, a]."""
    names = {}

    def walk(x):
        if isinstance(x, (list, tuple)):
            return [walk(e) for e in x]
        k = run.canon(x)
        if k not in names:
            names[k] = f'v{len(names)}'
        return names[k]
    return run.canon(walk(v))


# ---------------------------------------------------------------- tier 4: Weisfeiler-Lehman
def wl_labels(source, iterations=3):
    """Multiset of WL subtree labels over the syntax tree (node types only, no names or constants)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, TypeError, ValueError):
        return None
    nodes = list(ast.walk(tree))
    index = {id(n): i for i, n in enumerate(nodes)}
    nbrs = [[] for _ in nodes]
    for n in nodes:
        for c in ast.iter_child_nodes(n):
            nbrs[index[id(n)]].append(index[id(c)])
            nbrs[index[id(c)]].append(index[id(n)])
    labels = [type(n).__name__ for n in nodes]
    bag = Counter(labels)
    for _ in range(iterations):
        new = []
        for i in range(len(nodes)):
            sig = labels[i] + '|' + ','.join(sorted(labels[j] for j in nbrs[i]))
            new.append(hashlib.blake2b(sig.encode(), digest_size=8).hexdigest())
        labels = new
        bag.update(labels)
    return bag


def wl_similarity(a, b):
    if a is None or b is None:
        return 0.0
    inter = sum((a & b).values())
    union = sum((a | b).values())
    return inter / union if union else 0.0


# ---------------------------------------------------------------- target and ordering
def target_fingerprint(task):
    xs = [ex['args'] for ex in task['examples']]
    ys = [ex['expected'].get('value') for ex in task['examples'] if 'value' in ex['expected']]
    first = [a[0] for a in xs]
    pairs = [(ex['args'][0], ex['expected']['value']) for ex in task['examples']
             if 'value' in ex['expected'] and len(ex['args']) >= 1]
    fp = {'arity': len(xs[0]) if xs else 0,
          'in_kinds': sorted({kind(a) for a in first}),
          'out_kinds': sorted({kind(y) for y in ys}),
          'laws': sorted(laws(pairs)),
          'wl': wl_labels(task.get('source', ''))}
    fp['hash'] = hashlib.sha256(repr((fp['arity'], fp['in_kinds'], fp['out_kinds'], fp['laws'])).encode()
                                ).hexdigest()[:16]
    return fp


def order_score(entry, tfp, task):
    """Higher first. Ordering only: the same candidates are searched whatever this returns."""
    score = 0.0
    if entry['arity'] == tfp['arity']:
        score += 2
    acc = set(entry['accepts'])
    if any(k in acc or (k == 'strlist' and 'list' in acc) for k in tfp['in_kinds']):
        score += 2
    from .transfer import _is_err, apply     # the same guarded call the search uses: copies in, ticks reset
    fn = entry['fn']
    hits = 0
    if entry['arity'] == 1 and tfp['arity'] == 1:
        for ex in task['examples']:
            if 'value' not in ex['expected']:
                continue
            y = apply(fn, ex['args'][0])         # never the example itself: ordering must not touch evidence
            if _is_err(y):
                continue
            if run.canon(y) == run.canon(ex['expected']['value']):
                hits += 2
            elif renamed(y) == renamed(ex['expected']['value']):
                hits += 1
    score += hits
    return score

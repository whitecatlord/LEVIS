"""The adapter basis: the only ways LEVIS may re-orient a problem to fit a library sphere. Frozen.

Selection rule (fixed in A0_CUSTODY.json before any target was opened; Claude wrote the rule, not the list):
  B1  The dihedral group D4 of the square: its 8 symmetries, applied to rectangular grids only.
      Closed under composition, so the search enumerates the 8 elements and never chains them.
  B2  Every total function in Haskell's Data.List (package base) whose type is [a] -> [a] or
      [[a]] -> [[a]] and that takes no other argument: reverse, sort, nub, transpose.
      (init and tail are partial; cycle is infinite; concat has type [[a]] -> [a].)
      Semantics follow Haskell, including transpose on ragged lists.
  B3  Prelude's map (lift a unary function over a list) and flip (swap a binary function's arguments).
Nothing else. Adding an adapter after a kill is a new experiment with new custody (the ceiling rule).

Sources: https://hackage.haskell.org/package/base/docs/Data-List.html (B2, B3); D4 is mathematics.
Residual contamination, on the record: the B2 list was read from that page through a summarising fetch;
Codex should check it against the page itself.
"""


class NotApplicable(Exception):
    """The adapter does not apply to this value (wrong shape). An outcome, not a crash."""


def _is_grid(g):
    return (isinstance(g, list) and len(g) > 0 and all(isinstance(r, list) for r in g)
            and len({len(r) for r in g}) == 1 and len(g[0]) > 0)


def _need_grid(g):
    if not _is_grid(g):
        raise NotApplicable('D4 applies to rectangular grids only')


# ---------------------------------------------------------------- B1: D4
def d4_e(g):
    _need_grid(g)
    return [list(r) for r in g]


def d4_tr(g):           # transpose (main diagonal)
    _need_grid(g)
    return [list(c) for c in zip(*g)]


def d4_fh(g):           # mirror left-right
    _need_grid(g)
    return [list(reversed(r)) for r in g]


def d4_fv(g):           # mirror top-bottom
    _need_grid(g)
    return [list(r) for r in reversed(g)]


def d4_r90(g):          # quarter turn clockwise
    return d4_fh(d4_tr(g))


def d4_r180(g):
    return d4_fv(d4_fh(g))


def d4_r270(g):         # quarter turn anticlockwise
    return d4_fv(d4_tr(g))


def d4_atr(g):          # anti-diagonal transpose
    return d4_r180(d4_tr(g))


D4 = {'e': d4_e, 'r90': d4_r90, 'r180': d4_r180, 'r270': d4_r270,
      'fh': d4_fh, 'fv': d4_fv, 'tr': d4_tr, 'atr': d4_atr}
D4_INVERSE = {'e': 'e', 'r90': 'r270', 'r180': 'r180', 'r270': 'r90',
              'fh': 'fh', 'fv': 'fv', 'tr': 'tr', 'atr': 'atr'}


# ---------------------------------------------------------------- B2: Data.List, Haskell semantics
def _seq(x):
    if not isinstance(x, (list, tuple, str)):
        raise NotApplicable('list functions apply to lists, tuples and strings')
    return x


def _same_kind(x, items):
    if isinstance(x, str):
        return ''.join(items)
    if isinstance(x, tuple):
        return tuple(items)
    return list(items)


def hs_reverse(x):
    return _same_kind(_seq(x), list(x)[::-1])


def hs_sort(x):
    return _same_kind(_seq(x), sorted(x))


def hs_nub(x):
    out = []
    for v in _seq(x):
        if v not in out:
            out.append(v)
    return _same_kind(x, out)


def hs_transpose(x):
    """Haskell transpose: rows of unequal length are allowed; missing cells are skipped."""
    if not isinstance(x, list) or not all(isinstance(r, (list, tuple, str)) for r in x):
        raise NotApplicable('transpose applies to a list of sequences')
    width = max((len(r) for r in x), default=0)
    return [[r[i] for r in x if len(r) > i] for i in range(width)]


LIST = {'reverse': hs_reverse, 'sort': hs_sort, 'nub': hs_nub, 'transpose': hs_transpose}
# inverse where one exists on every value the adapter accepts; sort and nub lose information.
LIST_INVERSE = {'reverse': 'reverse'}


# ---------------------------------------------------------------- B3: Prelude
def hs_map(f, x):
    if not isinstance(x, (list, tuple)):
        raise NotApplicable('map applies to lists')
    return [f(v) for v in x]


# One table for the search: name -> (function, inverse name or None).
IN_ADAPTERS = {}
for _k, _f in D4.items():
    if _k != 'e':
        IN_ADAPTERS['d4_' + _k] = (_f, 'd4_' + D4_INVERSE[_k])
for _k, _f in LIST.items():
    IN_ADAPTERS['hs_' + _k] = (_f, ('hs_' + LIST_INVERSE[_k]) if _k in LIST_INVERSE else None)

BASIS_NAMES = sorted(['identity'] + list(IN_ADAPTERS) + ['hs_map', 'hs_flip'])


def adapter(name):
    return IN_ADAPTERS[name][0]

"""The engine's front door: examples must be plain data before anything runs on them.

Found by the stupid attacks (levis_checks/assoc_stupid.py): a list that contains itself, a list nested 3,000
deep, a 5,000-digit integer and range(10**18) crash or hang the sphere (v1.2, frozen) before association is
ever reached; a generator is misread as contradictory examples; an object that says it equals everything, or a
function, is not an answer anyone can check. Task files are JSON and mostly safe; tasks handed over in code by
another program or a model are not. Checked iteratively, so the checker cannot be crashed by what it checks.

Plain data: None, bool, int, float, complex, str, bytes; list and tuple; dict with plain scalar keys; set and
frozenset of plain scalars. EXACT types only (V1_2, Codex C2): a subclass of int can carry its own methods, and
the check itself would run them. The examples are a list or tuple of at most MAX_EXAMPLES examples (V1_2, Codex
C3: an endless iterator was read forever); each example is a dict holding 'args' (a list or tuple) and an
'expected' dict, and the whole example is plain data. One size budget covers the whole task.
Limits (JUDGMENT): depth, integer size, total size, number of examples.
"""
MAX_DEPTH = 100
MAX_INT_BITS = 13_000          # about 3,900 digits; Python refuses to print ints past 4,300 digits
MAX_NODES = 1_000_000          # for the whole task
MAX_EXAMPLES = 10_000
_SCALARS = (type(None), bool, int, float, complex, str, bytes)
_CONTAINERS = (list, tuple, set, frozenset, dict)


def _scalar_problem(x):
    """None if x is a plain scalar, a reason if it is not; never calls a method of x."""
    t = type(x)
    if t not in _SCALARS:
        return f'a {t.__name__}, which is not plain data'
    if t is int and x.bit_length() > MAX_INT_BITS:
        return 'an integer too long to write down'
    return None


def _value_problem(v, budget):
    """budget: a one-item list holding the values still allowed for the whole task."""
    stack = [(v, 0, False)]
    on_path = set()
    while stack:
        x, depth, leaving = stack.pop()
        if leaving:
            on_path.discard(id(x))
            continue
        budget[0] -= 1
        if budget[0] < 0:
            return f'more than {MAX_NODES:,} values in the task'
        if depth > MAX_DEPTH:
            return f'nested deeper than {MAX_DEPTH}'
        t = type(x)
        if t not in _CONTAINERS:
            why = _scalar_problem(x)
            if why:
                return why
            continue
        if id(x) in on_path:
            return 'a container that contains itself'
        on_path.add(id(x))
        stack.append((x, depth, True))
        if t is dict:
            for k, val in x.items():
                why = _scalar_problem(k)
                if why:
                    return f'a dict key that is {why}'
                stack.append((val, depth + 1, False))
        elif t in (set, frozenset):
            for item in x:
                why = _scalar_problem(item)
                if why:
                    return f'a set holding {why}'
        else:
            for item in x:
                stack.append((item, depth + 1, False))
    return None


def problems(task):
    if type(task) is not dict:
        return [f'the task is a {type(task).__name__}, not a dict']
    odd = [type(k).__name__ for k in task if type(k) is not str]       # before any lookup can run a key's __eq__
    if odd:
        return [f'the task has a key that is a {odd[0]}']
    exs = task.get('examples', [])
    if type(exs) not in (list, tuple):
        return [f'the examples are a {type(exs).__name__}, not a list: only a list can be checked to its end']
    if len(exs) > MAX_EXAMPLES:
        return [f'{len(exs):,} examples; at most {MAX_EXAMPLES:,}']
    out, budget = [], [MAX_NODES]
    for i, ex in enumerate(exs):
        if type(ex) is not dict:
            out.append(f'example {i} is a {type(ex).__name__}, not an example')
        elif any(type(k) is not str for k in ex):
            out.append(f'example {i} has a key that is not text')
        elif type(ex.get('args')) not in (list, tuple):
            out.append(f"example {i}: arguments are a {type(ex.get('args')).__name__}, not a list")
        elif type(ex.get('expected')) is not dict:
            out.append(f'example {i} has no expected answer')
        else:
            for j, a in enumerate(ex['args']):
                why = _value_problem(a, budget)
                if why:
                    out.append(f'example {i}, argument {j}: {why}')
                    break
            else:
                why = _value_problem({k: v for k, v in ex.items() if k != 'args'}, budget)
                if why:
                    out.append(f'example {i}, expected answer: {why}')
        if len(out) >= 5 or budget[0] < 0:
            break
    return out

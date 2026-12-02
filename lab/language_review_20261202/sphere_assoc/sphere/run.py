"""Run candidate code in-process with a step limit, size guards and a small builtin set.

Candidates here are made by the repairer from the task's own buggy function plus
expressions over its own variables, so they cannot name anything the task did not.
That makes the task source the thing to check, and capability_problems() checks it
before anything runs: no imports, no dunder names or attributes, no frame/code
internals, no format strings that walk attributes. This is a filter for runaway
code and obvious capabilities, not an OS sandbox: do not point it at untrusted projects.

v1.2 (red team, 2026-12-01):
  * steps are counted on every loop body, every function call, every comprehension
    element and every lambda call (v1.1 counted loop bodies only, so exponential
    recursion and comprehensions ran unbounded);
  * work done inside C, where no step can be counted, is guarded by size before it
    starts: range(), sequence repetition, big-int multiply/power/shift, pow(), string
    padding methods, two-argument iter();
  * the step limit is set per task from what the original needs (limits());
  * StepLimit is a BaseException, so a candidate's `except Exception` cannot swallow it,
    and every except handler re-checks the limit;
  * mutable globals are copied at define time and restored before every call, so no
    candidate sees another's side effects and the caller's objects are never touched;
  * canon() is total: huge ints, nested sets and objects with memory addresses all get
    a stable text form, and very long outputs are hashed.
"""
import ast
import builtins
import contextlib
import copy
import hashlib
import json
import re
import types

MAX_TICKS = 20000          # floor of the per-task step limit
MAX_SEQ = 2_000_000        # longest range / sequence a single C-level operation may build
MAX_BITS = 1_000_000       # largest integer a single C-level operation may build
MAX_CANON = 100_000        # longer canonical forms are replaced by their hash

_DENY_NAMES = {'eval', 'exec', 'compile', 'open', 'input', 'globals', 'locals', 'vars', 'getattr', 'setattr',
               'delattr', 'breakpoint', 'help', 'exit', 'quit', 'memoryview', 'object', 'super', 'classmethod',
               'staticmethod', 'property'}
_DENY_ATTRS = {'gi_frame', 'gi_code', 'gi_yieldfrom', 'cr_frame', 'cr_code', 'cr_await', 'ag_frame', 'ag_code',
               'ag_await', 'f_globals', 'f_builtins', 'f_locals', 'f_back', 'f_code', 'tb_frame', 'tb_next',
               'co_code', 'mro', 'format_map'}
_INJECTED = {'__tick__', '__sphere_mul__', '__sphere_pow__', '__sphere_lshift__', '__sphere_aug__',
             '__sphere_pad__', '__probe__'}
_FIELD_WALK = re.compile(r'\{[^}:!]*[.\[]')
_PAD = {'ljust', 'rjust', 'center', 'zfill', 'expandtabs'}


class StepLimit(BaseException):
    """Too much work. A BaseException so `except Exception` in candidate code cannot hide it."""


class UnsafeSource(Exception):
    pass


def capability_problems(source):
    """Return a list of refusal codes for task source that reaches past plain computation."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ['SOURCE_DOES_NOT_PARSE']
    out = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            out.append('IMPORT_IN_TASK_SOURCE')
        elif isinstance(n, ast.Name) and (n.id in _DENY_NAMES or n.id.startswith('__')):
            out.append(f'NAME_{n.id.strip("_").upper() or "DUNDER"}_REFUSED')
        elif isinstance(n, ast.Attribute) and (n.attr.startswith('__') or n.attr in _DENY_ATTRS):
            out.append(f'ATTRIBUTE_{n.attr.strip("_").upper()}_REFUSED')
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and (
                '__' in n.value or _FIELD_WALK.search(n.value)):
            out.append('STRING_REACHES_FOR_ATTRIBUTES')
    return sorted(set(out))


class _Ticker:
    """Every loop body, call, comprehension element and lambda in candidate code calls __tick__()."""
    def __init__(self):
        self.n = 0
        self.limit = MAX_TICKS

    def __call__(self):
        self.n += 1
        if self.n > self.limit:
            raise StepLimit()
        return True

    def check(self):
        if self.n > self.limit:
            raise StepLimit()


_TICK = _Ticker()


@contextlib.contextmanager
def limits(n):
    old = _TICK.limit
    _TICK.limit = n
    try:
        yield
    finally:
        _TICK.limit = old


def _seqlen(x):
    return len(x) if isinstance(x, (str, bytes, bytearray, list, tuple)) else None


def _check_mul(a, b):
    la, lb = _seqlen(a), _seqlen(b)
    if la is not None and isinstance(b, int):
        if la * max(b, 0) > MAX_SEQ:
            raise StepLimit()
    elif lb is not None and isinstance(a, int):
        if lb * max(a, 0) > MAX_SEQ:
            raise StepLimit()
    elif isinstance(a, int) and isinstance(b, int):
        if a.bit_length() + b.bit_length() > MAX_BITS:
            raise StepLimit()


def _check_pow(a, b):
    if isinstance(a, int) and isinstance(b, int) and b > 0 and abs(a) > 1:
        if a.bit_length() * b > MAX_BITS:
            raise StepLimit()


def _check_lshift(a, b):
    if isinstance(a, int) and isinstance(b, int) and a and b > 0 and a.bit_length() + b > MAX_BITS:
        raise StepLimit()


def _g_mul(a, b):
    _check_mul(a, b)
    return a * b


def _g_pow(a, b):
    _check_pow(a, b)
    return a ** b


def _g_lshift(a, b):
    _check_lshift(a, b)
    return a << b


_AUG_CHECK = {'*': _check_mul, '**': _check_pow, '<<': _check_lshift}


def _g_aug(op, target, value):
    _AUG_CHECK[op](target, value)
    return value


def _g_pad(obj, meth, *args):
    if any(isinstance(x, int) and x > MAX_SEQ for x in args):
        raise StepLimit()
    return getattr(obj, meth)(*args)


def _range(*a):
    r = range(*a)
    try:
        n = len(r)
    except OverflowError:
        raise StepLimit()
    if n > MAX_SEQ:
        raise StepLimit()
    return r


def _pow(*a):
    if len(a) == 2:
        _check_pow(*a)
    return pow(*a)


def _ticking(it):
    for v in it:
        _TICK()
        yield v


def _iter(*a):
    return _ticking(iter(*a)) if len(a) == 2 else iter(*a)


_ALLOWED = ('abs all any bool dict divmod enumerate filter float frozenset int isinstance iter '
            'len list map max min next ord chr pow range repr reversed round set sorted str sum '
            'tuple type zip ValueError TypeError KeyError IndexError ZeroDivisionError '
            'ArithmeticError LookupError Exception StopIteration').split()
SAFE_BUILTINS = {n: getattr(builtins, n) for n in _ALLOWED}
SAFE_BUILTINS.update(range=_range, pow=_pow, iter=_iter)

_BINOP = {ast.Mult: '__sphere_mul__', ast.Pow: '__sphere_pow__', ast.LShift: '__sphere_lshift__'}
_AUGOP = {ast.Mult: '*', ast.Pow: '**', ast.LShift: '<<'}


def _tick_call():
    return ast.Call(ast.Name('__tick__', ast.Load()), [], [])


def _to_load(t):
    t = copy.deepcopy(t)
    for n in ast.walk(t):
        if hasattr(n, 'ctx'):
            n.ctx = ast.Load()
    return t


class _Harden(ast.NodeTransformer):
    """Insert step ticks and size guards. Applied at compile time only; shown source is unchanged."""

    def _body(self, node):
        self.generic_visit(node)
        node.body.insert(0, ast.Expr(_tick_call()))
        return node

    visit_For = visit_While = visit_AsyncFor = _body
    visit_FunctionDef = visit_AsyncFunctionDef = _body

    def visit_ExceptHandler(self, node):
        self.generic_visit(node)
        node.body.insert(0, ast.Expr(ast.Call(ast.Attribute(ast.Name('__tick__', ast.Load()), 'check',
                                                            ast.Load()), [], [])))
        return node

    def visit_Lambda(self, node):
        self.generic_visit(node)
        node.body = ast.BoolOp(ast.And(), [_tick_call(), node.body])
        return node

    def visit_comprehension(self, node):
        self.generic_visit(node)
        node.ifs.insert(0, _tick_call())
        return node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        g = _BINOP.get(type(node.op))
        return ast.Call(ast.Name(g, ast.Load()), [node.left, node.right], []) if g else node

    def visit_AugAssign(self, node):
        self.generic_visit(node)
        op = _AUGOP.get(type(node.op))
        if op:
            node.value = ast.Call(ast.Name('__sphere_aug__', ast.Load()),
                                  [ast.Constant(op), _to_load(node.target), node.value], [])
        return node

    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr in _PAD and not node.keywords:
            return ast.Call(ast.Name('__sphere_pad__', ast.Load()), [f.value, ast.Constant(f.attr)] + node.args, [])
        return node


_RUNTIME = {'__tick__': _TICK, '__sphere_mul__': _g_mul, '__sphere_pow__': _g_pow,
            '__sphere_lshift__': _g_lshift, '__sphere_aug__': _g_aug, '__sphere_pad__': _g_pad}


def harden(tree):
    return ast.fix_missing_locations(_Harden().visit(tree))


def _shared(v):
    return isinstance(v, (types.ModuleType, type, types.FunctionType, types.BuiltinFunctionType,
                          types.MethodType, types.BuiltinMethodType))


def isolated_globals(base_globals):
    """(namespace, pristine copies of its mutable values). The caller's objects are never handed out."""
    ns, pristine = {}, {}
    for k, v in (base_globals or {}).items():
        if k.startswith('__') and k not in _INJECTED:
            # a project module's own __builtins__ (the real one), __spec__, __loader__ ... never reach a
            # candidate. v1.2 before this line restored the real __builtins__ on every call (red team A39).
            continue
        if k in _INJECTED or _shared(v) or isinstance(v, (int, float, str, bytes, bool, type(None), frozenset)):
            ns[k] = v
            continue
        try:
            pristine[k] = copy.deepcopy(v)
            ns[k] = copy.deepcopy(pristine[k])
        except Exception:
            ns[k] = v
    return ns, pristine


def define(source, name, base_globals=None, check=True):
    if check:
        probs = capability_problems(source)
        if probs:
            raise UnsafeSource(','.join(probs))
    tree = harden(ast.parse(source))
    ns, pristine = isolated_globals(base_globals)
    ns['__builtins__'] = SAFE_BUILTINS
    ns.update(_RUNTIME)
    exec(compile(tree, '<sphere>', 'exec'), ns)
    fn = ns[name]
    if pristine:
        def reset(ns=ns, pristine=pristine):
            # copy back only what a call changed: comparing a big read-only table is far cheaper than copying it
            for k, v in pristine.items():
                try:
                    same = type(ns.get(k)) is type(v) and ns[k] == v
                except Exception:
                    same = False
                if not same:
                    ns[k] = copy.deepcopy(v)
        fn._sphere_reset = reset
    return fn


def compile_expr(src):
    """An expression compiled with the same ticks and guards as candidate functions."""
    tree = harden(ast.Expression(ast.parse(src, mode='eval').body))
    return compile(tree, '<expr>', 'eval')


def eval_limited(code, env, base_globals=None):
    ns, _ = isolated_globals(base_globals)
    ns['__builtins__'] = SAFE_BUILTINS
    ns.update(_RUNTIME)
    _TICK.n = 0
    return eval(code, ns, dict(env))


def call_limited(fn, args):
    reset = getattr(fn, '_sphere_reset', None)
    if reset is not None:
        reset()
    _TICK.n = 0
    return fn(*args)


_ADDR = re.compile(r' at 0x[0-9a-fA-F]+')


MAX_NODES = 1_000_000       # largest structure (counted as printed, shared parts counted each time) judged


def _leaf(x):
    t = type(x)
    if t is int and x.bit_length() > 13000:
        return f'int_hex({hex(x)})'
    try:
        r = repr(x)
    except Exception:
        r = f'<{t.__name__} unrepresentable>'
    return _ADDR.sub('', r)


_CONTAINERS = (list, tuple, dict, set, frozenset)


def too_big(v, budget=MAX_NODES):
    """True if printing v would visit more than budget nodes. Cycles count once; shared parts count each
    time they print, which is what makes `b = [b, b]` forty times deep explode in repr, json and ==."""
    stack, path, n = [v], set(), 0
    while stack:
        x = stack.pop()
        if type(x) is tuple and len(x) == 2 and x[0] is _EXIT:
            path.discard(x[1])
            continue
        n += 1
        if n > budget:
            return True
        if type(x) in _CONTAINERS:
            if id(x) in path:
                continue
            path.add(id(x))
            stack.append((_EXIT, id(x)))
            stack.extend(x.values() if type(x) is dict else x)
            if type(x) is dict:
                stack.extend(x.keys())
    return False


_EXIT = object()


def canon(v):
    """Strict, stable value identity for clustering: keeps tuple vs list and bool vs int apart.

    Iterative (no recursion limit), cycle-aware ('[...]' as repr writes it), sets sorted, memory
    addresses removed, huge ints in hex. Text longer than MAX_CANON is streamed into a hash instead
    of being built; structures past MAX_NODES end in '<more>' (v1.2: the recursive v1.2 draft walked
    a self-containing list until memory ran out on Codex's R02)."""
    parts, size, h, hashed, nodes = [], 0, hashlib.sha256(), False, 0

    def emit(text):
        nonlocal size, hashed
        if hashed:
            h.update(text.encode())
            return
        parts.append(text)
        size += len(text)
        if size > MAX_CANON:
            hashed = True
            for q in parts:
                h.update(q.encode())
            parts.clear()

    stack, path = [('v', v)], set()
    while stack:
        kind, x = stack.pop()
        if kind == 's':
            emit(x)
            continue
        if kind == 'x':
            path.discard(x)
            continue
        nodes += 1
        if nodes > MAX_NODES:
            emit('<more>')
            break
        t = type(x)
        if t not in _CONTAINERS:
            emit(_leaf(x))
            continue
        if t in (set, frozenset):
            items = sorted(canon(e) for e in x)
            body = '{' + ', '.join(items) + '}' if items else ''
            emit((body or 'set()') if t is set else f'frozenset({body})')
            continue
        if id(x) in path:
            emit('[...]' if t is list else '{...}' if t is dict else '(...)')
            continue
        path.add(id(x))
        stack.append(('x', id(x)))
        if t is dict:
            pairs = list(x.items())
            stack.append(('s', '}'))
            for i in range(len(pairs) - 1, -1, -1):
                stack.append(('v', pairs[i][1]))
                stack.append(('s', ': '))
                stack.append(('v', pairs[i][0]))
                if i:
                    stack.append(('s', ', '))
            stack.append(('s', '{'))
        else:
            items = list(x)
            stack.append(('s', ',)' if t is tuple and len(items) == 1 else ')' if t is tuple else ']'))
            for i in range(len(items) - 1, -1, -1):
                stack.append(('v', items[i]))
                if i:
                    stack.append(('s', ', '))
            stack.append(('s', '(' if t is tuple else '['))
    if hashed:
        return f'<{type(v).__name__} sha256={h.hexdigest()}>'
    return ''.join(parts)


def loose(v):
    """Public-example comparison, same as the 11-28 runner: JSON-normalized."""
    if too_big(v):
        return ('UNSERIALIZABLE', canon(v))
    try:
        return json.loads(json.dumps(v))
    except (TypeError, ValueError, OverflowError, RecursionError):
        return ('UNSERIALIZABLE', canon(v))


def outcome(fn, args):
    """('ok', value, mutated) | ('err', ExcName, mutated) | ('timeout', None, mutated)."""
    a = copy.deepcopy(list(args))
    before = copy.deepcopy(a)
    try:
        v = call_limited(fn, a)
        kind, val = 'ok', v
    except (StepLimit, RecursionError, MemoryError):
        kind, val = 'timeout', None
    except Exception as e:  # an exception is an outcome to compare, not a crash
        kind, val = 'err', type(e).__name__
    if kind == 'ok' and too_big(val):
        kind, val = 'timeout', None      # an answer too big to judge is a resource limit, like a step limit
    try:
        mutated = True if too_big(a) else a != before
    except Exception:
        mutated = True
    return kind, val, mutated


def passes_example(fn, ex):
    kind, val, mutated = outcome(fn, ex['args'])
    exp = ex['expected']
    if 'error' in exp:
        return kind == 'err' and val == exp['error']
    if kind != 'ok' or loose(val) != loose(exp['value']):
        return False
    if exp.get('unchanged') and mutated:
        return False
    return True


def signature(fn, inputs, forbid_mutation):
    sig = []
    for args in inputs:
        kind, val, mutated = outcome(fn, args)
        if forbid_mutation and mutated:
            sig.append('MUTATES_INPUT')
        elif kind == 'ok':
            sig.append(canon(val))
        else:
            sig.append(f'{kind}:{val}')
    return tuple(sig)


def ticks_used(fn, args, limit):
    """Steps the function needs on these args, or None if it does not finish within limit."""
    with limits(limit):
        try:
            call_limited(fn, copy.deepcopy(list(args)))
        except (StepLimit, RecursionError, MemoryError):
            return None
        except Exception:
            pass
        return _TICK.n

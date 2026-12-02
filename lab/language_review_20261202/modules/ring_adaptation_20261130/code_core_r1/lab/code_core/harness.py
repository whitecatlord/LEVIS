"""Child-process harness: runs harness-side cases against model-written functions (LAB, authority NONE).

Started by gate.run_cases as:  python -I -S -B harness.py result.json   with the job on stdin (never on disk).
Standard library only, so it runs on any Python 3.9+ with no packages (Windows, Linux, a Raspberry Pi).

R1 (2026-11-29) changes, each closing a finding of the 2026-11-29 review:
  F2  the child never receives expected values. It only runs the calls and reports what came back, encoded with
      exact builtin types. The PARENT compares (gate.judge). A candidate that reads or guesses its way into the
      harness still finds no answers here to copy.
  F2  allowed modules are handed over as filtered views: public, non-module attributes only, minus the few that
      turn strings into attribute access (operator.attrgetter/methodcaller, string.Formatter/Template).
  F1  print is a no-op, stdout is discarded by the parent and stderr is read through a bounded buffer, so a
      printing loop can no longer fill the parent's memory.

The candidate runs in its own namespace whose __builtins__ is a short allow-list (no open, eval, exec, getattr,
__import__ except the guarded one above).
"""
import ast, builtins, copy, json, sys, types

SAFE = ['abs', 'all', 'any', 'bool', 'dict', 'divmod', 'enumerate', 'filter', 'float', 'frozenset', 'hash', 'int',
        'isinstance', 'iter', 'len', 'list', 'map', 'max', 'min', 'next', 'ord', 'chr', 'pow', 'range', 'repr',
        'reversed', 'round', 'set', 'slice', 'sorted', 'str', 'sum', 'tuple', 'zip', 'bin', 'hex', 'oct', 'callable',
        'issubclass', 'ascii', 'bytes',
        'Exception', 'ValueError', 'TypeError', 'IndexError', 'KeyError', 'ZeroDivisionError', 'StopIteration',
        'ArithmeticError', 'LookupError', 'AssertionError', 'RuntimeError', 'NotImplementedError', 'OverflowError',
        'RecursionError', 'True', 'False', 'None']

# Attributes withheld from an allowed module even though they are public: each turns a string into attribute access,
# which the static filter cannot see.
WITHHELD = {'operator': {'attrgetter', 'methodcaller'}, 'string': {'Formatter', 'Template'}}
MAX_NODES = 200_000


def _no_print(*args, **kwargs):
    return None


def module_view(mod):
    """A namespace holding only the module's public, non-module attributes (and not the withheld ones)."""
    keep = {}
    for name in dir(mod):
        if name.startswith('_') or name in WITHHELD.get(mod.__name__, ()):
            continue
        value = getattr(mod, name)
        if isinstance(value, types.ModuleType):
            continue
        keep[name] = value
    return types.SimpleNamespace(**keep)


def limit_memory(mb):
    """Cap this process's memory so a runaway list cannot push the whole PC into swap. Best effort, reported."""
    limit = int(mb) * 1024 * 1024
    try:
        if sys.platform == 'win32':
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in ('r', 'w', 'o', 'rb', 'wb', 'ob')]

            class BASIC(ctypes.Structure):
                _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                            ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                            ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                            ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

            class EXTENDED(ctypes.Structure):
                _fields_ = [('Basic', BASIC), ('Io', IO), ('ProcessMemoryLimit', ctypes.c_size_t),
                            ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                            ('PeakJobMemoryUsed', ctypes.c_size_t)]

            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            job = k32.CreateJobObjectW(None, None)
            info = EXTENDED()
            info.Basic.LimitFlags = 0x00000100   # JOB_OBJECT_LIMIT_PROCESS_MEMORY
            info.ProcessMemoryLimit = limit
            if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) \
                    or not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
                return f'none:winerror {ctypes.get_last_error()}'
            return 'job_object'
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        return 'rlimit_as'
    except Exception as e:  # never refuse to test because the cap could not be set; say so instead
        return f'none:{type(e).__name__}'


class TooLarge(Exception):
    pass


def enc(v, budget):
    """Exact-type encoding of a returned value. Only exact builtin types survive; anything else is 'other', which
    never equals an expected literal (expected values are always plain literals)."""
    budget[0] -= 1
    if budget[0] < 0:
        raise TooLarge()
    t = type(v)
    if t is bool:
        return ['bool', v]
    if t is int:
        return ['int', str(v)]
    if t is float:
        return ['float', repr(v)]
    if t is complex:
        return ['complex', repr(v)]
    if t is str:
        return ['str', v]
    if t is bytes:
        return ['bytes', v.hex()]
    if v is None:
        return ['none']
    if t in (list, tuple, set, frozenset):
        return [t.__name__, [enc(x, budget) for x in v]]
    if t is dict:
        return ['dict', [[enc(k, budget), enc(x, budget)] for k, x in v.items()]]
    return ['other', t.__name__]


def show(v):
    try:
        s = repr(v)
    except Exception as e:
        s = f'<unprintable {type(v).__name__}: {e}>'
    return s if len(s) <= 300 else s[:300] + '...'


def parse_call(call):
    node = ast.parse(call, mode='eval').body
    return node.func.id, [ast.literal_eval(a) for a in node.args], {k.arg: ast.literal_eval(k.value) for k in node.keywords}


def encoded_or_marker(v):
    try:
        return enc(v, [MAX_NODES])
    except (TooLarge, RecursionError):
        return ['too_large']


def main(result_path):
    job = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    out = {'nonce': job['nonce'], 'memory_limit': limit_memory(job.get('memory_mb', 512))}
    allowed = set(job.get('imports', []))
    real_import = builtins.__import__
    views = {}

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        top = name.split('.')[0]
        if level or top not in allowed or '.' in name:
            raise ImportError(f'import {name} is not allowed')
        if top not in views:
            views[top] = module_view(real_import(top))
        return views[top]

    safe = {n: getattr(builtins, n) for n in SAFE if hasattr(builtins, n)}
    safe['__import__'] = guarded_import
    safe['print'] = _no_print
    ns = {'__builtins__': safe, '__name__': 'levis_hole'}
    try:
        for src in job['sources']:
            exec(compile(src, '<hole>', 'exec'), ns)
    except BaseException as e:
        out['load_error'] = f'{type(e).__name__}: {str(e)[:200]}'
        with open(result_path, 'w', encoding='utf-8') as fh:
            json.dump(out, fh)
        return
    results = []
    for case in job['cases']:
        name, args, kwargs = parse_call(case['call'])
        fn = ns.get(name)
        r = {'fn': name}
        if not callable(fn):
            r['raised'] = f'NameError: {name} is not defined'
            r['raised_types'] = ['NameError', 'Exception', 'BaseException']
            results.append(r)
            continue
        work = copy.deepcopy((args, kwargs))
        try:
            got = fn(*work[0], **work[1])
            r['got'] = encoded_or_marker(got)
            r['got_repr'] = show(got)
        except BaseException as e:
            r['raised'] = f'{type(e).__name__}: {str(e)[:200]}'
            r['raised_types'] = [c.__name__ for c in type(e).__mro__]
        if job.get('pure'):
            r['args_after'] = encoded_or_marker(work)
        results.append(r)
    out['results'] = results
    with open(result_path, 'w', encoding='utf-8') as fh:
        json.dump(out, fh)


if __name__ == '__main__':
    main(sys.argv[1])

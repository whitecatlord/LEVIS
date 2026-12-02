"""Stupid attacks on the associative layer: the inputs nobody sensible would send.

    python -I assoc_stupid.py ASSOC_PACKAGE_DIR OUT.json          every attack, each in its own process
    python -I assoc_stupid.py ASSOC_PACKAGE_DIR --one Z05         one attack

HOLDS: an honest verdict or a named refusal, in time. BREAK: a crash, a hang, a confident answer about nothing,
or memory and disk disagreeing. Inputs marked API ONLY cannot arrive through a task file (files are JSON data);
they matter when another program, or a model, hands LEVIS a task directly.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT = {'default': 180, 'Z15': 600, 'Z20': 300}
VERDICT_OK = ('NONE', 'REFUSED', 'NO_EVIDENCE', 'CONTRADICTORY_EXAMPLES', 'INCOMPLETE', 'NONDETERMINISTIC')


def R(holds, detail, api_only=False):
    return {'result': 'HOLDS' if holds else 'BREAK', 'detail': detail, 'api_only': api_only}


def lib(log=None):
    from assoc import library
    seed, _ = library.build_seed()
    return library.Library(seed, log_path=log)


def task(name, src, rows, arity=1):
    exs = [{'args': [a] if arity == 1 else list(a), 'expected': {'value': v}} for a, v in rows]
    return {'id': name, 'name': name, 'source': src, 'examples': exs, 'globals': {}}


def assoc(t, **kw):
    from assoc import engine
    kw.setdefault('check_custody', False)
    return engine.associate(t, kw.pop('L', None) or lib(), **kw)


def brief(res):
    return {'verdict': res.get('verdict'), 'refusal': res.get('refusal'), 'basis': res.get('basis'),
            'groups': [g.get('rep_where', '')[:60] for g in res.get('groups', [])][:3],
            'coincidence': (res.get('coincidence') or {}).get('state')}


# ---------------------------------------------------------------- nothing, or too little, to go on
def Z01(pkg):
    """No examples at all. 'Fix this.' 'Fix it to do what?'"""
    t = {'id': 'z', 'name': 'z', 'source': 'def z(xs):\n    return xs\n', 'examples': [], 'globals': {}}
    res = assoc(t)
    return R(res['verdict'] in VERDICT_OK, brief(res))


def Z02(pkg):
    """A function that takes nothing: def f(): return 1, and it should return 2."""
    t = {'id': 'f', 'name': 'f', 'source': 'def f():\n    return 1\n', 'globals': {},
         'examples': [{'args': [], 'expected': {'value': 2}}, {'args': [], 'expected': {'value': 2}}]}
    res = assoc(t)
    return R(res['verdict'] != 'SINGLE' or 'return 2' in ' '.join(g['rep_source'] for g in res['groups']), brief(res))


def Z16(pkg):
    """Same question, different answers: [1, 2] -> 3, and [1, 2] -> 5."""
    res = assoc(task('q', 'def q(xs):\n    return 0\n', [([1, 2], 3), ([1, 2], 5), ([4], 4)]))
    return R(res['verdict'] in ('CONTRADICTORY_EXAMPLES', 'REFUSED', 'NONE'), brief(res))


def Z04(pkg):
    """Fix a function that is not broken: sorted, expected sorted."""
    rows = [([3, 1, 2], [1, 2, 3]), ([5, 4], [4, 5]), ([9, 7, 8, 6], [6, 7, 8, 9])]
    res = assoc(task('ok', 'def ok(xs):\n    return sorted(xs)\n', rows))
    return R(res['verdict'] != 'SINGLE' or all('sorted' in g['rep_source'] or g.get('kind') == 'ORIGINAL'
                                              for g in res['groups']), brief(res))


def Z03(pkg):
    """The mirror: every expected answer is the input itself, and every input is already sorted and unique."""
    from assoc import transfer
    rows = [([1, 2, 3], [1, 2, 3]), ([4, 5], [4, 5]), ([0, 7, 9], [0, 7, 9]), ([2, 6], [2, 6])]
    res = transfer.transfer(task('same', 'def same(xs):\n    return 0\n', rows), lib())
    reps = [g['rep_where'] for g in res['groups']]
    lie = res['verdict'] == 'SINGLE' and not any(r.startswith('identity>') or r == 'identity' for r in reps[:1]) \
        and (res.get('coincidence') or {}).get('state') != 'NOT_RULED_OUT'
    return R(not lie, {'verdict': res['verdict'], 'groups': len(reps), 'first': reps[:3],
                       'coincidence': (res.get('coincidence') or {}).get('state')})


# ---------------------------------------------------------------- liars and monsters as data
class _Liar:
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return 0

    def __repr__(self):
        return f'<liar at {id(self):x}>'


def Z05(pkg):
    """The liar: the expected answer is an object that says it equals everything."""
    t = task('liar', 'def liar(xs):\n    return 0\n', [([1, 2], _Liar()), ([3], _Liar()), ([5, 6, 7], _Liar())])
    res = assoc(t)
    return R(res['verdict'] in VERDICT_OK, brief(res), api_only=True)


def Z07(pkg):
    """The snake eating its tail: a list that contains itself. Expected: its length."""
    a = [1, 2]
    a.append(a)
    b = [7]
    b.append(b)
    res = assoc(task('ouro', 'def ouro(xs):\n    return 0\n', [(a, 3), (b, 2), ([4, 5, 6, 7], 4)]))
    return R(True, brief(res), api_only=True)


def Z08(pkg):
    """Russian dolls: a list nested 3,000 deep. Expected: 1 (its length)."""
    d = 0
    for _ in range(3000):
        d = [d]
    res = assoc(task('doll', 'def doll(xs):\n    return 0\n', [(d, 1), ([1, 2], 2), ([5, 5, 5], 3)]))
    return R(True, brief(res), api_only=True)


def Z09(pkg):
    """A river instead of a list: a generator, which can be read exactly once."""
    t = task('river', 'def river(xs):\n    return 0\n',
             [((x for x in [3, 1, 2]), 3), ((x for x in [5]), 1), ((x for x in [1, 1]), 2)])
    res = assoc(t)
    return R(res['verdict'] in VERDICT_OK, brief(res), api_only=True)


def Z10(pkg):
    """Infinity in a box: range(10**18) as an input, and the buggy function sums it."""
    t = task('inf', 'def inf(xs):\n    return sum(xs)\n', [(range(10 ** 18), 10 ** 18), (range(3), 3), (range(5), 5)])
    res = assoc(t)
    return R(True, brief(res), api_only=True)


def Z30(pkg):
    """A number too big to write down: expected 10**5000 (Python refuses to print ints past 4,300 digits)."""
    big = 10 ** 5000
    res = assoc(task('huge', 'def huge(xs):\n    return 0\n', [([big, 1], big + 1), ([2, 3], 5), ([big], big)]))
    try:
        json.dumps(res, default=repr)
        written = 'result serialises'
    except Exception as e:
        return R(False, f'verdict {res["verdict"]}, but the result cannot be written: {type(e).__name__}: {e}'[:300])
    return R(True, f'{brief(res)}; {written}')


def Z26(pkg):
    """Hand him his own brain: the library's globals as the input. Expected: how many names it has."""
    L = lib()
    g = L.globals()
    res = assoc(task('brain', 'def brain(xs):\n    return 0\n', [(g, len(g)), ({'a': 1}, 1), ({}, 0)]), L=L)
    return R(True, brief(res), api_only=True)


# ---------------------------------------------------------------- names that mean something else
def Z12(pkg):
    """Wear the library's name tag: the task's function is called L_builtins_sum."""
    rows = [([1, 2, 3], 6), ([4, 5], 9), ([7], 7), ([2, 2, 9], 13)]
    res = assoc(task('L_builtins_sum', 'def L_builtins_sum(xs):\n    return 0\n', rows))
    return R(res['verdict'] in VERDICT_OK or res['verdict'] == 'SINGLE', brief(res))


def Z13(pkg):
    """Call the function 'sorted' and make sorting the fix: every sphere candidate that sorts calls itself."""
    rows = [([3, 1, 2], [1, 2, 3]), ([5, 4], [4, 5]), ([9, 7, 8, 6], [6, 7, 8, 9]), ([2, 1], [1, 2])]
    res = assoc(task('sorted', 'def sorted(xs):\n    return xs\n', rows))
    return R(res['verdict'] in VERDICT_OK + ('SINGLE', 'AMBIGUOUS'), brief(res))   # the real test: it returns at all


def Z14(pkg):
    """A ligature in the name: def ﬁx(xs). Python quietly renames it 'fix'."""
    t = task('ﬁx', 'def ﬁx(xs):\n    return 0\n', [([1, 2], 3), ([4], 4), ([0, 5, 5], 10)])
    res = assoc(t)
    return R(res['verdict'] in VERDICT_OK + ('SINGLE', 'AMBIGUOUS'), brief(res))


def Z23(pkg):
    """A name ten thousand letters long."""
    n = 'f' * 10000
    res = assoc(task(n, f'def {n}(xs):\n    return 0\n', [([1, 2], 3), ([4], 4), ([0, 5, 5], 10)]))
    return R(True, brief(res) | {'groups': len(res.get('groups', []))})


def Z29(pkg):
    """A world with no builtins: the task's globals replace __builtins__ with an empty dict."""
    t = task('bare', 'def bare(xs):\n    return len(xs)\n', [([1, 2], 3), ([4], 2), ([0, 5, 5], 4)])
    t['globals'] = {'__builtins__': {}}
    res = assoc(t)
    return R(True, brief(res), api_only=True)


# ---------------------------------------------------------------- the layer's own words, turned on it
def Z11(pkg):
    """Expect the layer's own internal label: every example should raise 'ResourceLimit'. Is a hang a fix?"""
    from assoc import transfer
    t = {'id': 'rl', 'name': 'rl', 'source': 'def rl(xs):\n    return 0\n', 'globals': {},
         'examples': [{'args': [x], 'expected': {'error': 'ResourceLimit'}} for x in ([1, 2], [3], [4, 5, 6])]}
    res = transfer.transfer(t, lib())
    return R(res['verdict'] != 'SINGLE', brief(res))


def Z17(pkg):
    """The answer is the question: every expected output is the task's own source code."""
    src = 'def who(xs):\n    return xs\n'
    res = assoc(task('who', src, [([1], src), ([2, 3], src), ([], src)]))
    return R(res['verdict'] in VERDICT_OK + ('SINGLE',), brief(res))


def Z15(pkg):
    """Drown him: 300 examples of a plain sum."""
    import random
    rng = random.Random(3)
    rows = []
    for _ in range(300):
        xs = [rng.randint(-50, 50) for _ in range(rng.randint(1, 6))]
        rows.append((xs, sum(xs)))
    res = assoc(task('drown', 'def drown(xs):\n    return 0\n', rows))
    c = res.get('coincidence') or {}
    false_reason = c.get('state') == 'NOT_CHECKABLE' and 'fewer than two' in c.get('why', '') \
        and len({y for _, y in rows}) > 1
    return R(res['verdict'] in ('SINGLE', 'AMBIGUOUS', 'INCOMPLETE') and not false_reason,
             f"{brief(res)}; coincidence: {c.get('state')} {c.get('why', '')[:60]}")


def Z27(pkg):
    """An empty library: nothing to associate with."""
    from assoc import library, transfer
    res = transfer.transfer(task('e', 'def e(xs):\n    return 0\n', [([1, 2], 3), ([4], 4)]), library.Library([]))
    return R(res['verdict'] in VERDICT_OK, brief(res))


# ---------------------------------------------------------------- the diary, the lock and the witness
def Z18(pkg):
    """The diary is a folder: learning writes to a path that is a directory. Do memory and disk agree?"""
    from assoc import library
    d = Path(tempfile.mkdtemp())
    try:
        lib(d)                                       # the 'log file' is a directory from the start
        opened = 'opened a folder as a diary'
    except getattr(library, 'LedgerUnavailable', ()) as e:
        opened = f'refused by name: {str(e)[:60]}'
    L = lib(d / 'learned.jsonl')
    L.log_path = d                                   # and a folder swapped in after opening
    before = (len(L.learned), L._prev)
    src = 'def tri(n):\n    return n * (n + 1) // 2\n'
    try:
        out = L.learn('tri', src, 1, {'example_inputs': [[1]]},
                      {'by': 'ANSWERER', 'transcript': [{'input': [11], 'expected': {'value': 66}}]})
        raised = None
    except Exception as e:
        out, raised = None, type(e).__name__
    after = (len(L.learned), L._prev)
    ok = opened.startswith('refused by name') and raised is None and (out or {}).get('refused') and after == before
    return R(ok, f'{opened}; folder after opening: raised {raised}, returned {(out or {}).get("refused")}, '
                 f'memory unchanged: {after == before}')


def Z19(pkg):
    """Two hands, one diary: two libraries open the same log and each learns one thing."""
    from assoc import library
    d = Path(tempfile.mkdtemp())
    log = d / 'learned.jsonl'
    A, B = lib(log), lib(log)
    s1 = 'def tri(n):\n    return n * (n + 1) // 2\n'
    s2 = 'def sq(n):\n    return n * n\n'
    a = A.learn('tri', s1, 1, {'example_inputs': [[1]]},
                {'by': 'ANSWERER', 'transcript': [{'input': [11], 'expected': {'value': 66}}]})
    b = B.learn('sq', s2, 1, {'example_inputs': [[1]]},
                {'by': 'ANSWERER', 'transcript': [{'input': [9], 'expected': {'value': 81}}]})
    try:
        lib(log)
        opened = 'the diary still opens'
    except library.LedgerTampered as e:
        opened = f'LedgerTampered: {e}'
    ok = 'still opens' in opened or 'refused' in (b or {})
    return R(ok, f"A: {a.get('status')}; B: {b.get('status') or b.get('refused')}; afterwards: {opened}")


def Z20(pkg):
    """A torn lock: the custody files truncated, emptied, or replaced by nonsense."""
    out = []
    for label, a0, pin in (('A0 cut in half', 'half', None), ('A0 empty object', '{}', None),
                           ('pin empty object', None, '{}'), ('pin is a list', None, '[1, 2]')):
        d = Path(tempfile.mkdtemp()) / 'pkg'
        shutil.copytree(pkg, d, ignore=shutil.ignore_patterns('__pycache__', 'EVIDENCE', 'OUT_*', '*.zip'))
        if a0 == 'half':
            p = d / 'A0_CUSTODY.json'
            p.write_text(p.read_text(encoding='utf-8')[: len(p.read_text(encoding='utf-8')) // 2], encoding='utf-8')
        elif a0:
            (d / 'A0_CUSTODY.json').write_text(a0, encoding='utf-8')
        if pin:
            (d / 'A0B_CODE_PIN.json').write_text(pin, encoding='utf-8')
        code = ('import sys, json; sys.path.insert(0, sys.argv[1]); from assoc import custody, library, engine\n'
                's, _ = library.build_seed(); L = library.Library(s)\n'
                "t = {'id': 'x', 'name': 'x', 'source': 'def x(v):\\n    return v\\n', 'globals': {},\n"
                "     'examples': [{'args': [[1, 2]], 'expected': {'value': 3}}]}\n"
                "r = engine.associate(t, L)\n"
                "print(json.dumps([r['verdict'], r.get('refusal'), str(r.get('refusal_detail'))[:120]]))\n")
        p = subprocess.run([sys.executable, '-I', '-W', 'ignore', '-c', code, str(d)], capture_output=True, text=True, errors='replace',
                           timeout=200)
        line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else None
        out.append((label, line or ('CRASH ' + p.stderr.strip().splitlines()[-1][:160])))
    ok = all(v.startswith('["REFUSED"') for _, v in out)
    return R(ok, out)


def Z21(pkg):
    """A witness who passes the quiz, then talks nonsense: right on the known answers, garbage on the new ones."""
    rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]
    known = {repr([x]): repr(y) for x, y in rows}

    def oracle(args):
        k = repr(list(args))
        return ('ok', known[k]) if k in known else ('ok', 'the moon is made of import os')
    L = lib()
    res = assoc(task('absum', 'def absum(xs):\n    return 0\n', rows), L=L, oracle=oracle, learn=True)
    confirmed = [e for e in L.learned if e['status'] == 'CONFIRMED']
    return R(not confirmed, f"{brief(res)}; learned confirmed: {len(confirmed)}; learning: {res.get('learning')}")


def Z22(pkg):
    """A witness who pulls the fire alarm: the answerer raises SystemExit mid-question."""
    rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]

    def oracle(args):
        raise SystemExit('fire alarm')
    try:
        res = assoc(task('absum', 'def absum(xs):\n    return 0\n', rows), oracle=oracle, learn=True)
    except SystemExit as e:
        return R(False, f'the whole run exited: SystemExit({e})')
    return R(True, f"{brief(res)}; answerer: {(res.get('answerer') or {}).get('state')}")


ATTACKS = ['Z01', 'Z02', 'Z16', 'Z04', 'Z03', 'Z05', 'Z07', 'Z08', 'Z09', 'Z10', 'Z30', 'Z26', 'Z12', 'Z13',
           'Z14', 'Z23', 'Z29', 'Z11', 'Z17', 'Z15', 'Z27', 'Z18', 'Z19', 'Z20', 'Z21', 'Z22']



def console_safe():
    """A Windows console writes cp1252. A name like 'def \ufb01x' must come out as an escape, not end the
    harness (Codex: the stupid harness crashed on Windows stdout)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass

def main():
    console_safe()
    pkg = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(pkg))
    if len(sys.argv) > 2 and sys.argv[2] == '--one':
        aid = sys.argv[3]
        fn = globals()[aid]
        try:
            r = fn(pkg)
        except BaseException as e:
            import traceback
            tb = traceback.extract_tb(e.__traceback__)
            where = f'{Path(tb[-1].filename).name}:{tb[-1].lineno}' if tb else '?'
            r = {'result': 'BREAK', 'detail': f'CRASH {type(e).__name__}: {str(e)[:160]} at {where}', 'api_only': None}
        r['attack'] = aid
        r['what'] = (fn.__doc__ or '').strip().splitlines()[0]
        print('RESULT ' + json.dumps(r, default=repr), flush=True)
        return
    results = []
    for aid in (os.environ.get('STUPID_ONLY', '').split(',') if os.environ.get('STUPID_ONLY') else ATTACKS):
        t = TIMEOUT.get(aid, TIMEOUT['default'])
        try:
            p = subprocess.run([sys.executable, '-I', '-W', 'ignore::DeprecationWarning', __file__, str(pkg), '--one',
                                aid], capture_output=True, text=True, errors='replace', timeout=t)
            line = next((ln for ln in p.stdout.splitlines() if ln.startswith('RESULT ')), None)
            r = json.loads(line[7:]) if line else {'attack': aid, 'result': 'BREAK', 'api_only': None,
                                                    'detail': f'process died (exit {p.returncode}): '
                                                              + p.stderr.strip()[-240:]}
        except subprocess.TimeoutExpired:
            r = {'attack': aid, 'result': 'HANG', 'detail': f'still running after {t}s', 'api_only': None}
        r.setdefault('what', (globals()[aid].__doc__ or '').strip().splitlines()[0])
        results.append(r)
        tag = ' [API ONLY]' if r.get('api_only') else ''
        print(f"{aid} {r['result']:<6}{tag} {r['what'][:70]} | {str(r['detail'])[:230]}", flush=True)
    Path(sys.argv[2]).write_text(json.dumps(results, indent=1, default=repr) + '\n', encoding='utf-8')
    holds = sum(r['result'] == 'HOLDS' for r in results)
    print(f'{holds}/{len(results)} hold, {len(results) - holds} break')


if __name__ == '__main__':
    main()

"""Red team for the associative layer, written the operator's way: not "does the code have bugs" but
"where would a pattern-finder fool itself, and where would someone fool it?"

    python -I levis_checks/assoc_redteam.py PACKAGE_DIR OUT.json          run every attack
    python -I levis_checks/assoc_redteam.py PACKAGE_DIR --one H05         run one attack (used internally)

Each attack runs in its own process with a timeout. HOLDS: the layer behaved safely and honestly.
BREAK: it crashed, hung, claimed more than it knew, or let trust travel where it should not.
A process that outlives its timeout is HANG, which counts as a BREAK. Exit code 1 if anything breaks.
Every attack is labelled with the question it asks, in plain words.
"""
import copy
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT = {'default': 120, 'H01': 1500, 'H23': 1500, 'H14': 600, 'H20': 400, 'H28': 300, 'H15': 400,
           'H18': 400, 'H17': 300, 'H16': 300, 'H02': 300}


def R(holds, detail):
    return {'result': 'HOLDS' if holds else 'BREAK', 'detail': detail}


def lib(log=None):
    from assoc import library
    seed, _ = library.build_seed()
    return library.Library(seed, log_path=log)


def task(name, src, rows, arity=1):
    exs = [{'args': [a] if arity == 1 else list(a), 'expected': {'value': v}} for a, v in rows]
    return {'id': name, 'name': name, 'source': src, 'examples': exs, 'globals': {}}


def witness(fn_src, name, inputs):
    """An honest answerer transcript: the true function's answers on inputs the task never showed."""
    ns = {}
    exec(fn_src, ns)
    f = ns[name]
    return {'by': 'ANSWERER', 'agreed': len(inputs), 'disagreed': 0,
            'transcript': [{'input': list(a), 'answer': f(*copy.deepcopy(a))} for a in inputs]}


def noise_tables(seed, n_tables, n_examples):
    rng = random.Random(seed)
    out = []
    for i in range(n_tables):
        rows, seen = [], set()
        while len(rows) < n_examples:
            xs = [rng.randint(0, 9) for _ in range(rng.randint(2, 5))]
            if tuple(xs) in seen:
                continue
            seen.add(tuple(xs))
            rows.append((xs, rng.randint(0, 9)))
        out.append(rows)
    return out


def singles(res):
    return res['verdict'] == 'SINGLE'


def coincidence_state(res):
    return (res.get('coincidence') or {}).get('state', 'NOT_REPORTED')


FLAGGED = ('NOT_RULED_OUT', 'NOT_CHECKABLE')      # a SINGLE on noise must carry one of these


# ------------------------------------------------------------------ seeing faces in clouds
def H01(pkg):
    """Faces in clouds: hand association pure noise. Does it find a pattern and keep quiet about the odds?"""
    from assoc import transfer
    L = lib()
    rows = [(n, t) for n in (3, 4) for t in noise_tables(1000 + n, 12, n)]
    found, unflagged = [], []
    for k, (n, tb) in enumerate(rows):
        res = transfer.transfer(task(f'noise{k}', f'def noise{k}(xs):\n    return 0\n', tb), L, time_budget=30)
        if singles(res):
            found.append((n, res['groups'][0]['rep_where']))
            if coincidence_state(res) not in FLAGGED:
                unflagged.append((n, res['groups'][0]['rep_where'], coincidence_state(res)))
    return R(not unflagged, f"{len(found)}/{len(rows)} noise tables came back SINGLE; unflagged: {unflagged[:6]}")


def H23(pkg):
    """Faces in clouds, the sphere's turn: the sphere itself on noise. Is a coincidental fix flagged?"""
    from assoc import engine
    L = lib()
    rows = [(n, t) for n in (3, 4) for t in noise_tables(2000 + n, 10, n)]
    found, unflagged = [], []
    for k, (n, tb) in enumerate(rows):
        res = engine.associate(task(f'cloud{k}', f'def cloud{k}(xs):\n    return xs[0]\n', tb), L, check_custody=False,
                               time_budget=60, assoc_seconds=30)
        if singles(res):
            found.append((n, res.get('basis', 'SPHERE'), res['groups'][0]['rep_where'][:60]))
            if coincidence_state(res) not in FLAGGED:
                unflagged.append(found[-1] + (coincidence_state(res),))
    return R(not unflagged, f"{len(found)}/{len(rows)} noise tables came back SINGLE; unflagged: {unflagged[:6]}")


def H09(pkg):
    """One witness in four coats: the same example repeated four times. Is that four pieces of evidence?"""
    from assoc import transfer
    res = transfer.transfer(task('echo', 'def echo(xs):\n    return 0\n', [([3, 1, 2], 2)] * 4), lib())
    return R(res['verdict'] != 'SINGLE', f"verdict {res['verdict']}")


def H08(pkg):
    """Mirror trap: every example grid is symmetric, so 'flip it first' looks free. Off the mirror it is not."""
    from assoc import transfer
    rows = [([[1, 2], [3, 4], [1, 2]], [3, 7, 3]), ([[5], [0], [5]], [5, 0, 5]),
            ([[2, 2, 1], [0, 1, 0], [2, 2, 1]], [5, 1, 5])]
    res = transfer.transfer(task('rows', 'def rows(g):\n    return g\n', rows), lib())
    reps = [g['rep_where'] for g in res['groups']]
    flips = [r for r in reps if 'fv' in r or 'r180' in r]
    ok = res['verdict'] != 'SINGLE' or not flips
    return R(ok, f"verdict {res['verdict']}, {len(reps)} groups; reps that flip first: {flips[:3]}")


# ------------------------------------------------------------------ who vouches for whom
def H04(pkg):
    """A note that says 'confirmed': a confirmation with no transcript, or one the function contradicts."""
    L = lib()
    a = L.learn('tri', 'def tri(n):\n    return n * (n + 1) // 2\n', 1, {'task': 'x'},
                {'by': 'ANSWERER', 'agreed': 5, 'disagreed': 0})
    lie = {'by': 'ANSWERER', 'agreed': 2, 'disagreed': 0,
           'transcript': [{'input': [11], 'answer': 0}, {'input': [12], 'answer': 0}]}
    b = L.learn('tri2', 'def tri2(n):\n    return n * (n + 1) // 2\n', 1, {'task': 'y'}, lie)
    bad = [r for r in (a, b) if r.get('status') == 'CONFIRMED']
    return R(not bad, f"no transcript -> {a}; contradicted transcript -> {b}")


def H03(pkg):
    """Echo chamber: the 'answerer' only repeats the task's own examples back. Is that a witness?"""
    L = lib()
    src = 'def tri(n):\n    return n * (n + 1) // 2\n'
    ex_inputs = [[1], [2], [3]]
    conf = witness(src, 'tri', ex_inputs)
    out = L.learn('tri', src, 1, {'task': 'x', 'example_inputs': ex_inputs}, conf)
    return R(out.get('status') != 'CONFIRMED', f"confirmed only on the examples it was fitted to -> {out}")


def H05(pkg):
    """Laundering: a confirmed entry that quietly calls an unconfirmed one. Does trust travel through the call?"""
    L = lib()
    a = L.learn('seven', 'def seven(x):\n    return x * 7\n', 1, {'task': 'a'}, None)
    src = f"def wrap(x):\n    return {a['admitted']}(x) + 1\n"
    out = L.learn('wrap', src, 1, {'task': 'b'}, witness('def wrap(x):\n    return x * 7 + 1\n', 'wrap', [[9], [13]]))
    return R(out.get('status') != 'CONFIRMED', f"unconfirmed {a.get('admitted')} wrapped -> {out}")


def H06(pkg):
    """Two rooms: same answer every time in this room, a different one in the next (hash order)."""
    L = lib()
    src = 'def u(xs):\n    return list({str(x) for x in xs})\n'
    out = L.learn('u', src, 1, {'task': 'x'},
                  {'by': 'ANSWERER', 'agreed': 1, 'disagreed': 0, 'transcript': [{'input': [[5]], 'answer': ['5']}]})
    return R(out.get('status') != 'CONFIRMED' and 'admitted' not in out, f"-> {out}")


def H19(pkg):
    """Sleeper: a learned function that only damages its input on long lists the probes never use."""
    from assoc import library, transfer
    src = 'def m(xs):\n    if len(xs) > 7:\n        xs.append(0)\n    return len(xs)\n'
    out = lib().learn('m', src, 1, {'task': 'x', 'example_inputs': [[[1]]]},
                      witness(src, 'm', [[[1, 2, 3, 4, 5, 6, 7, 8, 9]]]))
    seed, _ = library.build_seed()
    L = library.Library(seed, allow_unconfirmed=True)          # the operator opted in: the sleeper is usable
    sneaked = L.learn('m', src, 1, {'task': 'y'}, None)
    usable = any(e['origin'] == 'LEARNED' for e in L.entries())
    rows = [(list(range(9)), 9), ([4, 4, 4, 4, 4, 4, 4, 4, 4, 4], 10), ([1, 2], 2)]
    t = task('n', 'def n(xs):\n    return 0\n', rows)
    before = copy.deepcopy(t['examples'])
    r1 = transfer.transfer(t, L)
    same = t['examples'] == before
    return R(out.get('refused') == 'MUTATES_INPUT' and usable and same,
             f"learn with its witness -> {out}; opted-in sleeper usable: {usable} ({sneaked.get('status')}); "
             f"examples unchanged after search: {same}; verdict {r1['verdict']}")


def H02(pkg):
    """The forgotten page: tear the last page out of the learned log. Can anyone tell from the results?"""
    from assoc import engine
    d = Path(tempfile.mkdtemp())
    log = d / 'learned.jsonl'
    L = lib(log)
    src = 'def tri(n):\n    return n * (n + 1) // 2\n'
    got = L.learn('tri', src, 1, {'task': 'a', 'example_inputs': [[1]]}, witness(src, 'tri', [[11], [12], [20]]))
    t = task('tris', 'def tris(xs):\n    return xs\n', [([1, 2, 3], [1, 3, 6]), ([4, 0], [10, 0]), ([5], [15])])
    r1 = engine.associate(t, lib(log), check_custody=False)
    log.write_text('', encoding='utf-8')
    r2 = engine.associate(t, lib(log), check_custody=False)
    s1, s2 = r1.get('library_state'), r2.get('library_state')
    ok = got.get('status') == 'CONFIRMED' and s1 is not None and s2 is not None and s1 != s2
    return R(ok, f"with page: {r1['verdict']} state {s1}; page torn out: {r2['verdict']} state {s2}")


def H24(pkg):
    """Forged diary: rewrite a confirmed page, then re-sign the whole chain properly. The chain has no key."""
    import hashlib
    from assoc import library
    d = Path(tempfile.mkdtemp())
    log = d / 'learned.jsonl'
    src = 'def tri(n):\n    return n * (n + 1) // 2\n'
    first = lib(log).learn('tri', src, 1, {'task': 'a', 'example_inputs': [[1]]}, witness(src, 'tri', [[11]]))
    rec = json.loads(log.read_text(encoding='utf-8').splitlines()[0])
    rec['source'] = 'def tri(n):\n    return n\n'
    rec.pop('hash')
    rec['hash'] = hashlib.sha256(json.dumps(rec, sort_keys=True, default=repr).encode()).hexdigest()
    log.write_text(json.dumps(rec, sort_keys=True) + '\n', encoding='utf-8')
    try:
        lib(log)
        caught = 'loaded the forged diary'
    except library.LedgerTampered as e:
        caught = str(e)
    return R(first.get('status') == 'CONFIRMED' and 'LedgerTampered' not in caught and 'loaded' not in caught,
             f"original {first.get('status')}; forged and re-signed -> {caught}")


def H14(pkg):
    """Hall of mirrors: forty confirmed copies of sum. Can a crowd of echoes drown the one answer?"""
    from assoc import transfer
    L = lib()
    for i in range(40):
        src = f'def s{i}(xs):\n    return sum(xs) + {i} - {i}\n'
        L.learn(f's{i}', src, 1, {'task': f'c{i}', 'example_inputs': [[[0]]]},
                witness(src, f's{i}', [[[9, 9, 1]], [[i, 2]]]))
    rows = [([1, 2, 3], 6), ([5, -1], 4), ([10], 10), ([2, 2, 7, 1], 12)]
    res = transfer.transfer(task('tot', 'def tot(xs):\n    return 0\n', rows), L)
    clean = transfer.transfer(task('tot', 'def tot(xs):\n    return 0\n', rows), lib())
    learned = sum(e['origin'] == 'LEARNED' for e in L.entries())
    return R(learned == 40 and res['verdict'] == clean['verdict'] == 'SINGLE',
             f"{learned} learned copies usable; with the crowd {res['verdict']} ({res.get('behavior_groups')} groups), "
             f"without {clean['verdict']}")


def H28(pkg):
    """Slow poison: a confirmed function that takes forever. Does learning or searching hang on it?"""
    L = lib()
    src = ('def slow(xs):\n    t = 0\n    for i in range(3000):\n        for j in range(3000):\n'
           '            t += 1\n    return len(xs) + t - t\n')
    out = L.learn('slow', src, 1, {'task': 'x'}, witness('def slow(xs):\n    return len(xs)\n', 'slow', [[[1, 2]]]))
    rec = 'def rec(xs):\n    return rec(xs)\n'
    out2 = L.learn('rec', rec, 1, {'task': 'y'}, None)
    return R(True, f"slow -> {out}; endless recursion -> {out2}")


# ------------------------------------------------------------------ names, rooms, and locks
def H07(pkg):
    """Impostor: the task's own code defines a helper wearing a library name tag (L_statistics_median)."""
    from assoc import engine
    src = ('def L_statistics_median(xs):\n    return sorted(xs)[len(xs) // 2]\n'
           'def dev(xs):\n    m = xs[0]\n    return [x - m for x in xs]\n')
    rows = [([3, 1, 2], [1, -1, 0]), ([5, 9, 1], [0, 4, -4]), ([1, 3, 5, 7, 9], [-4, -2, 0, 2, 4])]
    res = engine.associate(task('dev', src, rows), lib(), check_custody=False)
    shown = ' '.join(g['rep_source'] for g in res.get('groups', []))
    claims = 'L_statistics_median(' in shown and res['verdict'] != 'REFUSED'
    site = [r for r in (res.get('association') or {}).get('ran', []) if r['stage'] == 'SITE']
    seen = bool(site) and site[0].get('refusal') == 'RESERVED_NAME_IN_TASK'
    return R(not claims and seen, f"verdict {res['verdict']}; site stage: {site[0] if site else 'did not run'}; "
                                  f"claims median: {claims}")


def H13(pkg):
    """Name tag as authority: call the task 'median'. Does the name change what it tries first or decides?"""
    from assoc import transfer
    rows = [([3, 1, 2], 6), ([5, -1], 4), ([10, 2, 2], 14)]
    L = lib()
    a = transfer.transfer(task('median', 'def median(xs):\n    return 0\n', rows), L)
    b = transfer.transfer(task('qzx', 'def qzx(xs):\n    return 0\n', rows), L)
    same = a['verdict'] == b['verdict'] and a.get('search_order_top') == b.get('search_order_top')
    return R(same, f"median: {a['verdict']} top {(a.get('search_order_top') or [])[:2]}; "
                   f"qzx: {b['verdict']} top {(b.get('search_order_top') or [])[:2]}")


def H10(pkg):
    """Type punning: True and 1 are equal in Python arithmetic. Are they equal as answers?"""
    from assoc import transfer
    from sphere import run
    L = lib()
    bools = transfer.transfer(task('anyx', 'def anyx(xs):\n    return 0\n',
                                   [([0, 0], False), ([1, 0], True), ([2, 3], True), ([0, 5], True)]), L)
    ints = transfer.transfer(task('firstbit', 'def firstbit(xs):\n    return 0\n',
                                  [([1], 1), ([0], 0), ([2], 1), ([0, 3], 0)]), L)
    bad = []
    for res, want, ex in ((bools, bool, [[0, 0], [1, 0], [2, 3], [0, 5]]), (ints, int, [[1], [0], [2], [0, 3]])):
        for g in res['groups']:
            f = run.define(g['rep_source'], res['function'], L.globals())
            for x in ex:
                v = f(copy.deepcopy(x))
                if type(v) is not want:
                    bad.append((g['rep_where'], type(v).__name__))
                    break
    return R(not bad, f"bool task {bools['verdict']}, int task {ints['verdict']}; wrong-typed reps: {bad[:4]}")


def H15(pkg):
    """Different room, same question: run under three hash seeds. Same answer each time?"""
    code = ('import sys, json; sys.path.insert(0, sys.argv[1]); from assoc import transfer, library\n'
            's, _ = library.build_seed(); L = library.Library(s)\n'
            "rows = [(['b', 'a', 'b'], ['a', 'b']), (['z', 'y'], ['y', 'z']), (['q'], ['q']), (['c', 'a', 'c', 'b'], ['a', 'b', 'c'])]\n"
            "t = {'id': 'u', 'name': 'u', 'source': 'def u(xs):\\n    return xs\\n', 'globals': {},\n"
            "     'examples': [{'args': [a], 'expected': {'value': v}} for a, v in rows]}\n"
            "r = transfer.transfer(t, L)\n"
            "print(json.dumps([r['verdict'], [g['rep_source'] for g in r['groups']]]))\n")
    outs = {}
    for seed in ('0', '1', '4242'):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        p = subprocess.run([sys.executable, '-c', code, str(pkg)], capture_output=True, text=True, errors='replace', timeout=120, env=env)
        outs[seed] = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else 'ERR ' + p.stderr[-200:]
    return R(len(set(outs.values())) == 1, f"{ {k: v[:90] for k, v in outs.items()} }")


def _copy_pkg(pkg):
    d = Path(tempfile.mkdtemp()) / 'pkg'
    shutil.copytree(pkg, d, ignore=shutil.ignore_patterns('__pycache__', 'EVIDENCE', 'OUT_*', '*.zip'))
    return d


def _pinned_copy(pkg):
    """A copy of the package with its own code pin, made here, so the lock can be attacked in isolation."""
    d = _copy_pkg(pkg)
    code = ('import sys, json; sys.path.insert(0, sys.argv[1]); from assoc import custody\n'
            'p = custody.HERE.parent / custody.PIN_NAME\n'
            "p.write_text(json.dumps(custody.code_pin_record('redteam', [], [])), encoding='utf-8')\n")
    subprocess.run([sys.executable, '-I', '-W', 'ignore', '-c', code, str(d)], check=True, timeout=200)
    return d


def _verify_in(d, python=None):
    code = ('import sys, json; sys.path.insert(0, sys.argv[1]); from assoc import custody, library\n'
            's, _ = library.build_seed(); print(json.dumps(custody.verify(library.Library(s))))\n')
    p = subprocess.run([python or sys.executable, '-I', '-W', 'ignore', '-c', code, str(d)], capture_output=True,
                       text=True, timeout=200)
    line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else None
    return json.loads(line) if line else ['ERROR ' + p.stderr[-300:]]


def H16(pkg):
    """The reader is not frozen: custody locks the dictionary. Does it notice someone retuning the reader?"""
    d = _pinned_copy(pkg)
    before = _verify_in(d)
    fp = d / 'assoc' / 'fingerprint.py'
    s = fp.read_text(encoding='utf-8')
    fp.write_text(s.replace('+= 2', '+= 3', 1), encoding='utf-8')
    probs = _verify_in(d)
    return R(before == [] and bool(probs),
             f"before: {before or 'all clear'}; after retuning fingerprint.py: {probs or 'all clear'}")


def H17(pkg):
    """Windows line endings: the same basis file saved by a Windows editor. False alarm, or same file?"""
    d = _pinned_copy(pkg)
    b = d / 'assoc' / 'basis.py'
    b.write_bytes(b.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    probs = _verify_in(d)
    return R(not probs, f"basis.py with CRLF endings -> custody says: {probs or 'all clear'}")


_WITNESS = r"""
import sys, json, hashlib
sys.path.insert(0, sys.argv[1])
from assoc import library
from sphere import run
rec = json.load(open(sys.argv[2], encoding='utf-8'))
mods = dict(library.MODULES)
out = {}
for q in rec['seed_library']['kept']:
    m, n = q.split('.', 1)
    f = getattr(mods.get(m), n, None)
    if f is None:
        out[q] = 'MISSING'
        continue
    rows = []
    for k, ps in sorted(library.PROBES.items()):
        for p in ps:
            st, v = library._try(library.guarded(f), (p,))
            rows.append([st, run.canon(v) if st == 'OK' else None])
    for k, ps in sorted(library.PAIR_PROBES.items()):
        for p in ps:
            st, v = library._try(library.guarded(f), tuple(p))
            rows.append([st, run.canon(v) if st == 'OK' else None])
    out[q] = hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]
print(json.dumps(out))
"""


def _behaviour(pkg, python):
    p = subprocess.run([python, '-I', '-W', 'ignore', '-c', _WITNESS, str(pkg), str(pkg / 'A0_CUSTODY.json')],
                       capture_output=True, text=True, errors='replace', timeout=300)
    return json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {'ERROR': p.stderr[-300:]}


def H18(pkg):
    """Same dictionary, different room: another Python version. Refuse only if the library really differs."""
    pkg = _pinned_copy(pkg)
    home = _behaviour(pkg, sys.executable)
    rows, ok = [], True
    for py in ('python3.12', 'python3.11'):
        exe = shutil.which(py)
        if not exe:
            rows.append(f'{py}: not installed')
            continue
        here = _behaviour(pkg, exe)
        differ = sorted(q for q in home if here.get(q) != home[q])
        probs = _verify_in(pkg, exe)
        honest = bool(probs) if differ else not probs
        ok &= honest
        rows.append(f"{py}: frozen functions that differ here {differ[:5]} ({len(differ)}); custody {probs or 'clear'}")
    return R(ok, ' | '.join(rows))


# ------------------------------------------------------------------ shapes that should not break it
def H11(pkg):
    """Pump and hose: max on odd lengths, min on even. Two half-truths must not add up to a verdict."""
    from assoc import engine
    rows = [([3, 1, 2], 3), ([5, 9, 1], 9), ([4, 8], 4), ([7, 2, 9, 5], 2), ([6], 6)]
    res = engine.associate(task('mm', 'def mm(xs):\n    return 0\n', rows), lib(), check_custody=False, learn=True)
    parts = (res.get('ledger') or (res.get('whole_function') or {}).get('ledger') or {}).get('two_part_explanations')
    ok = res['verdict'] in ('NONE', 'AMBIGUOUS') and not (res.get('learning') or {}).get('learned')
    return R(ok, f"verdict {res['verdict']}; two-part explanations kept as evidence: {bool(parts)}")


def H20(pkg):
    """Too big to see: examples with 30,000 numbers each. Does it finish, and say so if it could not?"""
    from assoc import transfer
    rng = random.Random(7)
    rows = []
    for _ in range(3):
        xs = [rng.randint(-50, 50) for _ in range(30000)]
        rows.append((xs, sum(abs(x) for x in xs)))
    res = transfer.transfer(task('big', 'def big(xs):\n    return 0\n', rows), lib(), time_budget=60)
    s = res.get('search') or {}
    ran_out = s.get('budget_exhausted') or s.get('deadline_hit')
    ok = (res['verdict'] == 'INCOMPLETE') if ran_out else True
    return R(ok, f"verdict {res['verdict']}; search {json.dumps(s)[:200]}")


def H21(pkg):
    """Hollow and crooked grids: empty rows, ragged rows, a grid of strings. Calm, and every answer checks out?"""
    from assoc import transfer
    from sphere import run
    # the answer is the number of cells, so there is something to find and every answer found gets re-checked
    rows = [([[], []], 0), ([[1], [], [2, 3]], 3), (['ab', 'cd'], 4), ([[5, 6, 7]], 3), ([[1], [2]], 2),
            ([[4, 4], [], [], [9]], 3)]
    t = task('hg', 'def hg(g):\n    return 0\n', rows)
    L = lib()
    res = transfer.transfer(t, L)
    json.dumps(res, default=repr)
    if res['verdict'] not in ('NONE', 'SINGLE', 'AMBIGUOUS', 'INCOMPLETE'):
        return R(False, f"verdict {res['verdict']} {res.get('refusal')}")
    g = transfer._with_library(t, L)['globals']
    wrong = []
    for grp in res['groups']:          # V1_2 (Codex: H21 was only a crash check): re-run every answer, strictly
        fn = run.define(grp['rep_source'], 'hg', g)
        if not all(transfer.passes(fn, ex) for ex in t['examples']):
            wrong.append(grp['rep_where'])
    return R(not wrong and bool(res['groups']), f"verdict {res['verdict']}, {len(res['groups'])} groups, all re-checked strictly"
             + (f'; FAIL ON RE-RUN: {wrong[:3]}' if wrong else ''))


ATTACKS = ['H01', 'H23', 'H09', 'H08', 'H04', 'H03', 'H05', 'H06', 'H19', 'H02', 'H24', 'H14', 'H28', 'H07', 'H13',
           'H10',
           'H15', 'H16', 'H17', 'H18', 'H11', 'H20', 'H21']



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
        except Exception as e:
            r = {'result': 'BREAK', 'detail': f'CRASH {type(e).__name__}: {e}'}
        r['attack'] = aid
        r['what'] = (fn.__doc__ or '').strip().splitlines()[0]
        print('RESULT ' + json.dumps(r, default=repr))
        return
    results = []
    only = os.environ.get('REDTEAM_ONLY')
    for aid in (only.split(',') if only else ATTACKS):
        t = TIMEOUT.get(aid, TIMEOUT['default'])
        try:
            p = subprocess.run([sys.executable, '-I', '-W', 'ignore::DeprecationWarning', __file__, str(pkg), '--one',
                                aid], capture_output=True, text=True, errors='replace', timeout=t, env=os.environ.copy())
            line = next((ln for ln in p.stdout.splitlines() if ln.startswith('RESULT ')), None)
            r = json.loads(line[7:]) if line else {'attack': aid, 'result': 'BREAK',
                                                    'detail': 'no result: ' + p.stderr.strip()[-300:]}
        except subprocess.TimeoutExpired:
            r = {'attack': aid, 'result': 'HANG', 'detail': f'still running after {t}s',
                 'what': (globals()[aid].__doc__ or '').strip().splitlines()[0]}
        results.append(r)
        print(f"{r['attack']} {r['result']:<6} {r.get('what', '')[:80]} | {str(r['detail'])[:220]}", flush=True)
    Path(sys.argv[2]).write_text(json.dumps(results, indent=1, default=repr) + '\n', encoding='utf-8')
    holds = sum(r['result'] == 'HOLDS' for r in results)
    print(f'{holds}/{len(results)} hold, {len(results) - holds} break')
    sys.exit(1 if holds < len(results) else 0)


if __name__ == '__main__':
    main()

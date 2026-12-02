"""The gate: deterministic checks a candidate must pass, cheapest first (LAB, authority NONE).

    G1 extract   one ```python block (or the bare reply) that parses, holding `def <name>`
    G2 signature the arguments match the contract exactly
    G3 capability a static AST filter: no imports beyond the contract's list, no eval/exec/open/getattr/...,
                 no dunder attributes, no str.format, no global, no async; length cap
    G4 examples  the SHOWN examples, run in a separate Python process with restricted builtins and a timeout
    G5 held      the HELD checks the model never sees; on failure only the count is reported, never the inputs

The first failure stops the cascade and comes back as one exact sentence the model can act on.

Honest limit: G3 + restricted builtins + a child process + a timeout + a memory cap is a strong filter, not an OS
sandbox. Model-written code that passes G1-G3 does run on this machine. Keep antivirus on.

R1 (2026-11-29): the child gets the calls but never the expected values; it reports exact-type encoded results and
THIS process judges them (judge/same). The job goes over stdin, not into a file the candidate could read. The
child's stdout is discarded and its stderr is read through a bounded buffer, and its result file is size-capped,
so nothing the candidate does can grow this process's memory. G3 refuses every attribute that starts with "_".
"""
import ast, json, os, re, secrets, subprocess, sys, tempfile, threading
from pathlib import Path

HARNESS = Path(__file__).with_name('harness.py')
# Every fenced block with its info string, in order. Blocks tagged with another language (sh, bash, json, ...) are
# skipped; python/py/untagged blocks are tried. (Found by the inversion referee, INV-14: a ```sh block before the
# ```python block used to make the old single regex miss the Python block entirely.)
FENCE = re.compile(r'```([^\n`]*)\n(.*?)```', re.S)
PY_TAGS = {'', 'python', 'py', 'python3'}
BANNED_NAMES = {'eval', 'exec', 'compile', 'open', '__import__', 'globals', 'locals', 'vars', 'input', 'breakpoint',
                'getattr', 'setattr', 'delattr', 'exit', 'quit', 'help', 'memoryview', 'type', 'object', 'super',
                '__builtins__', '__loader__', '__spec__', 'classmethod', 'staticmethod', 'property'}
BANNED_ATTRS = {'format', 'format_map', 'mro', 'gi_frame', 'gi_code', 'f_globals', 'f_locals', 'f_back', 'cr_frame',
                'tb_frame', 'func_globals', 'func_code'}
BANNED_NODES = (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await, ast.AsyncFor, ast.AsyncWith, ast.ClassDef)


# Fail closed: if the child process could not cap its own memory, its results are refused, unless the operator
# explicitly allows uncapped runs (python -m lab.code_core.run --allow-uncapped). The choice is recorded in REPORT.json.
ALLOW_UNCAPPED = False


class Verdict(dict):
    """{'ok': bool, 'stage': 'G1'..'G5'|'PASS', 'code': short tag, 'message': exact sentence, ...}"""

    @property
    def ok(self):
        return self['ok']


def fail(stage, code, message, **extra):
    return Verdict(ok=False, stage=stage, code=code, message=message, **extra)


def extract(reply, name):
    """G1. Returns (source_of_just_that_function, None) or (None, Verdict). Extra text and extra code around the
    function are dropped, not run: only the target FunctionDef is kept."""
    text = (reply or '').replace('\r\n', '\n')
    fenced = FENCE.findall(text)
    blocks = [body for tag, body in fenced if tag.strip().lower() in PY_TAGS] if fenced else [text]
    first_error = None
    for block in blocks:
        try:
            mod = ast.parse(block)
        except SyntaxError as e:
            first_error = first_error or fail('G1', 'SYNTAX', f'SyntaxError: {e.msg} (line {e.lineno}).')
            continue
        fns = [n for n in mod.body if isinstance(n, ast.FunctionDef) and n.name == name]
        if not fns:
            continue
        node = fns[-1]
        if node.decorator_list:
            return None, fail('G1', 'DECORATOR', f'Do not put decorators on {name}.')
        src = ast.get_source_segment(block, node)
        return src.rstrip() + '\n', None
    if first_error:
        return None, first_error
    if not text.strip():
        return None, fail('G1', 'EMPTY', 'The reply was empty. Reply with the complete function in one ```python block.')
    return None, fail('G1', 'NO_FUNCTION', f'No `def {name}(...)` was found. Reply with the complete function in one ```python block.')


def normalized_sha(src):
    """Same logic written twice (different comments, docstring or spacing) hashes the same: duplicates are not re-run."""
    import hashlib
    node = ast.parse(src).body[0]
    if node.body and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], 'value', None), ast.Constant) \
            and isinstance(node.body[0].value.value, str):
        node.body = node.body[1:] or [ast.Pass()]
    return hashlib.sha256(ast.dump(node, annotate_fields=False).encode()).hexdigest()


def check_static(src, hole):
    """G2 + G3 on the extracted function. Returns None or a failing Verdict."""
    from .contract import arg_shape
    node = ast.parse(src).body[0]
    if arg_shape(node.args) != hole.args_shape:
        got = ast.unparse(node.args)
        return fail('G2', 'SIGNATURE', f'The signature must be exactly `{hole.signature}` (you wrote `def {hole.name}({got}):`).')
    lines = len(src.strip().splitlines())
    if lines > hole.max_lines:
        return fail('G3', 'TOO_LONG', f'{hole.name} is {lines} lines; keep it under {hole.max_lines}.')
    allowed = set(hole.imports)
    for n in ast.walk(node):
        if isinstance(n, BANNED_NODES):
            return fail('G3', 'CAPABILITY', f'`{type(n).__name__}` is not allowed in {hole.name}.')
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or '']
            for m in mods:
                if m.split('.')[0] not in allowed or (isinstance(n, ast.ImportFrom) and n.level):
                    ok = ', '.join(sorted(allowed)) or 'nothing'
                    return fail('G3', 'IMPORT', f'`import {m}` is not allowed here (allowed: {ok}).')
        if isinstance(n, ast.Name) and (n.id in BANNED_NAMES or (n.id.startswith('__') and n.id.endswith('__'))):
            return fail('G3', 'CAPABILITY', f'`{n.id}` is not allowed.')
        if isinstance(n, ast.Attribute) and (n.attr in BANNED_ATTRS or n.attr.startswith('_')):
            return fail('G3', 'CAPABILITY', f'`.{n.attr}` is not allowed (use an f-string instead of .format).'
                        if 'format' in n.attr else f'`.{n.attr}` is not allowed (names starting with _ are private).')
    return None


def scrubbed_env(tmp):
    keep = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT') if k in os.environ}
    return {**keep, 'HOME': str(tmp), 'USERPROFILE': str(tmp), 'TEMP': str(tmp), 'TMP': str(tmp), 'TMPDIR': str(tmp),
            'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8', 'PYTHONHASHSEED': '0'}


STDERR_KEEP = 64 * 1024            # bytes of the child's stderr kept (the tail); the rest is read and dropped
RESULT_CAP = 8 * 1024 * 1024       # a result file larger than this is refused unread


def _drain(stream, keep, box):
    """Read a pipe to the end, keeping only the last `keep` bytes, so a flood costs time, never memory."""
    tail = b''
    for chunk in iter(lambda: stream.read(65536), b''):
        tail = (tail + chunk)[-keep:]
    box.append(tail)


def _bounded_child(argv, cwd, env, job_bytes, timeout):
    """Run the child with the job on stdin, stdout discarded, stderr bounded. Returns (returncode|None, stderr_tail)."""
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    box = []
    reader = threading.Thread(target=_drain, args=(proc.stderr, STDERR_KEEP, box), daemon=True)
    reader.start()

    def feed():
        try:
            proc.stdin.write(job_bytes)
            proc.stdin.close()
        except OSError:
            pass
    writer = threading.Thread(target=feed, daemon=True)
    writer.start()
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        code = None
    reader.join(5)
    writer.join(5)
    return code, (box[0] if box else b'')


def same(a, b):
    """Strict comparison: a tuple is not a list, True is not 1, a returned object must be exactly the builtin type."""
    if type(a) is not type(b):
        return False
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


class _Malformed(Exception):
    pass


_SEQ = {'list': list, 'tuple': tuple, 'set': set, 'frozenset': frozenset}


def dec(e):
    """Rebuild the child's exact-type encoding into real builtin values (so no candidate object is ever compared)."""
    if not isinstance(e, list) or not e or not isinstance(e[0], str):
        raise _Malformed()
    tag = e[0]
    try:
        if tag == 'none':
            return None
        if tag == 'bool' and isinstance(e[1], bool):
            return e[1]
        if tag == 'int':
            return int(e[1])
        if tag == 'float':
            return float(e[1])
        if tag == 'complex':
            return complex(e[1])
        if tag == 'str' and isinstance(e[1], str):
            return e[1]
        if tag == 'bytes':
            return bytes.fromhex(e[1])
        if tag in _SEQ:
            return _SEQ[tag](dec(x) for x in e[1])
        if tag == 'dict':
            return {dec(k): dec(v) for k, v in e[1]}
    except (ValueError, TypeError, IndexError):
        raise _Malformed() from None
    raise _Malformed()   # 'other', 'too_large' or anything unknown: never equal to an expected literal


def judge(case, r, pure):
    """THIS process decides pass/fail from the child's raw report and the case's expected value."""
    from .contract import parse_call
    out = {'fn': r.get('fn')}
    if 'raised' in r:
        out['raised'] = str(r['raised'])[:300]
        want = case.get('raises')
        out['ok'] = bool(want) and want in (r.get('raised_types') or [])
        if out['ok']:
            out['raised_as_expected'] = want
        return out
    out['got'] = str(r.get('got_repr', ''))[:303]
    if 'raises' in case:
        out['ok'] = False
        return out
    try:
        got = dec(r.get('got'))
    except _Malformed:
        out['ok'] = False
        return out
    out['ok'] = same(got, ast.literal_eval(case['expect']))
    if out['ok'] and pure:
        try:
            after = dec(r.get('args_after'))
        except _Malformed:
            after = None
        _, args, kwargs = parse_call(case['call'], {case['call'].split('(', 1)[0].strip()})
        if not same(after, (args, kwargs)):
            out.update(ok=False, mutated=True)
    return out


def run_cases(sources, cases, pure, timeout=10, memory_mb=512, imports=()):
    """Run cases against the given function sources in a child process. Returns a dict with 'results' (one per case,
    judged HERE) or 'error' (TIMEOUT, CRASHED, MEMORY, RESULT_FORGED, RESULT_TOO_LARGE, ...). The child gets only the
    calls, never the expected values; the nonce proves the result file came from the harness."""
    nonce = secrets.token_hex(16)
    child_cases = [{'call': c['call']} for c in cases]
    job = json.dumps({'nonce': nonce, 'sources': sources, 'cases': child_cases, 'pure': pure,
                      'memory_mb': memory_mb, 'imports': sorted(imports)}).encode('utf-8')
    with tempfile.TemporaryDirectory(prefix='levis-code-core-') as tmp:
        res = Path(tmp) / 'result.json'
        code, err = _bounded_child([sys.executable, '-I', '-S', '-B', str(HARNESS), str(res)], tmp, scrubbed_env(tmp),
                                   job, timeout)
        if code is None:
            return {'error': 'TIMEOUT', 'detail': f'did not finish within {timeout}s (an endless loop?)'}
        if not res.exists():
            tail = err.decode('utf-8', 'replace').strip().splitlines()[-1:] or ['']
            kind = 'MEMORY' if 'MemoryError' in tail[0] or code in (-9, 3221225495, 0xC0000017) else 'CRASHED'
            return {'error': kind, 'detail': tail[0][:300] or f'exit code {code}'}
        if res.stat().st_size > RESULT_CAP:
            return {'error': 'RESULT_TOO_LARGE', 'detail': f'the result was over {RESULT_CAP // 2**20} MB; refused unread'}
        try:
            out = json.loads(res.read_text(encoding='utf-8'))
        except ValueError:
            return {'error': 'RESULT_FORGED', 'detail': 'the result file is not valid JSON'}
    if not isinstance(out, dict) or out.get('nonce') != nonce:
        return {'error': 'RESULT_FORGED', 'detail': 'the result file did not carry the harness nonce'}
    if str(out.get('memory_limit', 'none')).startswith('none') and not ALLOW_UNCAPPED:
        return {'error': 'ISOLATION_UNAVAILABLE',
                'detail': f'the memory cap could not be set ({out.get("memory_limit")}); refusing results. '
                          'Re-run with --allow-uncapped to accept that risk knowingly'}
    if 'load_error' in out:
        return {'memory_limit': out.get('memory_limit'), 'load_error': str(out['load_error'])[:300]}
    raw = out.get('results')
    if not isinstance(raw, list) or len(raw) != len(cases):
        return {'error': 'RESULT_FORGED', 'detail': 'the result file does not hold one result per case'}
    judged = [judge(c, r if isinstance(r, dict) else {}, pure) for c, r in zip(cases, raw)]
    return {'memory_limit': out.get('memory_limit'), 'results': judged}


def describe(case, r):
    """One exact sentence about a failing case, written for the model."""
    call = case['call']
    if r.get('mutated'):
        return f'{call} changed its input. {r.get("fn", "The function")} must not modify its arguments; work on a copy.'
    want = f'raise {case["raises"]}' if 'raises' in case else f'return {case["expect"]}'
    if r.get('raised'):
        return f'{call} raised {r["raised"]} but should {want}.'
    return f'{call} returned {r.get("got")} but should {want}.'


def gate(reply, hole, dep_sources, timeout=10, memory_mb=512):
    """Run G1-G5. Returns (Verdict, extracted_source_or_None). Verdict carries shown/held pass counts when reached."""
    src, v = extract(reply, hole.name)
    if v:
        return v, None
    v = check_static(src, hole)
    if v:
        return v, src
    sources = list(dep_sources) + [src]
    imports = set(hole.imports)
    out = run_cases(sources, hole.examples, hole.pure, timeout, memory_mb, imports)
    if 'error' in out:
        return fail('G4', out['error'], f'Running the examples failed: {out["detail"]}.'), src
    if out.get('load_error'):
        return fail('G4', 'LOAD_ERROR', f'Defining {hole.name} failed: {out["load_error"]}.'), src
    shown = out['results']
    passed = sum(1 for r in shown if r['ok'])
    for case, r in zip(hole.examples, shown):
        if not r['ok']:
            return fail('G4', 'EXAMPLE', describe(case, r), shown_passed=passed, shown_total=len(shown)), src
    if hole.held:
        out = run_cases(sources, hole.held, hole.pure, timeout, memory_mb, imports)
        if 'error' in out:   # the held inputs stay secret even when the run itself fails
            return fail('G5', out['error'], f'A hidden check could not finish ({out["error"]}).',
                        shown_passed=passed, shown_total=len(shown)), src
        held_ok = sum(1 for r in out['results'] if r['ok'])
        if held_ok != len(hole.held):
            return fail('G5', 'HELD', f'All shown examples pass, but {len(hole.held) - held_ok} of {len(hole.held)} hidden '
                        f'checks fail. Re-read the docstring: handle every case it describes, not only the examples.',
                        shown_passed=passed, shown_total=len(shown), held_passed=held_ok, held_total=len(hole.held)), src
    return Verdict(ok=True, stage='PASS', code='PASS', message='all checks pass', shown_passed=passed,
                   shown_total=len(shown), held_passed=len(hole.held), held_total=len(hole.held)), src

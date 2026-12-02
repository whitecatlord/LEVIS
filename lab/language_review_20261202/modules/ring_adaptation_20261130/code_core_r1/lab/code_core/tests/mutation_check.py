"""Tests are not decorative: break the code core on purpose, one protection at a time; the suite must fail each time.

Run from the delivery folder:   python -m lab.code_core.tests.mutation_check
Each mutant is applied to a throwaway copy; the real files are never changed.
Not mutation-tested here, on purpose: removing the memory cap (the test would really allocate 8 GB), and the
print no-op in the child (it sits behind stdout=DEVNULL, so no test can see it; it is belt and braces).
"""
import shutil, subprocess, sys, tempfile
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
DELIVERY = CORE.parents[1]

MUTANTS = [
    ('held checks skipped', 'gate.py', 'if hole.held:', 'if False:'),
    ('purity check off', 'gate.py', "    if out['ok'] and pure:", '    if False:'),
    ('strict types off', 'gate.py', 'if type(a) is not type(b):\n        return False', 'if False:\n        return False'),
    ('import filter off', 'gate.py', "if m.split('.')[0] not in allowed or", "if False and m.split('.')[0] not in allowed or"),
    ('banned names off', 'gate.py', "if isinstance(n, ast.Name) and (n.id in BANNED_NAMES or", "if isinstance(n, ast.Name) and (False or"),
    ('real builtins given to the candidate', 'harness.py', "ns = {'__builtins__': safe,", "ns = {'__builtins__': builtins,"),
    ('duplicates re-run', 'fill.py', 'dup = n in seen', 'dup = False'),
    ('nonce not checked', 'gate.py', "if not isinstance(out, dict) or out.get('nonce') != nonce:", 'if not isinstance(out, dict):'),
    ('feedback message dropped', 'fill.py', "'message': best_v.get('message', '') if best_v else ''}", "'message': ''}"),
    ('library reused without passing the gate', 'fill.py', "if v.ok:\n                origin = hit.get('origin') or {}", "if True:\n                origin = hit.get('origin') or {}"),
    ('fail-open when the cap is missing', 'gate.py', 'and not ALLOW_UNCAPPED:', 'and False:'),
    ('signature not checked', 'gate.py', 'if arg_shape(node.args) != hole.args_shape:', 'if False:'),
    ('held checks not part of the contract identity', 'contract.py', "('name', 'signature', 'doc', 'examples', 'held', 'deps', 'pure', 'imports')", "('name', 'signature', 'doc', 'examples', 'deps', 'pure', 'imports')"),
    ('holdout hash commitment ignored', 'holdout.py', 'if expected_sha and digest != expected_sha.lower():', 'if False:'),
    ('held inputs leak into feedback', 'gate.py', "f'checks fail. Re-read the docstring", "f'checks fail: {hole.held}. Re-read the docstring"),
    ('held cases leak into the prompt', 'prompt.py', 'for c in hole.examples:', 'for c in hole.examples + hole.held:'),
    ('one temperature for every sample', 'fill.py', 'TEMPERATURES = (0.2, 0.6, 0.8)', 'TEMPERATURES = (0.2, 0.2, 0.2)'),
    ('repeat penalty back on for code', 'workers.py', 'repeat_penalty=1.0', 'repeat_penalty=1.05'),
    ('timeout not enforced', 'gate.py', 'code = proc.wait(timeout=timeout)', 'code = proc.wait(timeout=None if timeout < 5 else timeout)'),
    ('dependencies not loaded for checks', 'fill.py', 'dep_sources = [accepted[d.name] for d in deps]', 'dep_sources = []'),
    ('non-Python fenced blocks treated as Python', 'gate.py', 'if tag.strip().lower() in PY_TAGS]', 'if True]'),
    # R1 (2026-11-29 review): one mutant per new protection
    ('F2 expected values sent to the child', 'gate.py', "child_cases = [{'call': c['call']} for c in cases]", 'child_cases = cases'),
    ('F2 parent trusts any returned value', 'gate.py', "out['ok'] = same(got, ast.literal_eval(case['expect']))", "out['ok'] = True"),
    ('F2 private attributes allowed', 'gate.py', "n.attr.startswith('_'))", "n.attr.startswith('__'))"),
    ('F2 modules handed over unfiltered', 'harness.py', 'views[top] = module_view(real_import(top))', 'views[top] = real_import(top)'),
    ('F2 string-to-attribute helpers not withheld', 'harness.py', "WITHHELD = {'operator': {'attrgetter', 'methodcaller'}, 'string': {'Formatter', 'Template'}}", 'WITHHELD = {}'),
    ('F2 result size not capped', 'gate.py', 'if res.stat().st_size > RESULT_CAP:', 'if False:'),
    ('F1 child stdout piped and never drained', 'gate.py', 'stdout=subprocess.DEVNULL,', 'stdout=subprocess.PIPE,'),
    ('F1 child stderr kept whole', 'gate.py', 'tail = (tail + chunk)[-keep:]', 'tail = tail + chunk'),
    ('F5 reference answers stored in the library', 'fill.py', "if self.library and ident.get('kind') == 'reference':", 'if False:'),
    ('F5 old reference entries reused', 'library.py', "if hit and (hit.get('origin') or {}).get('worker_kind') == 'reference':", 'if False:'),
    ('F5 origin hidden in the report', 'run.py', "who = (o.get('worker_kind') or '') + (' (reused from library)' if h['status'] == 'REUSED' else '')", "who = ''"),
    ('F4 holdout always called independent', 'run.py', "title = 'Independent holdout' if ind['ok'] else 'Holdout, NOT independent'", "title = 'Independent holdout'"),
]


def run_suite(root, timeout=120):
    """Exit code of the suite on this copy; a suite that hangs past the timeout counts as failing (mutant caught)."""
    import os
    env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP') if k in os.environ}
    try:
        r = subprocess.run([sys.executable, '-m', 'lab.code_core.tests.test_code_core'], cwd=root, capture_output=True,
                           text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return 'TIMEOUT', ['suite hung']
    return r.returncode, r.stderr.strip().splitlines()[-1:] or ['']


def main():
    caught = 0
    with tempfile.TemporaryDirectory(prefix='code-core-mutants-') as tmp:
        base = Path(tmp) / 'd'
        shutil.copytree(DELIVERY / 'lab', base / 'lab', ignore=shutil.ignore_patterns('__pycache__', 'runs', 'library'))
        code, tail = run_suite(base)
        if code != 0:
            print('UNMUTATED SUITE FAILS, cannot judge mutants:', tail)
            return 1
        for name, f, old, new in MUTANTS:
            target = base / 'lab' / 'code_core' / f
            original = target.read_text(encoding='utf-8')
            if original.count(old) != 1:
                print(f'MUTANT NOT APPLICABLE ({original.count(old)} matches): {name}')
                return 1
            target.write_text(original.replace(old, new), encoding='utf-8')
            try:
                code, tail = run_suite(base)
            finally:
                target.write_text(original, encoding='utf-8')
            ok = code != 0
            caught += ok
            print(f'{"caught " if ok else "MISSED "} {name}')
    print(f'{caught}/{len(MUTANTS)} mutants caught')
    return 0 if caught == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())

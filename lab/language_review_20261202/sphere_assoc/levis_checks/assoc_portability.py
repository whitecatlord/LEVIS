"""Turn the machine, hold LEVIS still: does custody give the same answer in every room it should, and refuse
in the rooms it should refuse? (V1_2, after Codex found that Windows' extra builtin WindowsError broke custody.)

    python levis_checks/assoc_portability.py PACKAGE_DIR [--python OTHER_PYTHON ...]

Each condition runs custody.check() in a fresh interpreter and compares with what it should say. Conditions:
flags (-I, -O, -OO), hash seeds, an ASCII locale, a working directory elsewhere, a package path with a space and
a non-ASCII letter, a builtin the seed rule throws away (as on Windows), and a builtin the seed rule would KEEP
(which must be refused: it changes the library). Other Pythons given with --python are reported, not judged.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROBE = r'''
import builtins, json, sys
sys.path.insert(0, sys.argv[1])
extra = sys.argv[2]
if extra == 'exception':
    builtins.LevisPretendError = type('LevisPretendError', (OSError,), {'__module__': 'builtins'})
elif extra == 'keepable':
    def double_it(x):
        return [v * 2 for v in x] if isinstance(x, list) else x * 2
    double_it.__module__ = 'builtins'
    builtins.double_it = double_it
from assoc import custody
c = custody.check()
print('CHECK ' + json.dumps({'problems': c['problems'], 'notes': c['notes'], 'python': sys.version.split()[0],
                             'flags': [sys.flags.optimize, sys.flags.ignore_environment]}))
'''


def console_safe():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass


def run_probe(python, flags, pkg, extra='none', env=None, cwd=None):
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d) / 'probe.py'
        probe.write_text(PROBE, encoding='utf-8')
        p = subprocess.run([python, *flags, str(probe), str(pkg), extra], capture_output=True, text=True,
                           errors='replace', timeout=600, env=env, cwd=cwd or d)
    line = next((ln for ln in p.stdout.splitlines() if ln.startswith('CHECK ')), None)
    if not line:
        return {'error': (p.stderr.strip() or p.stdout.strip())[-300:]}
    return json.loads(line[6:])


def main():
    console_safe()
    pkg = Path(sys.argv[1]).resolve()
    others = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--python']
    py = sys.executable
    base_env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}
    odd_root = Path(tempfile.mkdtemp()) / 'LEVIS Ã¼ copy'
    shutil.copytree(pkg, odd_root, ignore=shutil.ignore_patterns('__pycache__', 'OUT_*', 'EVIDENCE*'))
    conds = [
        ('isolated (-I)', ['-I'], pkg, 'none', None, None, 'clean'),
        ('optimised (-O)', ['-I', '-O'], pkg, 'none', None, None, 'clean'),
        ('no docstrings (-OO)', ['-I', '-OO'], pkg, 'none', None, None, 'clean'),
        ('hash seed 0', ['-s'], pkg, 'none', dict(base_env, PYTHONHASHSEED='0'), None, 'clean'),
        ('hash seed 4242', ['-s'], pkg, 'none', dict(base_env, PYTHONHASHSEED='4242'), None, 'clean'),
        ('ASCII locale', ['-s'], pkg, 'none', dict(base_env, LC_ALL='C', LANG='C'), None, 'clean'),
        ('run from the root folder', ['-I'], pkg, 'none', None, os.path.abspath(os.sep), 'clean'),
        ('package path with a space and Ã¼', ['-I'], odd_root, 'none', None, None, 'clean'),
        ('a builtin the rule throws away (like WindowsError)', ['-I'], pkg, 'exception', None, None, 'note'),
        ('a builtin the rule would keep', ['-I'], pkg, 'keepable', None, None, 'refuse'),
    ]
    # Windows has this excluded exception alias; its expected note is not a failure.
    frozen = json.loads((pkg / 'A0_CUSTODY.json').read_text(encoding='utf-8'))
    expected_excluded = set()
    if sys.platform == 'win32' and 'builtins.WindowsError' not in frozen['seed_library']['excluded']:
        expected_excluded.add('EXCLUDED_NAME_ONLY_HERE:builtins.WindowsError:EXCEPTION_CLASS')
    results, bad = [], 0
    for name, flags, where, extra, env, cwd, want in conds:
        r = run_probe(py, flags, where, extra, env, cwd)
        if 'error' in r:
            got = 'crash'
        elif r['problems']:
            got = 'refuse'
        elif any(n.startswith('EXCLUDED') for n in r['notes']):
            got = 'note'
        else:
            got = 'clean'
        actual_excluded = {n for n in r.get('notes', []) if n.startswith('EXCLUDED')}
        if want == 'clean':
            ok = 'error' not in r and not r.get('problems') and actual_excluded == expected_excluded
        elif want == 'note':
            ok = ('error' not in r and not r.get('problems') and actual_excluded ==
                  expected_excluded | {'EXCLUDED_NAME_ONLY_HERE:builtins.LevisPretendError:EXCEPTION_CLASS'})
        else:
            ok = got == want
        bad += not ok
        results.append({'condition': name, 'want': want, 'got': got, 'ok': ok, 'detail': r})
        print(f"{'HOLDS' if ok else 'BREAK':<6} {name:<52} want {want:<7} got {got:<7} "
              f"{(r.get('problems') or r.get('notes') or r.get('error') or '')!s:.160}", flush=True)
    for other in others:
        r = run_probe(other, ['-I'], pkg)
        results.append({'condition': f'other python {other}', 'want': 'reported', 'detail': r})
        print(f"REPORT other python {other}: {json.dumps(r)[:400]}", flush=True)
    shutil.rmtree(odd_root.parent, ignore_errors=True)
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else None
    if out:
        out.write_text(json.dumps(results, indent=1) + '\n', encoding='utf-8')
    print(f'{len(conds) - bad}/{len(conds)} conditions as they should be')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()

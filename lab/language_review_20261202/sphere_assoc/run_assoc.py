"""Run sphere v1.2 with the associative layer on public repair tasks.

    python -I run_assoc.py OUT_DIR [--project DIR] [--learn LOG.jsonl] TASK.txt [TASK.txt ...]

Per task: <task>_assoc.json (sphere verdict, and the association result when the sphere said NONE),
<task>_rankNN.py for up to 25 groups, and SUMMARY.json last. --learn appends confirmed and unconfirmed
spheres to an append-only, hash-chained log; without an answerer nothing becomes CONFIRMED.
Refuses an OUT_DIR that already exists. No model, no network. Authority effect: NONE.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assoc import engine, library  # noqa: E402
from sphere import tasks  # noqa: E402


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('tasks', nargs='+')
    ap.add_argument('--project')
    ap.add_argument('--learn')
    ap.add_argument('--time-budget', type=float, default=240.0)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    seed, _ = library.build_seed()
    lib = library.Library(seed, log_path=a.learn)
    code = {str(p.relative_to(HERE)): sha(p) for p in sorted(list((HERE / 'sphere').glob('*.py')) +
                                                             list((HERE / 'assoc').glob('*.py')))}
    from assoc import custody
    summary = {'files_sha256': code, 'model_used': False, 'authority_effect': 'NONE',
               'python': sys.version.split()[0], 'custody': custody.verify(lib) or 'clean',
               'library_state': lib.state(), 'tasks': []}
    failed = 0
    for tp in a.tasks:
        t0 = time.monotonic()
        stem = Path(tp).stem
        try:
            task = tasks.load(tp, a.project)
            res = engine.associate(task, lib, learn=bool(a.learn), time_budget=a.time_budget)
        except Exception as e:
            res = {'task': stem, 'function': None, 'verdict': 'REFUSED', 'status': 'FLOATING',
                   'refusal': str(e) if isinstance(e, tasks.TaskError) else f'CRASHED_{type(e).__name__}',
                   'groups': [], 'behavior_groups': 0}
            failed += 1
        res['input_sha256'] = sha(tp) if Path(tp).exists() else None
        (out / f'{stem}_assoc.json').write_text(json.dumps(res, indent=1, default=repr) + '\n', encoding='utf-8')
        for g in res.get('groups', [])[:25]:
            (out / f"{stem}_rank{g['rank']:02d}.py").write_text(g['rep_source'], encoding='utf-8')
        row = {'task': stem, 'verdict': res['verdict'], 'base_verdict': res.get('base_verdict', res['verdict']),
               'association': (res.get('association') or {}).get('state'), 'basis': res.get('basis', 'SPHERE'),
               'groups': res.get('behavior_groups'), 'seconds': round(time.monotonic() - t0, 1),
               'learning': (res.get('learning') or {}).get('status'),
               'coincidence': (res.get('coincidence') or {}).get('state'),
               'p': (res.get('coincidence') or {}).get('p'), 'claim': res.get('claim'),
               'refusal': res.get('refusal')}
        summary['tasks'].append(row)
        print(json.dumps(row, default=repr), flush=True)
    summary['refused'] = failed
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=1, default=repr) + '\n', encoding='utf-8')
    return 3 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

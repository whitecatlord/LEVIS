"""Run the sphere repairer on public repair tasks.

    python -I run_sphere.py OUT_DIR [--project DIR] TASK.txt [TASK.txt ...]

Writes, per task: <task>_sphere.json (verdict, five-state status, behaviour
groups, questions, search log) and <task>_rankNN.py for up to 25 behaviour groups'
representative, smallest edit first. A SINGLE verdict also writes <task>.py.
Writes SUMMARY.json last. Refuses an OUT_DIR that already exists, so every run
is kept as it was.

No model, no network, standard library only. Authority effect: NONE.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sphere import repair, tasks  # noqa: E402


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('tasks', nargs='+')
    ap.add_argument('--project')
    ap.add_argument('--time-budget', type=float, default=240.0)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    code = {p.name: sha(p) for p in sorted((HERE / 'sphere').glob('*.py'))}
    summary = {'repairer_files_sha256': code, 'model_used': False, 'authority_effect': 'NONE', 'tasks': []}
    failed = 0
    for tp in a.tasks:
        t0 = time.monotonic()
        stem = Path(tp).stem
        try:
            task = tasks.load(tp, a.project)
        except Exception as e:
            # one bad task file must not cost the others their results
            code_ = str(e) if isinstance(e, tasks.TaskError) else f'TASK_UNREADABLE_{type(e).__name__.upper()}'
            res = {'task': stem, 'function': None, 'verdict': 'REFUSED', 'status': 'FLOATING', 'refusal': code_,
                   'survivors': 0, 'behavior_groups': 0, 'groups': [], 'questions': [],
                   'search': {'candidates_run': 0}, 'model_used': False, 'authority_effect': 'NONE'}
        else:
            try:
                res = repair.repair(task, time_budget=a.time_budget)
            except Exception as e:
                res = {'task': stem, 'function': task['name'], 'verdict': 'REFUSED', 'status': 'FLOATING',
                       'refusal': 'REPAIRER_CRASHED', 'refusal_detail': [type(e).__name__, str(e)[:300]],
                       'survivors': 0, 'behavior_groups': 0, 'groups': [], 'questions': [],
                       'search': {'candidates_run': 0}, 'model_used': False, 'authority_effect': 'NONE'}
        if res['verdict'] == 'REFUSED':
            failed += 1
        res['input_sha256'] = sha(tp) if Path(tp).exists() else None
        (out / f'{stem}_sphere.json').write_text(json.dumps(res, indent=1, default=repr) + '\n', encoding='utf-8')
        for g in res['groups'][:25]:
            (out / f"{stem}_rank{g['rank']:02d}.py").write_text(g['rep_source'], encoding='utf-8')
        if res['verdict'] == 'SINGLE':
            (out / f'{stem}.py').write_text(res['groups'][0]['rep_source'], encoding='utf-8')
        row = {'task': stem, 'function': res['function'], 'verdict': res['verdict'], 'status': res['status'],
               'survivors': res['survivors'], 'groups': res['behavior_groups'],
               'candidates_run': res['search']['candidates_run'], 'seconds': round(time.monotonic() - t0, 1),
               'questions': len(res['questions'])}
        if res.get('refusal'):
            row['refusal'] = res['refusal']
        summary['tasks'].append(row)
        print(json.dumps(row))
    summary['refused'] = failed
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8')
    return 3 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

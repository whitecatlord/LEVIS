"""Experiment arms on one machine: same program, same worker, different settings, cold library each time (LAB).

Arms are written KxR: K samples per round, R rounds. Defaults:
  1x1  one attempt per hole                        (one-shot baseline inside the code core)
  3x1  three samples, no feedback                  (what sampling alone buys)
  3x2  three samples + one exact-feedback round    (what external evidence adds)
Run it once per model pin to compare checkpoints or quantizations under the same budget. Every arm starts from an
empty library so no arm can reuse another's answers. The headline number is the INDEPENDENT holdout per arm,
plus model seconds per holdout case passed. Without a holdout the table says NOT EVALUATED.

usage: python -m lab.code_core.bench --spec <program.json> --runtime <LEVIS_RUNTIME dir> [--pin p1 --pin p2]
                                     [--arms 1x1,3x1,3x2] --holdout <file> [--holdout-sha <hex>]
       python -m lab.code_core.bench --spec <program.json> --worker reference --holdout <file>   (dry run)
"""
import argparse, json, sys, time
from pathlib import Path

from . import gate as gate_mod
from .contract import Program
from .run import ROOT, grade, run_program
from .workers import LevisRuntimeWorker, ReferenceWorker


def parse_arms(text):
    arms = []
    for part in text.split(','):
        k, r = part.lower().split('x')
        arms.append((int(k), int(r)))
    return arms


def bench(program, make_worker, labels, arms, out_root, holdout=None, holdout_sha=None, max_seconds=1800, seed=7):
    rows = []
    for label in labels:
        for k, r in arms:
            out = Path(out_root) / f'{label}_{k}x{r}'
            worker = make_worker(label, out)
            rep = run_program(program, worker, out, None, k, r, max_seconds, seed, verbose=True)
            h = grade(program, rep, out, holdout, holdout_sha) if holdout else None
            model_secs = sum(sum(s.get('seconds') or 0 for s in o.get('trail') or []) for o in rep['holes'])
            rows.append({'model': label, 'arm': f'{k}x{r}', 'holes_done': rep['holes_done'], 'holes_total': rep['holes_total'],
                         'complete': rep['complete'], 'calls': rep['model_calls'], 'tokens': rep['tokens_generated'],
                         'wall_seconds': rep['seconds'], 'model_seconds': round(model_secs, 1),
                         'accepted_in_round': rep['accepted_in_round'],
                         'holdout_passed': h['passed'] if h else None, 'holdout_cases': h['cases'] if h else None,
                         'model_seconds_per_holdout_pass': round(model_secs / h['passed'], 1) if h and h['passed'] else None,
                         'peak_rss_mb': rep['machine'].get('peak_rss_mb_this_process'), 'run_dir': str(out)})
    return rows


def table(rows):
    lines = ['| Model | Arm | Holes | Calls | Model s | Holdout | Model s per holdout pass |', '|---|---|---|---|---|---|---|']
    for r in rows:
        ho = f'{r["holdout_passed"]}/{r["holdout_cases"]}' if r['holdout_cases'] else 'NOT EVALUATED'
        lines.append(f'| {r["model"]} | {r["arm"]} | {r["holes_done"]}/{r["holes_total"]} | {r["calls"]} | '
                     f'{r["model_seconds"]} | {ho} | {r["model_seconds_per_holdout_pass"]} |')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', required=True)
    ap.add_argument('--worker', choices=('levis', 'reference'), default='levis')
    ap.add_argument('--runtime')
    ap.add_argument('--pin', action='append', help='model pin; repeat to compare models (default: the runtime pin)')
    ap.add_argument('--reference', default=str(Path(__file__).resolve().parent / 'specs' / 'reference_2048.py'))
    ap.add_argument('--arms', default='1x1,3x1,3x2')
    ap.add_argument('--holdout')
    ap.add_argument('--holdout-sha')
    ap.add_argument('--out')
    ap.add_argument('--max-minutes', type=float, default=30)
    ap.add_argument('--allow-uncapped', action='store_true')
    a = ap.parse_args(argv)
    gate_mod.ALLOW_UNCAPPED = a.allow_uncapped
    program = Program.load(a.spec)
    out_root = Path(a.out or ROOT / 'runs' / f'bench_{program.name}_{time.strftime("%Y%m%d_%H%M%S")}')
    if a.worker == 'reference':
        labels, make = ['reference'], lambda label, out: ReferenceWorker(a.reference)
    else:
        if not a.runtime:
            ap.error('--runtime is required for --worker levis')
        pins = a.pin or [None]
        labels = [Path(p).stem if p else 'pinned' for p in pins]
        by_label = dict(zip(labels, pins))
        make = lambda label, out: LevisRuntimeWorker(a.runtime, by_label[label], ledger=Path(out) / 'MODEL_CALLS.jsonl')
    rows = bench(program, make, labels, parse_arms(a.arms), out_root, a.holdout, a.holdout_sha, a.max_minutes * 60)
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / 'BENCH.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    (out_root / 'BENCH.md').write_text(table(rows), encoding='utf-8')
    print(table(rows))
    print('bench:', out_root / 'BENCH.md')
    return 0


if __name__ == '__main__':
    sys.exit(main())

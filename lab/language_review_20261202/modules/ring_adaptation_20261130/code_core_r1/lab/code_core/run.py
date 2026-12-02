"""Fill every hole of a program, assemble the module, re-check everything together, write a report (LAB).

usage:
  python -m lab.code_core.run --spec lab/code_core/specs/game2048.json --worker reference --no-library
  python -m lab.code_core.run --spec lab/code_core/specs/game2048.json --worker levis --runtime ..\\LEVIS_RUNTIME_2026-11-29_R1

Outputs in --out (default runs/<program>_<time>): REPORT.json, REPORT.md, <program>.py, LEDGER.jsonl and, per
hole, every prompt and reply. The library (default library/VERIFIED.jsonl) is shared across runs.
Authority NONE: the assembled module is a candidate. Nothing is merged, promoted or sealed by this tool.
"""
import argparse, json, py_compile, sys, time
from pathlib import Path

from . import gate as gate_mod
from .contract import Program, sha
from .fill import Filler
from .gate import run_cases
from .holdout import evaluate as evaluate_holdout
from .machine import manifest
from .ledger import Ledger
from .library import Library
from .workers import CODE_OPTIONS, LevisRuntimeWorker, ReferenceWorker, identity_sha

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def unresolved_stub(hole):
    return f'{hole.signature}\n    raise NotImplementedError("UNRESOLVED hole: {hole.name}")\n'


def assemble(program, filled):
    parts = [program.prelude.rstrip() + '\n'] if program.prelude.strip() else []
    for h in program.holes:
        parts.append(filled.get(h.name) or unresolved_stub(h))
    if program.glue.strip():
        parts.append(program.glue.rstrip() + '\n')
    return '\n\n'.join(p.rstrip() + '\n' for p in parts)


def integration_check(program, filled, timeout=20):
    """Every accepted hole's shown AND held cases, run again with ALL accepted functions loaded together."""
    sources = [filled[h.name] for h in program.holes if filled.get(h.name)]
    imports = set().union(*[set(h.imports) for h in program.holes]) if program.holes else set()
    out = {}
    for h in program.holes:
        if not filled.get(h.name):
            continue
        res = run_cases(sources, h.examples + h.held, h.pure, timeout, 512, imports)
        if 'error' in res or res.get('load_error'):
            out[h.name] = {'ok': False, 'error': res.get('error') or res.get('load_error')}
        else:
            n = sum(1 for r in res['results'] if r['ok'])
            out[h.name] = {'ok': n == len(res['results']), 'passed': n, 'total': len(res['results'])}
    return out


def run_program(program, worker, out_dir, library_path, k=3, rounds=2, max_seconds=1800, seed=7, verbose=True):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(out_dir / 'LEDGER.jsonl')
    library = Library(library_path) if library_path else None
    if hasattr(worker, 'prepare'):
        worker.prepare()
    ledger.add('RUN_START', {'program': program.name, 'program_sha': program.sha, 'worker': getattr(worker, 'identity', None),
                             'worker_sha': identity_sha(worker), 'k': k, 'rounds': rounds, 'options': CODE_OPTIONS})
    filler = Filler(worker, library, ledger, out_dir, k=k, rounds=rounds, max_seconds=max_seconds, seed=seed)
    filled, outcomes, t0 = {}, [], time.time()
    for hole in program.holes:
        blocked = [d for d in hole.deps if not filled.get(d)]
        if blocked:
            o = {'status': 'BLOCKED', 'hole': hole.name, 'blocked_by': blocked, 'calls': 0, 'seconds': 0, 'tokens': 0}
            ledger.add('BLOCKED', o)
        else:
            if verbose:
                print(f'hole {hole.name} ...', flush=True)
            o = filler.fill(program, hole, filled)
            if o.ok:
                filled[hole.name] = o['source']
        outcomes.append(dict(o))
        if verbose:
            print(f'  {o["status"]:<10} calls={o["calls"]} seconds={o["seconds"]}', flush=True)
    module = assemble(program, filled)
    mod_path = out_dir / f'{program.name}.py'
    mod_path.write_text(module, encoding='utf-8')
    try:
        py_compile.compile(str(mod_path), doraise=True, cfile=str(out_dir / '__compiled_check.pyc'))
        compiles = True
    except py_compile.PyCompileError as e:
        compiles = str(e)[:300]
    (out_dir / '__compiled_check.pyc').unlink(missing_ok=True)
    integ = integration_check(program, filled)
    done = sum(1 for o in outcomes if o['status'] in ('ACCEPTED', 'REUSED'))
    report = {'schema': 'LEVIS_CODE_CORE_REPORT_1', 'authority': 'NONE', 'program': program.name,
              'program_sha': program.sha, 'worker': getattr(worker, 'identity', None), 'worker_sha': identity_sha(worker),
              'settings': {'k': k, 'rounds': rounds, 'max_seconds_per_hole': max_seconds, 'seed': seed, 'options': CODE_OPTIONS,
                           'library': str(library_path) if library_path else None, 'allow_uncapped': gate_mod.ALLOW_UNCAPPED},
              'machine': manifest(),
              'grading_note': 'held checks were used to SELECT candidates; they are not an independent grade. '
                              'See holdout for the independent grade, or NOT_EVALUATED.',
              'holdout': 'NOT_EVALUATED',
              'accepted_in_round': {str(r): sum(1 for o in outcomes if o['status'] == 'ACCEPTED'
                                                and o['trail'] and o['trail'][-1]['round'] == r) for r in range(rounds)},
              'holes_total': len(program.holes), 'holes_done': done,
              'model_calls': sum(o['calls'] for o in outcomes), 'tokens_generated': sum(o.get('tokens', 0) for o in outcomes),
              'seconds': round(time.time() - t0, 1), 'module': mod_path.name, 'module_sha256': sha(module),
              'module_compiles': compiles, 'integration': integ,
              'integration_ok': bool(integ) and all(v['ok'] for v in integ.values()),
              'complete': done == len(program.holes) and compiles is True and all(v['ok'] for v in integ.values()),
              'holes': [{k2: o.get(k2) for k2 in ('hole', 'status', 'calls', 'seconds', 'tokens', 'why', 'blocked_by', 'last_failure', 'trail', 'origin')}
                        for o in outcomes]}
    write_report(out_dir, report)
    ledger.add('RUN_END', {k2: report[k2] for k2 in ('holes_total', 'holes_done', 'model_calls', 'module_sha256', 'complete')})
    report['_filled'] = filled
    return report


def write_report(out_dir, report):
    clean = {k: v for k, v in report.items() if not k.startswith('_')}
    (Path(out_dir) / 'REPORT.json').write_text(json.dumps(clean, indent=2), encoding='utf-8')
    (Path(out_dir) / 'REPORT.md').write_text(markdown(clean), encoding='utf-8')


def grade(program, report, out_dir, holdout_path, holdout_sha=None):
    """The independent grade. Called only after run_program has returned: the loop never sees the holdout."""
    report['holdout'] = evaluate_holdout(program, report['_filled'], holdout_path, holdout_sha)
    write_report(out_dir, report)
    return report['holdout']


def markdown(r):
    lines = [f'# Code core run: {r["program"]}', '',
             f'**{r["holes_done"]}/{r["holes_total"]} holes filled**, {r["model_calls"]} model calls, {r["seconds"]} s. '
             f'Complete: **{r["complete"]}**. Authority: NONE (candidate only).', '',
             '| Hole | Status | Written by | Calls | Seconds | Last failure |', '|---|---|---|---|---|---|']
    for h in r['holes']:
        lf = (h.get('last_failure') or {}).get('message', '') if h['status'] == 'UNRESOLVED' else ''
        o = h.get('origin') or {}
        who = (o.get('worker_kind') or '') + (' (reused from library)' if h['status'] == 'REUSED' else '')
        lines.append(f'| {h["hole"]} | {h["status"]} | {who} | {h["calls"]} | {h["seconds"]} | {lf.replace("|", "/")[:140]} |')
    kinds = sorted({(h.get('origin') or {}).get('worker_kind') or 'UNKNOWN' for h in r['holes'] if h['status'] in ('ACCEPTED', 'REUSED')})
    if kinds and kinds != [str((r.get('worker') or {}).get('kind'))]:
        lines += ['', f'**Not all filled holes were written by this run\'s worker** ({(r.get("worker") or {}).get("kind")}): {", ".join(kinds)}.']
    lines += ['', f'Module: `{r["module"]}` (sha256 {r["module_sha256"][:16]}...), compiles: {r["module_compiles"]}',
              f'Integration re-check with all functions loaded together: {"PASS" if r["integration_ok"] else "NOT PASSED"}',
              f'Accepted per round (0 = first try, later = after exact feedback): {r.get("accepted_in_round")}']
    h = r.get('holdout')
    if isinstance(h, dict):
        ind = h.get('independent') or {'ok': False, 'reasons': ['no independence record']}
        title = 'Independent holdout' if ind['ok'] else 'Holdout, NOT independent'
        why = '' if ind['ok'] else ' because ' + '; '.join(ind['reasons'])
        lines.append(f'**{title}: {h.get("passed")}/{h.get("cases")} passed**{why} '
                     f'(file sha256 {h["holdout_file_sha256"][:16]}..., declared author: {h.get("author")})')
    else:
        lines.append('Independent holdout: NOT EVALUATED. Held checks chose the candidates, so they are not a grade.')
    m = r.get('machine') or {}
    lines.append(f'Machine: {m.get("os")}, {m.get("cpu_count")} logical CPUs, RAM {m.get("ram")}, '
                 f'peak memory of this process {m.get("peak_rss_mb_this_process")} MB')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--spec', required=True)
    ap.add_argument('--worker', choices=('levis', 'reference'), default='levis')
    ap.add_argument('--runtime', help='LEVIS_RUNTIME folder holding lab/model_runtime and app/runtime/LEVIS_MODEL_PIN.json')
    ap.add_argument('--pin', help='model pin (default: <runtime>/app/runtime/LEVIS_MODEL_PIN.json)')
    ap.add_argument('--reference', default=str(HERE / 'specs' / 'reference_2048.py'))
    ap.add_argument('--out')
    ap.add_argument('--library', default=str(ROOT / 'library' / 'VERIFIED.jsonl'))
    ap.add_argument('--no-library', action='store_true', help='cold run: no reuse, no style examples, nothing saved')
    ap.add_argument('--k', type=int, default=3, help='samples per round (default 3)')
    ap.add_argument('--rounds', type=int, default=2, help='rounds per hole: first try + repairs (default 2)')
    ap.add_argument('--max-minutes', type=float, default=30, help='time budget per hole (default 30)')
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--holdout', help='independent holdout file, graded only after the run (see holdout.py)')
    ap.add_argument('--holdout-sha', help='SHA-256 of the holdout file committed before the run')
    ap.add_argument('--allow-uncapped', action='store_true',
                    help='accept test runs even if the memory cap cannot be set (recorded in the report)')
    a = ap.parse_args(argv)
    gate_mod.ALLOW_UNCAPPED = a.allow_uncapped
    program = Program.load(a.spec)
    out = a.out or str(ROOT / 'runs' / f'{program.name}_{a.worker}_{time.strftime("%Y%m%d_%H%M%S")}')
    if a.worker == 'reference':
        worker = ReferenceWorker(a.reference)
    else:
        if not a.runtime:
            ap.error('--runtime is required for --worker levis')
        worker = LevisRuntimeWorker(a.runtime, a.pin, ledger=Path(out) / 'MODEL_CALLS.jsonl')
    rep = run_program(program, worker, out, None if a.no_library else a.library, a.k, a.rounds, a.max_minutes * 60, a.seed)
    if a.holdout:
        grade(program, rep, out, a.holdout, a.holdout_sha)
    print(markdown({k: v for k, v in rep.items() if not k.startswith('_')}))
    print('report:', Path(out) / 'REPORT.md')
    return 0 if rep['complete'] else 2


if __name__ == '__main__':
    sys.exit(main())

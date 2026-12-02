"""Independent holdout: the final grade, run only AFTER a run has finished (LAB, authority NONE).

Why this is separate from the held checks: the loop uses its held checks to decide which candidate it keeps, so
passing them is selection, not evidence. A holdout is written by someone other than the author of the contracts,
is never read while holes are being filled, and its file hash can be committed in advance (--sha) so nobody can
change it after seeing the results. Once its results have been read by anyone, it is no longer cold: the report
says so.

Holdout file:
  {"schema": "LEVIS_CODE_CORE_HOLDOUT_1", "program": "game2048", "author": "who wrote these and from what",
   "cases": [{"call": "run_replay([[2,2,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]], 'LR')", "expect": "(...)"}, ...]}

usage: python -m lab.code_core.holdout --run runs/<run dir> --spec <program.json> --holdout <file> [--sha <hex>]
"""
import argparse, json, sys
from pathlib import Path

from .contract import ContractError, Program, parse_call, sha
from .gate import run_cases

SCHEMA = 'LEVIS_CODE_CORE_HOLDOUT_1'


def load(path, program, expected_sha=None):
    raw = Path(path).read_bytes()
    digest = sha(raw)
    if expected_sha and digest != expected_sha.lower():
        raise ContractError(f'HOLDOUT_HASH_MISMATCH: file {digest} != committed {expected_sha}')
    d = json.loads(raw.decode('utf-8'))
    if d.get('schema') != SCHEMA or d.get('program') != program.name:
        raise ContractError('HOLDOUT_WRONG_SCHEMA_OR_PROGRAM')
    known = set(program.by_name)
    for case in d['cases']:
        parse_call(case['call'], known)
        if ('expect' in case) == ('raises' in case):
            raise ContractError(f'HOLDOUT_CASE_NEEDS_EXPECT_OR_RAISES:{case}')
    return d, digest


def independence(holdout_author, program_author, committed):
    """Whether a report may call this holdout independent. All three must hold; otherwise it says which one failed.
    Author ids are DECLARED in the files, so this catches honest mislabelling, not a lying author."""
    reasons = []
    if not committed:
        reasons.append('its hash was not committed before the run (--holdout-sha)')
    if not holdout_author:
        reasons.append('it declares no author_id')
    elif holdout_author == program_author:
        reasons.append(f'its declared author ({holdout_author}) also wrote the contracts')
    return {'ok': not reasons, 'reasons': reasons}


def evaluate(program, filled, holdout_path, expected_sha=None, timeout=60):
    """filled: {hole name: accepted source}. Unfilled holes fail every case that calls them."""
    d, digest = load(holdout_path, program, expected_sha)
    sources = [filled[h.name] for h in program.holes if filled.get(h.name)]
    imports = set().union(*[set(h.imports) for h in program.holes]) if program.holes else set()
    res = run_cases(sources, d['cases'], False, timeout, 512, imports)
    base = {'holdout_file_sha256': digest, 'committed_sha_checked': bool(expected_sha), 'author': d.get('author'),
            'author_id': d.get('author_id'), 'program_author_id': program.raw.get('author_id'),
            'independent': independence(d.get('author_id'), program.raw.get('author_id'), bool(expected_sha)),
            'cases': len(d['cases']), 'exposure': 'results of this holdout are now visible in this report; it is no longer cold'}
    if 'error' in res or res.get('load_error'):
        return {**base, 'passed': 0, 'error': res.get('error') or res.get('load_error'), 'detail': res.get('detail')}
    passed = sum(1 for r in res['results'] if r['ok'])
    fails = [{'call': c['call'], 'want': c.get('expect', 'raises ' + str(c.get('raises'))),
              'got': r.get('got') or r.get('raised')} for c, r in zip(d['cases'], res['results']) if not r['ok']]
    return {**base, 'passed': passed, 'failures': fails[:50]}


def filled_from_run(program, run_dir):
    """Recover accepted sources from a finished run's ledger (ACCEPTED/REUSED events carry the source hash; the
    sources themselves are taken from the assembled module and checked against those hashes)."""
    import ast
    run_dir = Path(run_dir)
    report = json.loads((run_dir / 'REPORT.json').read_text(encoding='utf-8'))
    module = (run_dir / report['module']).read_text(encoding='utf-8')
    if sha(module) != report['module_sha256']:
        raise ContractError('MODULE_CHANGED_SINCE_RUN')
    done = {h['hole'] for h in report['holes'] if h['status'] in ('ACCEPTED', 'REUSED')}
    out = {}
    for node in ast.parse(module).body:
        if isinstance(node, ast.FunctionDef) and node.name in done:
            out[node.name] = ast.get_source_segment(module, node) + '\n'
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--spec', required=True)
    ap.add_argument('--holdout', required=True)
    ap.add_argument('--sha', help='SHA-256 committed for the holdout file before the run')
    a = ap.parse_args(argv)
    program = Program.load(a.spec)
    result = evaluate(program, filled_from_run(program, a.run), a.holdout, a.sha)
    out = Path(a.run) / 'HOLDOUT_RESULT.json'
    out.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(f'holdout: {result["passed"]}/{result["cases"]} passed  ({out})')
    return 0 if result['passed'] == result['cases'] else 2


if __name__ == '__main__':
    sys.exit(main())

"""Where association sits in LEVIS: after the sphere, only when the sphere's own numbers cannot close.

  1 sphere v1.2 repairs from the function's own numbers (unchanged, byte-identical to v1.2).
  2 Only if its verdict is NONE: whole-function association (transfer.py).
  3 Only if that finds nothing: association at every site inside the function (sites.py), the same
    recursive-sphere move one level down.
  4 Learning: a SINGLE that an answerer confirmed on fresh inputs joins the library as CONFIRMED. Anything
    else that is SINGLE joins as UNCONFIRMED: kept, never searched by default. Nothing joins from
    AMBIGUOUS, INCOMPLETE or NONE. A library entry can never confirm another library entry.

Any other sphere verdict (SINGLE, AMBIGUOUS, NO_EVIDENCE, REFUSED ...) is returned untouched: association
cannot overrule the numbers, only speak where they are silent.
"""
import ast
import hashlib
import json

from sphere import repair, run

from . import coincidence, custody, plaindata, sites, transfer


def _expected(truth):
    kind, val = truth
    if kind == 'ok':
        return {'value': ast.literal_eval(val)}
    if kind == 'err':
        return {'error': val}
    return None


def _confirmation(res):
    """The answerer's own words, line by line, so learn() can re-run them instead of trusting a count."""
    ans = res.get('answerer') or {}
    conf = res.get('confirmed') or []
    if ans.get('state') != 'OK' or not conf:
        return None
    lines = [{'input': list(c['input']), 'expected': _expected(c['oracle'])} for c in conf]
    return {'by': 'ANSWERER', 'transcript': [x for x in lines if x['expected'] is not None]}


def _sphere_fits(task, seconds):
    r = repair.repair(task, time_budget=seconds)
    if r['verdict'] in ('SINGLE', 'AMBIGUOUS'):
        return True
    return None if r['verdict'] == 'INCOMPLETE' else False


def _learn(lib, task, res, stage):
    if res['verdict'] != 'SINGLE' or not res['groups']:
        return {'learned': False, 'why': f"verdict {res['verdict']}"}
    src = res['groups'][0]['rep_source']
    prov = {'task': task.get('id'), 'stage': stage, 'function': task['name'],
            'example_inputs': [list(ex['args']) for ex in task['examples']],
            'examples_sha256': hashlib.sha256(json.dumps(task['examples'], sort_keys=True, default=repr)
                                              .encode()).hexdigest(),
            'rep_sha256': res['groups'][0]['rep_sha256']}
    out = lib.learn(task['name'], src, len(task['examples'][0]['args']), prov, _confirmation(res))
    return {'learned': 'admitted' in out, **out}


import builtins as _builtins

_BUILTIN_NAMES = frozenset(n for n in dir(_builtins) if not n.startswith('_'))


def _guarded(oracle):
    """An answerer is a participant, not the operator. If it raises SystemExit or anything else that is not an
    ordinary exception, that is an answerer failure (the sphere sets it aside), not the end of the run. The
    operator's own Ctrl-C still stops everything (stupid attack Z22)."""
    if oracle is None:
        return None

    def ask(args):
        try:
            return oracle(args)
        except (KeyboardInterrupt, Exception):
            raise
        except BaseException as e:
            raise RuntimeError(f'answerer raised {type(e).__name__}') from None
    return ask


STRICT_GROUPS = 25        # sphere groups re-checked strictly (the runner writes out the first 25)


def _loads(task):
    """Sphere v1.2 runs a task file's top level once when it loads it. A top-level loop that never ends raises
    the sphere's StepLimit there, outside every guard, and StepLimit is not an ordinary exception, so it ends the
    whole run (Codex C5). Load it once here under the sphere's own floor limit (MAX_TICKS, the limit the sphere
    itself applies when it loads a task) and refuse by name. Unsafe or broken sources are left for the sphere
    to refuse with its own reasons."""
    if not isinstance(task.get('source'), str) or run.capability_problems(task['source']):
        return True
    try:
        with run.limits(run.MAX_TICKS):
            run.call_limited(lambda: run.define(task['source'], task['name'], task.get('globals')), [])
    except run.StepLimit:
        return False
    except Exception:
        return True
    return True


def _strict(task, res):
    """The frozen sphere compares answers the way JSON does: True passes where 1 is expected, 4.0 where 4 is
    (Codex C4). This layer is strict. Beside the verdict, never instead of it."""
    rows = []
    for g in res.get('groups', [])[:STRICT_GROUPS]:
        try:
            fn = run.define(g['rep_source'], task['name'], task.get('globals'))
            loose = [i for i, ex in enumerate(task['examples']) if not transfer.passes(fn, ex)]
        except (Exception, run.StepLimit) as e:
            loose = [f'does not define: {type(e).__name__}']
        rows.append({'rank': g.get('rank'), 'passes_strictly': not loose, 'examples_passed_only_loosely': loose[:10]})
    if not rows:
        return None
    n = sum(r['passes_strictly'] for r in rows)
    state = ('EVERY_GROUP_PASSES_STRICTLY' if n == len(rows) else 'NO_GROUP_PASSES_STRICTLY' if n == 0
             else 'SOME_GROUPS_PASS_ONLY_LOOSELY')
    return {'state': state, 'groups_checked': len(rows), 'groups': rows,
            'note': 'Strict: True is not 1 and 4.0 is not 4, as in the search. Never changes the verdict.'}


def _refused(task, lib, refusal, detail):
    """A refusal that touches nothing in the task but its id and name, safely printed."""
    tid = task.get('id') if isinstance(task, dict) else None
    name = task.get('name') if isinstance(task, dict) else None
    return {'task': tid if type(tid) in (str, int, type(None)) else repr(tid)[:200],
            'function': (name if type(name) is str else repr(name))[:200], 'verdict': 'REFUSED',
            'status': 'FLOATING', 'refusal': refusal, 'refusal_detail': detail,
            'groups': [], 'behavior_groups': 0, 'basis': 'ASSOCIATION', 'library_state': lib.state()}


def _door(task, lib):
    """Refusal at the front door, or None. Plain data first, then the name, then whether the file loads."""
    bad = plaindata.problems(task)
    refusal = 'EXAMPLES_ARE_NOT_PLAIN_DATA'
    name = task.get('name') if isinstance(task, dict) else None
    if not bad and type(name) is not str:
        refusal = 'TASK_NAME_IS_NOT_TEXT'
        bad = [f'the function name is a {type(name).__name__}; only a plain str can be checked against builtins']
    if not bad and name in _BUILTIN_NAMES:
        refusal = 'TASK_NAME_SHADOWS_A_PYTHON_BUILTIN'
        bad = [f"inside a function named {name}, every call to {name} calls itself; the sphere "
               f"(v1.2) recurses through it and can exhaust memory. Rename the function."]
    if not bad and not _loads(task):
        refusal = 'TASK_SOURCE_DOES_NOT_FINISH_LOADING'
        bad = [f'the top level of the task source runs past {run.MAX_TICKS:,} steps before the function exists; '
               'the sphere (v1.2) would stop the whole run there']
    return _refused(task, lib, refusal, bad) if bad else None


def associate(task, lib, oracle=None, learn=False, time_budget=240.0, assoc_budget=transfer.BUDGET,
              assoc_seconds=transfer.DEADLINE_S, check_custody=True, custody_path=None):
    notes = None
    if check_custody:
        c = custody.check(lib, custody_path)
        notes = c['notes']
        if c['problems']:
            out = _refused(task, lib, 'LIBRARY_OR_BASIS_NOT_IN_CUSTODY', c['problems'])
            out['custody_notes'] = notes
            return out
    out = _door(task, lib)
    if out is None:
        try:
            out = _associate(task, lib, _guarded(oracle), learn, time_budget, assoc_budget, assoc_seconds)
        except run.StepLimit:
            out = _refused(task, lib, 'STEP_LIMIT_OUTSIDE_A_CANDIDATE',
                           ['the sphere (v1.2) raised its step limit outside the guards around candidates'])
    if notes is not None:
        out['custody_notes'] = notes
    return out


def _associate(task, lib, oracle, learn, time_budget, assoc_budget, assoc_seconds):
    base = repair.repair(task, oracle=oracle, time_budget=time_budget)
    if base['verdict'] != 'NONE':
        base['association'] = {'state': 'NOT_RUN', 'why': f"sphere verdict {base['verdict']}"}
        base['library_state'] = lib.state()
        if base['verdict'] in ('SINGLE', 'AMBIGUOUS'):
            base['strict'] = _strict(task, base)
        if base['verdict'] == 'SINGLE':          # evidence added beside the sphere's verdict, never instead of it
            base['coincidence'] = coincidence.rerun_check(task, _sphere_fits)
        if learn:
            base['learning'] = _learn(lib, task, base, 'SPHERE')
        return base
    res = transfer.transfer(task, lib, oracle=oracle, budget=assoc_budget, time_budget=assoc_seconds)
    stage = 'WHOLE_FUNCTION'
    ran = [{'stage': 'WHOLE_FUNCTION', 'verdict': res['verdict'], 'refusal': res.get('refusal')}]
    if res['verdict'] == 'NONE':           # sites do not care how many arguments the function takes
        site = sites.site_association(task, lib, oracle=oracle, time_budget=assoc_seconds)
        ran.append({'stage': 'SITE', 'verdict': site['verdict'], 'refusal': site.get('refusal'),
                    'search': site.get('search')})
        if site['verdict'] != 'NONE':
            site['whole_function'] = {'verdict': res['verdict'], 'ledger': res.get('ledger')}
            res, stage = site, 'SITE'
    res['base_verdict'] = 'NONE'
    res['association'] = {'state': 'RAN', 'stage': stage, 'ran': ran}
    res['library_state'] = lib.state()
    if learn:
        res['learning'] = _learn(lib, task, res, stage)
    return res

"""Association inside the function: at each site, library spheres applied to the variables in scope.

This is the sphere repairer's own site search (sphere/repair.py, used unchanged), with library terms
added as extra building blocks, for example  L_statistics_median(xs)  where the buggy code had  xs[0].
It runs only after the sphere found nothing and whole-function association found nothing. A library term
is offered only if it answered without error on every value the variable held at that site. If more
terms qualify than the cap allows, the site search is INCOMPLETE, because then the shape ordering would
have decided which terms were left out.
"""
import ast
import time

from sphere import enumerate as en
from sphere import repair, run

from . import coincidence, transfer

EXTRAS_CAP = 400       # library terms per site (JUDGMENT, frozen in A0)


def _binds(task):
    names = set((task.get('globals') or {}).keys())
    try:
        tree = ast.parse(task['source'])
    except SyntaxError:
        return names
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            names.add(n.id)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.alias):
            names.add((n.asname or n.name).split('.')[0])
    return names


def _refused(task, lib, code):
    out = repair._result(task, 'REFUSED', refusal=code, basis='ASSOCIATION_SITE')
    out['library_state'] = lib.state()
    return out


def _try_strict(tg, f2, kind, where, cost, size_src, survivors, seen, counter, vectors=None):
    """repair._try (sphere v1.2), with this layer's strict check (transfer.passes: True is not 1) and, when
    vectors is given, a record of the answer pattern for the coincidence check. V1_1 called the sphere's own
    loose _try on the main run, so a site candidate answering True where 1 was expected survived (Codex C4)."""
    if time.monotonic() > counter[1]:
        counter[2] = True
        return
    try:
        src = ast.unparse(ast.fix_missing_locations(f2)) + '\n'
    except Exception:
        return
    if src in seen:
        return
    seen.add(src)
    counter[0] += 1
    try:
        fn = run.define(src, tg['name'], tg.get('globals'))
    except Exception:
        return
    if vectors is not None:
        vectors.add(tuple(coincidence.vkey(*run.outcome(fn, ex['args'])[:2]) for ex in tg['examples']))
    if all(transfer.passes(fn, ex) for ex in tg['examples']):
        survivors.append({'kind': kind, 'where': where, 'cost': cost, 'edit': size_src, 'source': src,
                          'order': counter[0]})


def site_association(task, lib, oracle=None, time_budget=transfer.DEADLINE_S, scramble=True, vectors=None):
    t0 = time.monotonic()
    func = transfer.patient(task)
    if func is None:
        return _refused(task, lib, 'TASK_DOES_NOT_DEFINE_ITS_FUNCTION')
    clash = sorted(_binds(task) & set(lib.globals()))
    if clash:
        out = _refused(task, lib, 'RESERVED_NAME_IN_TASK')
        out['refusal_detail'] = clash[:10]
        return out
    tg = transfer._with_library(task, lib)
    sites = repair.site_list(func)
    obs = repair.probe(task, func, sites)
    nodes = repair._walk(func)
    consts = repair._consts_from(func)
    survivors, seen, counter = [], {ast.unparse(func) + '\n'}, [0, t0 + time_budget, False]
    unary = [e for e in lib.entries() if e['arity'] == 1]
    truncated = False
    for i in sites:
        if counter[2] or time.monotonic() > counter[1]:
            counter[2] = True
            break
        ob = obs.get(i)
        if not ob:
            continue
        envs = [e for e, _ in ob]
        kinds = repair._type_class([v for _, v in ob])
        if kinds is None:
            continue
        names = sorted(n for n in envs[0] if all(n in e for e in envs))
        extras, seen_vec = [], set()
        for n in names:
            vals = [env[n] for env in envs]
            for e in unary:
                vec = [transfer.apply(e['fn'], v) for v in vals]
                if any(transfer._is_err(x) for x in vec):
                    continue
                if not all(isinstance(x, en.DATA_TYPES) and en._ok(x) for x in vec):
                    continue
                k = (n, run.canon(vec))
                if k in seen_vec:
                    continue
                seen_vec.add(k)
                extras.append((f"{e['id']}({n})", tuple(vec)))
        if len(extras) > EXTRAS_CAP:
            extras = extras[:EXTRAS_CAP]
            truncated = True
        if not extras:
            continue
        orig = ast.unparse(nodes[i])
        truth_ctx = repair._truth_context(func, i)
        for src, sz, vec in en.enumerate_exprs(envs, consts, 2, cap=4000, extra=extras, equivalents=4):
            if 'L_' not in src:
                continue          # plain expressions were already tried by the sphere itself
            vk = repair._type_class([v for v in vec if v != en.ERR])
            if vk is None or (not truth_ctx and kinds and vk and not vk <= kinds
                              and not (kinds <= {'num'} and vk <= {'num', 'bool'})):
                continue
            try:
                new_expr = ast.parse(src, mode='eval').body
            except SyntaxError:
                continue
            f2 = repair._replace(func, i, new_expr)
            if f2 is None:
                continue
            where = f'node {i} line {getattr(nodes[i], "lineno", "?")}: {orig} -> {src}'
            _try_strict(tg, f2, 'SITE_ASSOCIATION', where, 1 + sz, src, survivors, seen, counter, vectors)
    ranked, inputs, fns, cinfo, answerer, asked, rejected, confirmed, hubs = transfer.settle(
        tg, survivors, oracle, deadline=time.monotonic() + max(30.0, time_budget / 2))
    if counter[2] or truncated or (cinfo or {}).get('unclustered'):
        verdict = 'INCOMPLETE'
    else:
        verdict = 'NONE' if not ranked else 'SINGLE' if len(ranked) == 1 else 'AMBIGUOUS'
    questions = []
    if len(ranked) > 1:
        for g in ranked[1:4]:
            q = repair.question(tg, ranked[0]['rep'], g['rep'], fns, inputs)
            if q:
                q['between'] = [ranked[0]['rep']['where'], g['rep']['where']]
                questions.append(q)
    log = {'candidates_run': counter[0], 'budget_exhausted': bool(counter[2]), 'extras_truncated': truncated,
           'seconds': round(time.monotonic() - t0, 2), **(cinfo or {})}
    coin = {'state': 'NOT_APPLICABLE'}
    if verdict == 'SINGLE' and scramble:
        vec = set()
        rec = site_association(task, lib, time_budget=time_budget, scramble=False, vectors=vec)
        partial = rec['search'].get('budget_exhausted') or rec['search'].get('extras_truncated')
        coin = coincidence.permutation_test(task, vec, bool(partial))
    extra = {'basis': 'ASSOCIATION_SITE', 'answerer': answerer, 'hubs': hubs,
             'eligibility': 'ELIGIBLE_FOR_EXTERNAL_CHECK' if verdict == 'SINGLE' else 'NOT_ELIGIBLE',
             'coincidence': coin, 'claim': coincidence.claim(verdict, coin), 'library_state': lib.state()}
    if verdict == 'INCOMPLETE':
        extra['refusal'] = 'ASSOCIATION_BUDGET_EXHAUSTED'
    return repair._result(tg, verdict, ranked, len(survivors), inputs, questions, asked, confirmed, rejected,
                          log, **extra)

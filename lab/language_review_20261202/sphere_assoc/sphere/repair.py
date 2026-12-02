"""Break the function down to the numbers at each place in it, then rebuild that place from the numbers.

For each expression in the broken function (a "site"):
  1. run the public examples and record what every in-scope variable held each
     time that site ran (the site's numbers);
  2. enumerate replacement expressions over those variables, smallest first,
     one per observational class (enumerate.py);
  3. put each one in, rerun the examples, keep the ones that pass.
Comprehensions with no filter also get a "missing guard" site, and every
statement can be dropped or have break/continue swapped.

This is the generate-and-validate cousin of semantics-based repair (SemFix,
ICSE 2013; Angelix, ICSE 2016; Nopol): it searches expressions over the values
at the fault site instead of solving constraints for them.

Then the survivors are run on edge inputs (numbers.py) and grouped by what they
actually do. One group: SINGLE. Several: AMBIGUOUS, with the simplest input
on which the top groups disagree, which is the question to ask whoever owns
the spec (distinguishing inputs: Jha, Gulwani, Seshia, Tiwari, ICSE 2010).
Passing the public examples is never a repair claim; only private checks decide.
"""
import ast
import copy
import hashlib
import time

from . import enumerate as en
from . import numbers
from . import run

EQUIVALENTS = 4
TICK_FACTOR = 20          # a candidate may take this many times the original's steps on the same examples
TICK_CEILING = 2_000_000
MEASURE_LIMIT = 5_000_000

STATUS = {'SINGLE': 'SUPPORTED_BY_PUBLIC_NUMBERS', 'AMBIGUOUS': 'PARTIAL', 'INCOMPLETE': 'PARTIAL',
          'NONE': 'FLOATING', 'NO_EVIDENCE': 'FLOATING', 'CONTRADICTORY_EXAMPLES': 'FLOATING',
          'NONDETERMINISTIC': 'FLOATING', 'REFUSED': 'FLOATING'}


def _walk(func):
    return list(ast.walk(func))


def _parents(func):
    par = {}
    for p in ast.walk(func):
        for child in ast.iter_child_nodes(p):
            par[id(child)] = p
    return par


def _skip_ids(func):
    """Nodes that are not value sites: call targets, store targets, slices, f-string parts."""
    skip = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Call):
            skip.update(id(x) for x in ast.walk(n.func))
        if isinstance(n, (ast.JoinedStr, ast.Lambda, ast.Starred, ast.Slice)):
            skip.update(id(x) for x in ast.walk(n) if x is not n)
            skip.add(id(n))
        if isinstance(n, ast.comprehension):
            skip.update(id(x) for x in ast.walk(n.target))
        if isinstance(n, ast.Raise):
            skip.update(id(x) for x in ast.walk(n))
        ctx = getattr(n, 'ctx', None)
        if ctx is not None and not isinstance(ctx, ast.Load):
            skip.update(id(x) for x in ast.walk(n))
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            skip.add(id(n))
    return skip


def _scope_names(func):
    names = [a.arg for a in func.args.args]
    for n in ast.walk(func):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in names:
            names.append(n.id)
    return names


def _comp_targets_above(node, par):
    out = []
    cur = node
    while id(cur) in par:
        p = par[id(cur)]
        if isinstance(p, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for g in p.generators:
                out += [x.id for x in ast.walk(g.target) if isinstance(x, ast.Name)]
        cur = p
    return out


class _Probe:
    def __init__(self, cap=40):
        self.obs = {}
        self.cap = cap

    def __call__(self, k, value_thunk, env_thunks):
        value = value_thunk()
        lst = self.obs.setdefault(k, [])
        if len(lst) < self.cap:
            env = {}
            for name, th in env_thunks.items():
                try:
                    env[name] = copy.deepcopy(th())
                except Exception:
                    pass
            lst.append((env, value))
        return value


def site_list(func):
    skip = _skip_ids(func)
    nodes = _walk(func)
    return [i for i, n in enumerate(nodes) if isinstance(n, ast.expr) and id(n) not in skip]


def probe(task, func, sites):
    """Run the examples with every site instrumented; return {site_index: [(env, value)]}."""
    f2 = copy.deepcopy(func)
    nodes = _walk(f2)
    par = _parents(f2)
    scope = _scope_names(f2)
    wanted = {id(nodes[i]): i for i in sites}

    class Inst(ast.NodeTransformer):
        def generic_visit(self, node):
            k = wanted.get(id(node))
            node = super().generic_visit(node)
            if k is None:
                return node
            names = list(dict.fromkeys(scope + _comp_targets_above(nodes[k], par)))
            env = ast.Dict(keys=[ast.Constant(n) for n in names],
                           values=[ast.Lambda(args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[],
                                                                 kw_defaults=[], defaults=[]),
                                              body=ast.Name(n, ast.Load())) for n in names])
            thunk = ast.Lambda(args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[],
                                                  defaults=[]), body=node)
            return ast.Call(ast.Name('__probe__', ast.Load()), [ast.Constant(k), thunk, env], [])

    inst = ast.fix_missing_locations(Inst().visit(f2))
    pr = _Probe()
    base = dict(task.get('globals') or {})
    base['__probe__'] = pr
    try:
        fn = run.define(ast.unparse(inst) + '\n', task['name'], base, check=False)
    except Exception:
        return {}
    with run.limits(_PROBE_LIMIT or run._TICK.limit):
        for ex in task['examples']:
            run.outcome(fn, ex['args'])
    return pr.obs


def _type_class(values):
    kinds = set()
    for v in values:
        if isinstance(v, bool):
            kinds.add('bool')
        elif isinstance(v, (int, float)):
            kinds.add('num')
        elif isinstance(v, (list, tuple)):
            kinds.add('seq')
        elif isinstance(v, str):
            kinds.add('str')
        elif isinstance(v, en.DATA_TYPES):
            kinds.add('other')
        else:
            return None
    return kinds


def _replace(func, index, new_expr):
    f2 = copy.deepcopy(func)
    nodes = _walk(f2)
    target = nodes[index]
    for p in ast.walk(f2):
        for field, val in ast.iter_fields(p):
            if val is target:
                setattr(p, field, new_expr)
                return f2
            if isinstance(val, list):
                for k, x in enumerate(val):
                    if x is target:
                        val[k] = new_expr
                        return f2
    return None


def _stmt_edits(func):
    """Statement-level single edits: drop a statement, swap break/continue."""
    out = []
    nodes = _walk(func)
    for i, n in enumerate(nodes):
        if isinstance(n, ast.stmt) and n is not func:
            def drop(f2, i=i):
                t = _walk(f2)[i]
                for p in ast.walk(f2):
                    for field, val in ast.iter_fields(p):
                        if isinstance(val, list) and any(x is t for x in val):
                            k = next(k for k, x in enumerate(val) if x is t)
                            if len(val) > 1:
                                del val[k]
                            else:
                                val[k] = ast.Pass()
                            return f2
                return None
            out.append(('STMT_DROP', i, drop))
        if isinstance(n, (ast.Break, ast.Continue)):
            other = ast.Continue if isinstance(n, ast.Break) else ast.Break

            def swap(f2, i=i, other=other):
                t = _walk(f2)[i]
                for p in ast.walk(f2):
                    for field, val in ast.iter_fields(p):
                        if isinstance(val, list):
                            for k, x in enumerate(val):
                                if x is t:
                                    val[k] = other()
                                    return f2
                return None
            out.append(('LOOP_SWAP', i, swap))
    return out


def _consts_from(func):
    vals = list(en.DEFAULT_CONSTS)
    for n in ast.walk(func):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and n.value not in vals:
            vals.append(n.value)
    return tuple(vals)


def _try(task, f2, kind, where, cost, size_src, survivors, seen, counter):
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
        fn = run.define(src, task['name'], task.get('globals'))
    except Exception:
        return
    if all(run.passes_example(fn, ex) for ex in task['examples']):
        survivors.append({'kind': kind, 'where': where, 'cost': cost, 'edit': size_src,
                          'source': src, 'order': counter[0]})


def search(task, max_size=3, per_site_cap=4000, time_budget=240.0):
    t0 = time.monotonic()
    func = ast.parse(task['source']).body[0]
    base_src = ast.unparse(func) + '\n'
    sites = site_list(func)
    obs = probe(task, func, sites)
    nodes = _walk(func)
    consts = _consts_from(func)
    survivors, seen, counter = [], {base_src}, [0, t0 + time_budget, False]
    existing = _existing_exprs(func, sites)
    log = {'sites': len(sites), 'observed_sites': len(obs), 'phases': []}

    for kind, i, edit in _stmt_edits(func):
        f2 = edit(copy.deepcopy(func))
        if f2 is not None:
            _try(task, f2, kind, f'node {i} line {getattr(nodes[i], "lineno", "?")}', 1, kind, survivors, seen,
                 counter)

    sizes = [s for s in (max_size, max_size + 1) if s >= 1]
    for phase, size in enumerate(sizes):
        if phase > 0 and survivors:
            break
        tried_before = counter[0]
        for i in sites:
            if counter[2] or time.monotonic() - t0 > time_budget:
                counter[2] = True
                break
            ob = obs.get(i)
            if not ob:
                continue
            envs = [e for e, _ in ob]
            kinds = _type_class([v for _, v in ob])
            if kinds is None:
                continue
            orig = ast.unparse(nodes[i])
            truth_ctx = _truth_context(func, i)
            extras = _existing_terms(task, existing, envs, orig)
            n_site = 0
            for src, sz, vec in en.enumerate_exprs(envs, consts, size, cap=per_site_cap, extra=extras,
                                                   equivalents=EQUIVALENTS):
                if src == orig:
                    continue
                vk = _type_class([v for v in vec if v != en.ERR])
                if vk is None:
                    continue
                if not truth_ctx and kinds and vk and not vk <= kinds \
                        and not (kinds <= {'num'} and vk <= {'num', 'bool'}):
                    continue
                try:
                    new_expr = ast.parse(src, mode='eval').body
                except SyntaxError:
                    continue
                f2 = _replace(func, i, new_expr)
                if f2 is None:
                    continue
                _try(task, f2, 'EXPR', f'node {i} line {getattr(nodes[i], "lineno", "?")}: {orig} -> {src}',
                     1 + sz, src, survivors, seen, counter)
                n_site += 1
                if n_site >= per_site_cap or counter[2]:
                    break
            p = _comp_parent(func, i)
            if p is not None and sz_ok(size):
                _guard_edits(task, func, p, envs, consts, size, survivors, seen, counter, nodes)
        log['phases'].append({'max_size': size, 'candidates_run': counter[0] - tried_before})
    log['candidates_run'] = counter[0]
    if counter[2]:
        log['budget_exhausted'] = True
    log['seconds'] = round(time.monotonic() - t0, 1)
    return survivors, log


def sz_ok(size):
    return size >= 2


def _comp_parent(func, i):
    """If site i is the element of a filter-less comprehension, return that comprehension's index."""
    nodes = _walk(func)
    for j, n in enumerate(nodes):
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp)) and n.elt is nodes[i] \
                and len(n.generators) == 1 and not n.generators[0].ifs:
            return j
    return None


def _guard_edits(task, func, j, envs, consts, size, survivors, seen, counter, nodes):
    for src, sz, vec in en.enumerate_exprs(envs, consts, size - 1, cap=1500):
        if not all(isinstance(v, bool) for v in vec if v != en.ERR):
            continue
        f2 = copy.deepcopy(func)
        comp = _walk(f2)[j]
        try:
            comp.generators[0].ifs.append(ast.parse(src, mode='eval').body)
        except SyntaxError:
            continue
        _try(task, f2, 'GUARD', f'node {j} line {getattr(nodes[j], "lineno", "?")}: add filter if {src}',
             1 + sz, src, survivors, seen, counter)


def cluster(task, survivors, deadline=None):
    """Group survivors by behaviour on edge inputs. Stops at deadline; anything unclustered is reported."""
    args = [ex['args'] for ex in task['examples']]
    inputs = numbers.edge_inputs(args)
    forbid = any(ex['expected'].get('unchanged') for ex in task['examples'])
    groups = {}
    fns = {}
    unclustered = 0
    for s in survivors:
        if deadline is not None and time.monotonic() > deadline:
            unclustered += 1
            continue
        fn = run.define(s['source'], task['name'], task.get('globals'))
        fns[s['source']] = fn
        sig = run.signature(fn, inputs, forbid)
        groups.setdefault(sig, []).append(s)
    base_shape = _shapes(task, run.define(task['source'], task['name'], task.get('globals')))
    ranked = []
    unstable = []
    for sig, members in groups.items():
        for m in members:
            m['shape_kept'] = base_shape is None or _shapes(task, fns[m['source']]) == base_shape
        members.sort(key=lambda m: (not m['shape_kept'], m['cost'], m['order']))
        rep = members[0]
        if run.signature(fns[rep['source']], inputs, forbid) != sig:
            # same code, same inputs, different answers: no number about it can be trusted
            unstable.append(rep['where'])
            continue
        ranked.append({'members': members, 'rep': rep, 'signature': sig})
    ranked.sort(key=lambda g: (not g['rep']['shape_kept'], g['rep']['cost'], g['rep']['order']))
    return ranked, inputs, fns, {'unclustered': unclustered, 'nondeterministic_groups': unstable}


def _out(fn, args):
    k, v, m = run.outcome(fn, args)
    return (k, run.canon(v) if k == 'ok' else v)


def question(task, rep_a, rep_b, fns, inputs):
    fa, fb = fns[rep_a['source']], fns[rep_b['source']]
    start = next((a for a in inputs if _out(fa, a) != _out(fb, a)), None)
    if start is None:
        return None
    simple = numbers.shrink(start, lambda a: _out(fa, a) != _out(fb, a))
    return {'input': simple, 'answers': {'rank_a': _out(fa, simple), 'rank_b': _out(fb, simple)}}


class AnswererFailed(Exception):
    pass


def _ask(oracle, args):
    """Ask the answerer, and refuse anything that is not a well-formed answer. Never trusted past its shape."""
    try:
        ans = oracle(copy.deepcopy(args))
    except Exception as e:
        raise AnswererFailed(f'ANSWERER_RAISED_{type(e).__name__.upper()}')
    if not (isinstance(ans, (tuple, list)) and len(ans) == 2):
        raise AnswererFailed('ANSWERER_MALFORMED')
    kind, val = ans
    if kind == 'ok':
        if not isinstance(val, str):
            raise AnswererFailed('ANSWERER_MALFORMED')
        try:
            ast.literal_eval(val)
        except Exception:
            raise AnswererFailed('ANSWERER_VALUE_NOT_A_LITERAL')
    elif kind == 'err':
        if not isinstance(val, str) or not val.isidentifier():
            raise AnswererFailed('ANSWERER_MALFORMED')
    else:
        raise AnswererFailed('ANSWERER_MALFORMED')
    return (kind, val)


def _known_answer_check(oracle, task, k=2):
    """Ask the answerer questions whose answers are already known: the public examples.
    An answerer that contradicts them is set aside before its word can reject anything."""
    picked, seen = [], set()
    for ex in task['examples']:
        key = run.canon(list(ex['args']))
        if key not in seen:
            seen.add(key)
            picked.append(ex)
    picked = picked[:1] + picked[-1:] if len(picked) > 1 else picked
    for ex in picked[:k]:
        kind, val = _ask(oracle, ex['args'])
        exp = ex['expected']
        if 'error' in exp:
            ok = kind == 'err' and val == exp['error']
        else:
            ok = kind == 'ok' and run.loose(ast.literal_eval(val)) == run.loose(exp.get('value'))
        if not ok:
            raise AnswererFailed('ANSWERER_CONTRADICTS_PUBLIC_EXAMPLE')
    return len(picked[:k])


def _contradictions(task):
    seen = {}
    out = []
    for k, ex in enumerate(task['examples']):
        key = run.canon(list(ex['args']))
        exp = ex['expected']
        val = ('error', exp['error']) if 'error' in exp else ('value', run.canon(run.loose(exp.get('value'))))
        if key in seen and seen[key][1] != val:
            out.append({'examples': [seen[key][0], k], 'input': key})
        seen.setdefault(key, (k, val))
    return out


def _tick_limit(orig, task):
    worst = 0
    for ex in task['examples']:
        n = run.ticks_used(orig, ex['args'], MEASURE_LIMIT)
        if n is None:
            return run.MAX_TICKS, None
        worst = max(worst, n)
    return max(run.MAX_TICKS, min(TICK_CEILING, TICK_FACTOR * worst)), worst


def _nondeterministic(fn, task, inputs, runs=3):
    pool = [ex['args'] for ex in task['examples']] + inputs[:60]
    first = [_out(fn, a) for a in pool]
    for _ in range(runs - 1):
        if [_out(fn, a) for a in pool] != first:
            return True
    return False


def _result(task, verdict, ranked=(), survivors=0, inputs=(), questions=(), asked=(), confirmed=(),
            rejected=(), log=None, **extra):
    status = STATUS[verdict]
    if verdict == 'INCOMPLETE' and not ranked:
        status = 'FLOATING'
    out = {
        'task': task.get('id'), 'function': task['name'], 'model_used': False, 'authority_effect': 'NONE',
        'verdict': verdict, 'status': status, 'survivors': survivors,
        'behavior_groups': len(ranked), 'edge_inputs': len(inputs),
        'groups': [{'rank': r + 1, 'size': len(g['members']), 'rep_kind': g['rep']['kind'],
                    'rep_where': g['rep']['where'], 'rep_cost': g['rep']['cost'],
                    'rep_sha256': hashlib.sha256(g['rep']['source'].encode()).hexdigest(),
                    'rep_source': g['rep']['source']} for r, g in enumerate(ranked)],
        'questions': list(questions), 'asked': list(asked), 'confirmed': list(confirmed),
        'rejected': list(rejected), 'search': log or {'candidates_run': 0},
        'note': 'Public numbers only. A SINGLE verdict is supported by these numbers, not certified.'}
    out.update(extra)
    return out


def repair(task, oracle=None, max_questions=5, confirmations=6, evidence_questions=6, **kw):
    # Gates. Each one ends the run with a named reason instead of a guess.
    probs = run.capability_problems(task['source'])
    if probs:
        return _result(task, 'REFUSED', refusal='UNSAFE_TASK_SOURCE', refusal_detail=probs)
    try:
        orig = run.define(task['source'], task['name'], task.get('globals'))
    except Exception as e:
        return _result(task, 'REFUSED', refusal='TASK_SOURCE_DOES_NOT_DEFINE', refusal_detail=[type(e).__name__])
    contra = _contradictions(task)
    if contra:
        return _result(task, 'CONTRADICTORY_EXAMPLES', refusal='CONTRADICTORY_EXAMPLES', refusal_detail=contra)
    limit, orig_ticks = _tick_limit(orig, task)
    probe_limit = TICK_CEILING if orig_ticks is None else max(200_000, 50 * orig_ticks)
    edge = numbers.edge_inputs([ex['args'] for ex in task['examples']])
    with run.limits(limit):
        if _nondeterministic(orig, task, edge):
            return _result(task, 'NONDETERMINISTIC', refusal='TASK_FUNCTION_IS_NONDETERMINISTIC',
                           step_limit=limit)
        answerer = {'state': 'NOT_USED' if oracle is None else 'OK'}
        if oracle is not None:
            try:
                answerer['known_answer_checks'] = _known_answer_check(oracle, task)
            except AnswererFailed as e:
                answerer = {'state': 'FAILED', 'code': str(e), 'answers_set_aside': 0}
                oracle = None
        evidence = []
        if all(run.passes_example(orig, ex) for ex in task['examples']):
            # The buggy function already gives every public answer. Without new evidence any edit is a guess.
            found = None
            if oracle is not None:
                known = {repr(ex['args']) for ex in task['examples']}
                for a in _confirmation_inputs(task, edge, known, evidence_questions):
                    try:
                        truth = _ask(oracle, a)
                    except AnswererFailed as e:
                        answerer = {'state': 'FAILED', 'code': str(e)}
                        break
                    evidence.append({'input': a, 'oracle': truth, 'buggy_gave': _out(orig, a)})
                    if _out(orig, a) != truth:
                        found = (a, truth)
                        break
            if found is None:
                return _result(task, 'NO_EVIDENCE', refusal='BUG_NOT_SHOWN_BY_EXAMPLES', buggy_passes_public=True,
                               evidence_asked=evidence, answerer=answerer, step_limit=limit)
            task = dict(task, examples=task['examples'] + [{'args': found[0], 'expected': _expect(found[1])}])

        t0 = time.monotonic()
        budget = kw.get('time_budget', 240.0)
        survivors, log = _search_with_probe_limit(task, probe_limit, limit, **kw)
        log['step_limit'] = limit
        log['original_steps_on_examples'] = orig_ticks
        cluster_deadline = t0 + budget + max(30.0, 0.5 * budget)
        if survivors:
            ranked, inputs, fns, cinfo = cluster(task, survivors, cluster_deadline)
        else:
            ranked, inputs, fns, cinfo = [], [], {}, {'unclustered': 0, 'nondeterministic_groups': []}
        log.update(cinfo)
        if cinfo['unclustered']:
            log['budget_exhausted'] = True

        public_ranked, public_task = list(ranked), task
        asked, rejected, confirmed = [], [], []
        try:
            while oracle is not None and len(ranked) > 1 and len(asked) < max_questions:
                q = question(task, ranked[0]['rep'], ranked[1]['rep'], fns, inputs)
                if q is None:
                    break
                truth = _ask(oracle, q['input'])
                asked.append({'input': q['input'], 'oracle': truth})
                keep = []
                for g in ranked:
                    got = _out(fns[g['rep']['source']], q['input'])
                    if got == truth:
                        keep.append(g)
                    else:
                        rejected.append({'rep': g['rep']['where'], 'counterexample': q['input'], 'gave': got,
                                         'status': 'WRONG_REJECTED',
                                         'basis': 'ANSWERER'})
                ranked = keep
                task = dict(task, examples=task['examples'] + [{'args': q['input'], 'expected': _expect(truth)}])
            if oracle is not None and len(ranked) == 1:
                # The last group standing is only consistent with what was asked. Check it on a few inputs
                # nobody asked about yet; one disagreement and it is rejected too.
                known = {repr(ex['args']) for ex in task['examples']}
                fresh = _confirmation_inputs(task, inputs, known, confirmations)
                rep_fn = fns[ranked[0]['rep']['source']]
                for a in fresh:
                    truth = _ask(oracle, a)
                    got = _out(rep_fn, a)
                    confirmed.append({'input': a, 'oracle': truth, 'agreed': got == truth})
                    if got != truth:
                        rejected.append({'rep': ranked[0]['rep']['where'], 'counterexample': a, 'gave': got,
                                         'status': 'WRONG_REJECTED',
                                         'basis': 'ANSWERER'})
                        ranked = []
                        break
        except AnswererFailed as e:
            # A broken answerer contributes nothing: every answer it gave is set aside, public numbers stand.
            answerer = {'state': 'FAILED', 'code': str(e), 'answers_set_aside': len(asked) + len(confirmed)}
            ranked, task = public_ranked, public_task
            for r in rejected:
                r['status'] = 'SET_ASIDE'
            if len(ranked) == 1 and evidence:
                ranked = []   # its only support was the answerer's own evidence answer

        verdict = 'NONE' if not ranked else 'SINGLE' if len(ranked) == 1 else 'AMBIGUOUS'
        if log.get('budget_exhausted'):
            verdict = 'INCOMPLETE'
        questions = []
        if len(ranked) > 1:
            for g in ranked[1:4]:
                q = question(task, ranked[0]['rep'], g['rep'], fns, inputs)
                if q:
                    q['between'] = [ranked[0]['rep']['where'], g['rep']['where']]
                    questions.append(q)
    extra = {'answerer': answerer}
    if evidence:
        extra['evidence_asked'] = evidence
    if verdict == 'INCOMPLETE':
        extra['refusal'] = 'SEARCH_BUDGET_EXHAUSTED'
    return _result(task, verdict, ranked, len(survivors), inputs, questions, asked, confirmed, rejected, log,
                   **extra)


def _search_with_probe_limit(task, probe_limit, limit, **kw):
    global _PROBE_LIMIT
    _PROBE_LIMIT = probe_limit
    try:
        return search(task, **kw)
    finally:
        _PROBE_LIMIT = None


_PROBE_LIMIT = None


def _expect(truth):
    kind, val = truth
    if kind == 'err':
        return {'error': val}
    import ast as _a
    return {'value': _a.literal_eval(val)}


def _existing_exprs(func, sites, max_nodes=7):
    """Expressions already written in the function: a fix often reuses one (SemFix's observation)."""
    nodes = _walk(func)
    out = []
    for i in sites:
        n = nodes[i]
        if isinstance(n, (ast.Name, ast.Constant)):
            continue
        if sum(1 for x in ast.walk(n) if isinstance(x, ast.expr)) <= max_nodes:
            src = ast.unparse(n)
            if src not in out:
                out.append(src)
    return out


def _existing_terms(task, existing, envs, skip_src):
    terms = []
    for src in existing:
        if src == skip_src:
            continue
        try:
            code = run.compile_expr(src)
        except SyntaxError:
            continue
        vec = []
        for env in envs:
            try:
                vec.append(run.eval_limited(code, env, task.get('globals')))
            except (Exception, run.StepLimit):
                vec = None
                break
        if vec is not None and all(isinstance(v, en.DATA_TYPES) and en._ok(v) for v in vec):
            terms.append(('(' + src + ')', tuple(vec)))
    return terms


def _truth_context(func, i):
    """True when only the truthiness of site i matters (if/while tests, and/or/not operands, filters)."""
    nodes = _walk(func)
    n = nodes[i]
    for p in ast.walk(func):
        if isinstance(p, (ast.If, ast.While, ast.IfExp, ast.Assert)) and p.test is n:
            return True
        if isinstance(p, ast.BoolOp) and any(v is n for v in p.values):
            return True
        if isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.Not) and p.operand is n:
            return True
        if isinstance(p, ast.comprehension) and any(c is n for c in p.ifs):
            return True
    return False


def _shape(v, depth=0, budget=None):
    budget = budget if budget is not None else [20000]
    budget[0] -= 1
    if depth > 30 or budget[0] < 0:
        return '<big>'     # a ranking preference only: a coarse shape is good enough
    if isinstance(v, (list, tuple)):
        return (type(v).__name__, tuple(sorted({repr(_shape(x, depth + 1, budget)) for x in v})))
    if isinstance(v, dict):
        return ('dict', tuple(sorted({repr(_shape(x, depth + 1, budget)) for x in v.values()})))
    return type(v).__name__


def _shapes(task, fn):
    """Container/type shape of the outputs on the public examples, or None if the original raised there.

    A repair that changes the output's shape (list rows into tuples, say) ranks after one that keeps it,
    unless the examples demand the change. A ranking preference, never a filter.
    """
    out = []
    for ex in task['examples']:
        kind, val, _ = run.outcome(fn, ex['args'])
        if kind != 'ok':
            return None
        out.append(_shape(val))
    return tuple(out)


def _confirmation_inputs(task, inputs, known, k):
    """Pick unasked edge inputs so that every argument gets varied at least once, round-robin.

    v1.1 first took the first few inputs; on Codex's N07 they all varied x, so a clamp that ignored
    hi survived. Varying each argument in turn is the cheapest guard against that.
    """
    bases = [ex['args'] for ex in task['examples']]
    buckets = {}
    for a in inputs:
        if repr(a) in known:
            continue
        diff = None
        for b in bases:
            if len(b) == len(a):
                d = tuple(i for i in range(len(a)) if repr(a[i]) != repr(b[i]))
                if diff is None or len(d) < len(diff):
                    diff = d
        buckets.setdefault(diff, []).append(a)
    order = sorted(buckets, key=repr)
    picked = []
    depth = 0
    while len(picked) < k and any(len(buckets[o]) > depth for o in order):
        for o in order:
            if len(buckets[o]) > depth and len(picked) < k:
                picked.append(buckets[o][depth])
        depth += 1
    return picked

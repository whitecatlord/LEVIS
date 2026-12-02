"""Association: carry a solution across from the library with a typed wrapper, then let the numbers decide.

A match becomes a candidate only as   outer( core( inner(x) ) )   built from frozen parts:
  inner  identity, or one basis adapter (the 8 square symmetries; reverse, sort, nub, transpose)
  core   a library sphere f; map f over the elements; f with one constant from the task's own source;
         or map of a basis adapter
  outer  identity, or the inverse of inner when one exists (the conjugation)          -- phase A
         or a second library sphere g (a chain of two)                                -- phase B, only if A
                                                                                         found nothing
Two-argument targets: f(x, y), f(y, x) (Prelude's flip), then g of those.

No candidate is pruned because it agrees with another on the examples: twins that agree on the examples
are exactly the ones that may disagree elsewhere, and dropping one manufactures a false SINGLE. Equal
example outputs are shared only to save work in the chain phase, and a matching chain is expanded back
to every twin. Scalars must match the example's own type (4 is not 4.0, 1 is not True); containers are
compared loosely, as the sphere and the 11-28 runner do.

Every evaluation of a candidate on the examples counts against the budget. Hitting the budget or the
deadline gives INCOMPLETE: the shape ordering decided what was tried first, so it may not also decide the
verdict. Candidates that reproduce every public example are written out as source, re-checked in the
sphere's hardened runner, and grouped by behaviour on edge inputs exactly as the sphere groups its
own repairs. A SINGLE here is ELIGIBLE_FOR_EXTERNAL_CHECK, never adopted on its own.
"""
import ast
import copy
import time

from sphere import numbers, repair, run

from . import basis, coincidence, fingerprint
from .ledger import Ledger

BUDGET = 300_000        # vector evaluations per task (JUDGMENT, frozen in A0)
DEADLINE_S = 90.0       # seconds per task (JUDGMENT, frozen in A0)
MAX_CONSTS = 8


class _Err(tuple):
    pass


def _err(name):
    return _Err(('<ERR>', name))


def _is_err(v):
    return isinstance(v, _Err)


_SCALARS = (int, float, complex, str, bytes, bool, type(None))


def patient(task):
    """The function under repair, found by its name. Not the first function in the file: a helper defined
    above it is not the patient."""
    try:
        tree = ast.parse(task['source'])
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == task['name']:
            return node
    return None


def apply(fn, *vals):
    """One library or adapter call on cached values: copies in, errors become values, ticks reset.
    Anything that is not a plain scalar is deep-copied, tuples included: a tuple can hold a list."""
    for v in vals:
        if _is_err(v):
            return v
    args = [v if isinstance(v, _SCALARS) else copy.deepcopy(v) for v in vals]
    run._TICK.n = 0
    try:
        return fn(*args)
    except basis.NotApplicable:
        return _err('NotApplicable')
    except (run.StepLimit, RecursionError, MemoryError):
        return _err('ResourceLimit')
    except Exception as e:
        return _err(type(e).__name__)


def _consts(task):
    try:
        vals = repair._consts_from(patient(task))
    except Exception:
        vals = (0, 1, 2, -1)
    out = []
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if v not in out:
            out.append(v)
    return out[:MAX_CONSTS]


def _params(task):
    func = patient(task)
    return [a.arg for a in func.args.posonlyargs + func.args.args]


class _Search:
    def __init__(self, task, lib, budget, deadline, record=False):
        self.record = record
        self.vectors = set()     # recording run only: every answer pattern tried (coincidence.permutation_test)
        self.task = task
        self.lib = lib
        self.budget = budget
        self.deadline = deadline
        self.evals = 0
        self.exhausted = False
        ex = task['examples']
        self.expected = []
        for e in ex:
            if 'error' in e['expected']:
                self.expected.append(('err', e['expected']['error']))
            else:
                self.expected.append(('ok', run.canon(run.loose(e['expected']['value']))))
        self.tfp = fingerprint.target_fingerprint(task)
        self.ledger = Ledger(self.tfp['hash'], len(ex))
        self.found = []          # (cost, order, expr, chain)
        self.seen_out = set()

    def tick(self):
        self.evals += 1
        if self.evals > self.budget or time.monotonic() > self.deadline:
            self.exhausted = True
        return self.exhausted

    def mask(self, Z):
        m = 0
        for i, (z, (kind, want)) in enumerate(zip(Z, self.expected)):
            if kind == 'err':
                ok = _is_err(z) and z[1] == want
            else:
                ok = (not _is_err(z)) and run.canon(run.loose(z)) == want
            if ok:
                m |= 1 << i
        return m

    def judge(self, Z, expr, chain, cost, lib_id):
        if self.tick():
            return False
        if self.record:
            self.vectors.add(tuple(('err', z[1]) if _is_err(z) else coincidence.vkey('ok', z) for z in Z))
        m = self.mask(Z)
        if m == self.ledger.full:
            key = run.canon([z for z in Z])
            self.found.append((cost, len(self.found), expr, chain, key))
            return True
        elif m:
            self.ledger.note(lib_id, chain, 'PARTIAL_FIT', m)
        elif all(_is_err(z) for z in Z):
            self.ledger.note(lib_id, chain, 'TYPE_ERROR')
        else:
            self.ledger.note(lib_id, chain, 'NO_FIT')


def _ordered(lib, task, tfp, arity):
    entries = [e for e in lib.entries() if e['arity'] == arity]
    scored = [(fingerprint.order_score(e, tfp, task) if arity == 1 else 0.0, e) for e in entries]
    scored.sort(key=lambda t: (-t[0], t[1]['qual']))
    return scored


def search(task, lib, budget=BUDGET, time_budget=DEADLINE_S, record=False):
    """Enumerate wrapper candidates smallest first. Returns (found, search object, retrieval order).
    record=True: also keep every answer pattern tried, and always run phase B (coincidence check only)."""
    s = _Search(task, lib, budget, time.monotonic() + time_budget, record=record)
    xs = [e['args'] for e in task['examples']]
    arity = len(xs[0])
    params = _params(task)
    if len(params) != arity:
        return [], s, []
    if arity == 1:
        order = _ordered(lib, task, s.tfp, 1)
        bins = _ordered(lib, task, s.tfp, 2)
        _arity1(s, task, [x[0] for x in xs], params[0], [e for _, e in order], [e for _, e in bins])
    elif arity == 2:
        order = _ordered(lib, task, s.tfp, 2)
        unary = [e for _, e in _ordered(lib, task, s.tfp, 1)]
        _arity2(s, xs, params, [e for _, e in order], unary)
    else:
        order = []
    return s.found, s, order


def _arity1(s, task, X, p, unary, binary):
    inners = [('identity', None, 'identity')] + [(n, f, inv) for n, (f, inv) in sorted(basis.IN_ADAPTERS.items())]
    consts = _consts(task)
    classes = {}                    # example outputs -> every core that produced them (twins kept)
    for a_name, a_fn, inv in inners:
        if s.exhausted:
            return
        Xa = X if a_fn is None else [apply(a_fn, x) for x in X]
        if all(_is_err(v) for v in Xa):
            continue
        inner_expr = p if a_fn is None else f'B_{a_name}({p})'
        a_cost = 0 if a_fn is None else 1
        core_list = []
        for e in unary:
            core_list.append((f"{e['id']}({inner_expr})", f"{a_name}>{e['qual']}", 1, e['id'],
                              lambda v, f=e['fn']: apply(f, v)))
        for e in unary:
            core_list.append((f"B_map({e['id']}, {inner_expr})", f"{a_name}>map {e['qual']}", 2, e['id'],
                              lambda v, f=e['fn']: apply(basis.hs_map, f, v)))
        for b_name, (b_fn, _) in sorted(basis.IN_ADAPTERS.items()):
            core_list.append((f"B_map(B_{b_name}, {inner_expr})", f"{a_name}>map {b_name}", 2, b_name,
                              lambda v, f=b_fn: apply(basis.hs_map, f, v)))
        for e in binary:
            for c in consts:
                core_list.append((f"{e['id']}({inner_expr}, {c!r})", f"{a_name}>{e['qual']}(.,{c!r})", 2, e['id'],
                                  lambda v, f=e['fn'], c=c: apply(f, v, c)))
                core_list.append((f"{e['id']}({c!r}, {inner_expr})", f"{a_name}>{e['qual']}({c!r},.)", 2, e['id'],
                                  lambda v, f=e['fn'], c=c: apply(f, c, v)))
        for expr, chain, c_cost, lib_id, fn in core_list:
            if s.exhausted:
                return
            Y = [fn(v) for v in Xa]
            if all(_is_err(y) for y in Y):
                s.tick()
                s.ledger.note(lib_id, chain, 'TYPE_ERROR')
                continue
            cost = a_cost + c_cost
            s.judge(Y, expr, chain, cost, lib_id)
            if inv is not None and a_name != 'identity':
                inv_fn = basis.IN_ADAPTERS[inv][0]
                Z = [apply(inv_fn, y) for y in Y]
                s.judge(Z, f'B_{inv}({expr})', f'{chain}>{inv}', cost + 1, lib_id)
            ky = run.canon([y if not _is_err(y) else list(y) for y in Y])
            classes.setdefault(ky, (Y, []))[1].append((expr, chain, cost, lib_id))
    if s.found and not s.record:          # a recording run always goes on: V must not depend on the answers
        return
    for ky, (Y, members) in classes.items():              # phase B: chains of two library spheres
        for g in unary:
            if s.exhausted:
                return
            Z = [apply(g['fn'], y) for y in Y]
            expr0, chain0, cost0, lib0 = members[0]
            if s.judge(Z, f"{g['id']}({expr0})", f"{chain0}>{g['qual']}", cost0 + 1, lib0) and len(members) > 1:
                for expr, chain, cost, lib_id in members[1:]:     # the twins match too: keep every one
                    s.found.append((cost + 1, len(s.found), f"{g['id']}({expr})", f"{chain}>{g['qual']}",
                                    s.found[-1][4]))


def _arity2(s, xs, params, binary, unary):
    p0, p1 = params
    cores = []
    for e in binary:
        for flip, args, expr in ((False, lambda a: (a[0], a[1]), f"{e['id']}({p0}, {p1})"),
                                 (True, lambda a: (a[1], a[0]), f"{e['id']}({p1}, {p0})")):
            if s.exhausted:
                return
            Y = [apply(e['fn'], *args(a)) for a in xs]
            chain = f"{'flip ' if flip else ''}{e['qual']}"
            s.judge(Y, expr, chain, 1 + flip, e['id'])
            cores.append((Y, expr, chain, 1 + flip, e['id']))
    if s.found and not s.record:          # a recording run always goes on: V must not depend on the answers
        return
    for Y, expr, chain, cost, lib_id in cores:
        if all(_is_err(y) for y in Y):
            continue
        for g in unary:
            if s.exhausted:
                return
            Z = [apply(g['fn'], y) for y in Y]
            s.judge(Z, f"{g['id']}({expr})", f"{chain}>{g['qual']}", cost + 1, lib_id)


# ---------------------------------------------------------------- verify, group, ask
def _source(task, expr):
    return f"def {task['name']}({', '.join(_params(task))}):\n    return {expr}\n"


def _with_library(task, lib):
    g = dict(task.get('globals') or {})
    g.update(lib.globals())
    return dict(task, globals=g)


def passes(fn, ex):
    """The sphere's passes_example, as strict as this layer's search (Codex C4): an answer must be the same value
    of the same kind after the JSON round trip the task format implies, so True is not 1 and 4.0 is not 4. The
    frozen sphere's own check is looser and is left as it is."""
    kind, val, mutated = run.outcome(fn, ex['args'])
    exp = ex['expected']
    if 'error' in exp:
        return kind == 'err' and val == exp['error']
    if kind != 'ok' or run.canon(run.loose(val)) != run.canon(run.loose(exp['value'])):
        return False
    return not (exp.get('unchanged') and mutated)


def verify(task, lib, found):
    """Write each candidate out as source and re-check it in the sphere's hardened runner."""
    tg = _with_library(task, lib)
    survivors = []
    rejected = []
    for cost, order, expr, chain, _ in sorted(found, key=lambda f: (f[0], f[1])):
        src = _source(task, expr)
        try:
            fn = run.define(src, task['name'], tg['globals'])
        except Exception as e:
            rejected.append({'chain': chain, 'why': f'DOES_NOT_DEFINE_{type(e).__name__}'})
            continue
        if all(passes(fn, ex) for ex in task['examples']):
            survivors.append({'kind': 'ASSOCIATION', 'where': chain, 'cost': cost, 'edit': expr, 'source': src,
                              'order': order})
        else:
            rejected.append({'chain': chain, 'why': 'FAILS_IN_HARDENED_RUNNER'})
    return tg, survivors, rejected


def _hub(fn, inputs):
    """A representative that hands back its input unchanged everywhere it answers is an identity hub."""
    same = total = 0
    for a in inputs[:40]:
        k, v, _ = run.outcome(fn, a)
        if k != 'ok':
            continue
        total += 1
        if len(a) == 1 and run.canon(v) == run.canon(a[0]):
            same += 1
    return total > 0 and same == total


def settle(tg, survivors, oracle, max_questions=5, confirmations=6, deadline=None):
    """Group survivors and, with an answerer, ask and confirm: the sphere's protocol, reused unchanged."""
    ranked, inputs, fns, cinfo = repair.cluster(tg, survivors, deadline) if survivors else ([], [], {}, {})
    answerer = {'state': 'NOT_USED' if oracle is None else 'OK'}
    asked, rejected, confirmed = [], [], []
    if oracle is not None and ranked:
        try:
            answerer['known_answer_checks'] = repair._known_answer_check(oracle, tg)
        except repair.AnswererFailed as e:
            answerer = {'state': 'FAILED', 'code': str(e), 'answers_set_aside': 0}
            oracle = None
    public_ranked, task = list(ranked), tg
    try:
        while oracle is not None and len(ranked) > 1 and len(asked) < max_questions:
            q = repair.question(task, ranked[0]['rep'], ranked[1]['rep'], fns, inputs)
            if q is None:
                break
            truth = repair._ask(oracle, q['input'])
            asked.append({'input': q['input'], 'oracle': truth})
            keep = []
            for g in ranked:
                got = repair._out(fns[g['rep']['source']], q['input'])
                if got == truth:
                    keep.append(g)
                else:
                    rejected.append({'rep': g['rep']['where'], 'counterexample': q['input'], 'gave': got,
                                     'status': 'WRONG_REJECTED', 'basis': 'ANSWERER'})
            ranked = keep
            task = dict(task, examples=task['examples'] + [{'args': q['input'], 'expected': repair._expect(truth)}])
        if oracle is not None and len(ranked) == 1:
            known = {repr(ex['args']) for ex in task['examples']}
            rep_fn = fns[ranked[0]['rep']['source']]
            for a in repair._confirmation_inputs(task, inputs, known, confirmations):
                truth = repair._ask(oracle, a)
                got = repair._out(rep_fn, a)
                confirmed.append({'input': a, 'oracle': truth, 'agreed': got == truth})
                if got != truth:
                    rejected.append({'rep': ranked[0]['rep']['where'], 'counterexample': a, 'gave': got,
                                     'status': 'WRONG_REJECTED', 'basis': 'ANSWERER'})
                    ranked = []
                    break
    except repair.AnswererFailed as e:
        answerer = {'state': 'FAILED', 'code': str(e), 'answers_set_aside': len(asked) + len(confirmed)}
        ranked = public_ranked
        for r in rejected:
            r['status'] = 'SET_ASIDE'
    hubs = [g['rep']['where'] for g in ranked if _hub(fns[g['rep']['source']], inputs)]
    return ranked, inputs, fns, cinfo, answerer, asked, rejected, confirmed, hubs


def _defines_itself(task):
    if patient(task) is None:
        return False
    try:
        run.define(task['source'], task['name'], task.get('globals'))
    except Exception:
        return False
    return True


def transfer(task, lib, oracle=None, budget=BUDGET, time_budget=DEADLINE_S, scramble=True):
    t0 = time.monotonic()
    if not _defines_itself(task):
        out = repair._result(task, 'REFUSED', refusal='TASK_DOES_NOT_DEFINE_ITS_FUNCTION', basis='ASSOCIATION')
        out['library_state'] = lib.state()
        return out
    xs = [e['args'] for e in task['examples']]
    if not xs or len({len(a) for a in xs}) != 1:
        return repair._result(task, 'REFUSED', refusal='EXAMPLES_DIFFER_IN_ARITY', basis='ASSOCIATION')
    if len(xs[0]) not in (1, 2):
        return repair._result(task, 'NONE', basis='ASSOCIATION', refusal='ARITY_NOT_COVERED',
                              note_association='association covers one- and two-argument functions only')
    found, s, order = search(task, lib, budget, time_budget)
    tg, survivors, vrej = verify(task, lib, found)
    ranked, inputs, fns, cinfo, answerer, asked, rejected, confirmed, hubs = settle(
        tg, survivors, oracle, deadline=time.monotonic() + max(30.0, time_budget / 2))
    if s.exhausted or (cinfo or {}).get('unclustered'):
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
    log = {'evaluations': s.evals, 'budget': budget, 'budget_exhausted': s.exhausted,
           'seconds': round(time.monotonic() - t0, 2), 'candidates_matching_examples': len(found),
           'verified': len(survivors), 'verify_rejected': vrej[:20], **(cinfo or {})}
    coin = {'state': 'NOT_APPLICABLE'}
    if verdict == 'SINGLE' and scramble:
        _, rs, _ = search(task, lib, budget, time_budget, record=True)
        coin = coincidence.permutation_test(task, rs.vectors, rs.exhausted)
    extra = {'basis': 'ASSOCIATION', 'answerer': answerer, 'hubs': hubs,
             'eligibility': 'ELIGIBLE_FOR_EXTERNAL_CHECK' if verdict == 'SINGLE' else 'NOT_ELIGIBLE',
             'coincidence': coin, 'claim': coincidence.claim(verdict, coin),
             'library_state': lib.state(),
             'ledger': s.ledger.autopsy(), 'target_fingerprint': {k: v for k, v in s.tfp.items() if k != 'wl'},
             'search_order_top': [{'entry': e['qual'], 'order_score': sc} for sc, e in order[:10]],
             'search_order_note': 'Ordering only. Every candidate within the budget is tried whatever its score.'}
    if verdict == 'INCOMPLETE':
        extra['refusal'] = 'ASSOCIATION_BUDGET_EXHAUSTED'
    return repair._result(tg, verdict, ranked, len(survivors), inputs, questions, asked, confirmed, rejected,
                          log, **extra)

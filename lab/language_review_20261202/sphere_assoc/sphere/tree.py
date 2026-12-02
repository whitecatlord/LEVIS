"""Spheres: a problem split into stages, each with its own numbers and rules, checked against each other at the seams.

A parent sphere has a table (inputs -> expected outputs). It is split into an
ordered pipeline of child stages. Each child may carry rules about what it
accepts (preconditions) and what it returns. Running the parent's numbers
through the pipeline gives the value at every seam, so:

  locate()   finds the first seam where a child's rule is broken or the final
             numbers come out wrong: that is where the open region is;
  fill_gap() rebuilds a missing stage at that seam from the numbers up
             (enumerate.py), keeping only stages whose output the next child's
             rules accept and whose pipeline reproduces the parent's numbers;
  rollup()   gives the parent one of the five states from its children.

Rules declared by the decomposer are claims, not proofs: a sibling's rule
rejecting a candidate is evidence about the candidate, not about the rule.
"""
from dataclasses import dataclass, field

from . import enumerate as en
from . import numbers
from . import run

STATES = ('SUPPORTED', 'PARTIAL', 'FLOATING', 'ISOLATED', 'WRONG_REJECTED')


@dataclass
class Sphere:
    name: str
    fn: object = None
    rules: list = field(default_factory=list)   # [(rule_name, predicate(value) -> bool)] on the stage's input
    status: str = 'FLOATING'
    evidence: list = field(default_factory=list)


def run_pipeline(stages, value):
    seams = [value]
    for st in stages:
        value = st.fn(value)
        seams.append(value)
    return seams


def locate(stages, table):
    """Return (state, report). report names the first broken seam, or confirms all numbers."""
    for k, (inp, expected) in enumerate(table):
        try:
            seams = run_pipeline(stages, inp)
        except Exception as e:
            return 'PARTIAL', {'example': k, 'seam': None, 'why': f'raised {type(e).__name__}'}
        for pos, st in enumerate(stages):
            for rname, pred in st.rules:
                try:
                    held = bool(pred(seams[pos]))
                except Exception as e:
                    # a rule that cannot be checked is not a rule that held
                    return 'PARTIAL', {'example': k, 'seam': pos, 'before': st.name, 'rule': rname,
                                       'rule_raised': type(e).__name__,
                                       'why': f'rule "{rname}" of {st.name} raised {type(e).__name__}'}
                if not held:
                    return 'PARTIAL', {'example': k, 'seam': pos, 'before': st.name, 'rule': rname,
                                       'value_at_seam': seams[pos],
                                       'why': f'{st.name} received a value its rule "{rname}" refuses'}
        if run.loose(seams[-1]) != run.loose(expected):
            return 'PARTIAL', {'example': k, 'seam': len(stages), 'why': 'final numbers differ',
                               'got': seams[-1], 'expected': expected}
    return 'SUPPORTED', {'why': 'every seam rule held and every example reproduced'}


def fill_gap(stages, table, position, max_size=3, consts=en.DEFAULT_CONSTS):
    """Candidates for a new stage inserted before stages[position], rebuilt from the seam numbers."""
    if not isinstance(position, int) or not 0 <= position <= len(stages):
        return [], [{'refused': 'POSITION_OUT_OF_RANGE', 'position': position, 'stages': len(stages)}]
    if not table:
        return [], []
    seam_inputs = []
    for inp, _ in table:
        try:
            seam_inputs.append(run_pipeline(stages[:position], inp)[-1])
        except Exception as e:
            return [], [{'refused': 'SEAM_RAISED', 'raised': type(e).__name__}]
    envs = [{'x': v} for v in seam_inputs]
    found, rejected = [], []
    for src, size, vec in en.enumerate_exprs(envs, consts, max_size):
        if src == 'x':
            continue
        stage = Sphere(f'new<{src}>', fn=_compile_stage(src))
        trial = stages[:position] + [stage] + stages[position:]
        state, rep = locate(trial, table)
        if state == 'SUPPORTED':
            found.append({'stage': src, 'size': size})
        elif rep.get('rule'):
            rejected.append({'stage': src, 'refused_by': rep['before'], 'rule': rep['rule']})
    return found, rejected


class StageTimeout(Exception):
    pass


def _compile_stage(src):
    code = run.compile_expr(src)

    def stage(x):
        try:
            return run.eval_limited(code, {'x': x})
        except run.StepLimit:
            raise StageTimeout()
    return stage


def disagreement(stage_srcs, table):
    """Group surviving stages by behaviour on edge inputs; return the simplest input that splits the top two."""
    inputs = [args[0] for args in numbers.edge_inputs([[inp] for inp, _ in table])]
    groups = {}
    for src in stage_srcs:
        fn = _compile_stage(src)
        sig = []
        for x in inputs:
            try:
                sig.append(repr(fn(x)))
            except Exception as e:
                sig.append('err:' + type(e).__name__)
        groups.setdefault(tuple(sig), []).append(src)
    reps = [g[0] for g in groups.values()]
    if len(reps) < 2:
        return reps, None
    fa, fb = _compile_stage(reps[0]), _compile_stage(reps[1])

    def differ(args):
        def out(f):
            try:
                return repr(f(args[0]))
            except Exception as e:
                return 'err:' + type(e).__name__
        return out(fa) != out(fb)
    start = next(([x] for x in inputs if differ([x])), None)
    return reps, (numbers.shrink(start, differ) if start else None)


def rollup(children):
    states = [c.status for c in children]
    if states and all(s == 'SUPPORTED' for s in states):
        return 'SUPPORTED'
    if any(s == 'SUPPORTED' for s in states):
        return 'PARTIAL'
    return 'FLOATING'

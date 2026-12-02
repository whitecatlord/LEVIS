"""The task pool for the collision rotation, built by the rule in FORECAST_BEFORE_RUN.md. Seeded; no choices by hand.

Each task: {'id', 'name', 'source', 'examples', 'globals', 'group', 'family', 'core', 'twist', 'fresh', 'gold_fresh'}.
'fresh' and 'gold_fresh' are never shown to the search; they are the truth used to score proposals.
"""
import math
import operator
import random
import statistics

SEED = 20261202
N_EXAMPLES = 8
N_FRESH = 20

CORES = {
    'builtins.len': len, 'builtins.max': max, 'builtins.min': min, 'builtins.sum': sum, 'math.prod': math.prod,
    'operator.length_hint': operator.length_hint, 'statistics.median_high': statistics.median_high,
    'statistics.median_low': statistics.median_low, 'statistics.mode': statistics.mode,
}
# (name, twist, the proposal the vocabulary could name: (a, b) for e = a*y + b, or None if it has no word for it)
TWISTS = [
    ('Y_PLUS_5', lambda y: y + 5, (1, 5)),
    ('2Y_PLUS_3', lambda y: 2 * y + 3, (2, 3)),
    ('Y_MINUS_4', lambda y: y - 4, (1, -4)),
    ('Y_SQUARED_PLUS_1', lambda y: y * y + 1, None),
    ('MINUS_2Y_PLUS_1', lambda y: -2 * y + 1, (-2, 1)),
    ('Y_HALVED_DOWN', lambda y: y // 2, None),
]
FAMILIES = 6
MEMBERS = 3
NOISE = 6
LOWINFO = 3


def _inputs(rng, n):
    return [[rng.randint(-5, 9) for _ in range(rng.randint(1, 7))] for _ in range(n)]


def _task(tid, rule, rng, **meta):
    xs = _inputs(rng, N_EXAMPLES)
    fresh = _inputs(rng, N_FRESH)
    return {'id': tid, 'name': tid, 'source': f'def {tid}(xs):\n    return 0\n',
            'examples': [{'args': [x], 'expected': {'value': rule(x)}} for x in xs], 'globals': {},
            'fresh': fresh, 'gold_fresh': [rule(x) for x in fresh], **meta}


def build():
    pick = random.Random(SEED)
    cores = pick.sample(sorted(CORES), FAMILIES)
    tasks = []
    for f in range(FAMILIES):
        core_name, (tw_name, tw, named) = cores[f], TWISTS[f]
        core = CORES[core_name]
        for m in range(MEMBERS):
            tid = f'fam{f + 1}_m{m + 1}'
            rng = random.Random(f'{SEED}:{tid}')
            tasks.append(_task(tid, lambda x, c=core, t=tw: t(c(x)), rng, group='FAMILY', family=f + 1,
                               core=core_name, twist=tw_name, vocabulary_names_it=named))
    for k in range(NOISE):
        tid = f'noise{k + 1}'
        rng = random.Random(f'{SEED}:{tid}')
        ans = random.Random(f'{SEED}:{tid}:answers')
        tasks.append(_task(tid, lambda x, a=ans: a.randint(0, 20), rng, group='NOISE', family=None, core=None,
                           twist=None, vocabulary_names_it=None))
    for k in range(LOWINFO):
        tid = f'lowinfo{k + 1}'
        rng = random.Random(f'{SEED}:{tid}')
        tasks.append(_task(tid, lambda x: 1 if max(x) > 0 else 0, rng, group='LOWINFO', family=None, core=None,
                           twist='ONE_IF_MAX_POSITIVE', vocabulary_names_it=None))
    return tasks

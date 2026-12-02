"""Faces in clouds: is a SINGLE more than the search's own flexibility?

The move, in the operator's words: keep the inputs, scramble which answer goes with which input, and look
again. A search rich enough to "explain" a scrambled pairing would have found a pattern in anything, so a
pattern it finds in the real pairing is weak evidence of a rule.

Exact version (association stages). The candidates the search tries do not depend on the expected answers
(ordering does, but within the budget every candidate is tried, and the recording run always runs phase B).
So one recording run gives V, every answer pattern the search can produce on these inputs. For each
distinct re-pairing of the answers (all of them up to 8 examples, a fixed sample above), ask whether its
pattern is in V. The fraction that is in V is a permutation p-value (Fisher 1935; Good, Permutation Tests,
2005):

    p = #{pairings the search can fit} / #{distinct pairings}        (the real pairing counts in both)

Guarantee: if the answers are noise (exchangeable given the inputs), P(a fit that is reported as
UNLIKELY_BY_CHANCE) <= ALPHA. Four examples have at most 24 pairings, so p can never drop below 1/24 and
four examples can never rule chance out at ALPHA = 0.01. That is the honest arithmetic, not a defect.

States:
  UNLIKELY_BY_CHANCE     complete V, p <= ALPHA.
  NOT_RULED_OUT          p > ALPHA (with a partial V too: a partial V only undercounts fits).
  SCRAMBLE_INCOMPLETE    V is partial (budget or time ran out) and p <= ALPHA on what was seen: no claim.
  NOT_CHECKABLE          fewer than two different answers, so no re-pairing changes anything.

Re-run version (sphere SINGLEs, whose search is frozen v1.2 code and cannot record V): re-run the sphere on
up to SCRAMBLES derangements. Any fit gives NOT_RULED_OUT; none gives SCRAMBLES_DID_NOT_FIT with the 95%
upper bound on the fit rate, 1 - 0.05**(1/k). Weaker, and labelled as such.
V1_2 (Codex, N10): before any re-run, count the distinct pairings (n! over the repeats of each answer). If one
in that many is still above ALPHA, no search, however perfect, could rule chance out, so the state is
NOT_RULED_OUT without re-running. V1_1 called a two-example task SCRAMBLES_DID_NOT_FIT after its one swap.

The coincidence state never changes a verdict or an eligibility. A SINGLE whose chance is NOT_RULED_OUT is
exactly what an external check exists for; it is never adopted, and the record says which claim it makes.
"""
import hashlib
import itertools
import math
import random
import time
from collections import Counter
from fractions import Fraction

from sphere import run

ALPHA = 0.01             # JUDGMENT, pinned in A0B with the code
EXACT_UP_TO = 8          # all n! pairings up to 8 value examples (40,320)
SAMPLE = 5000            # pairings sampled above that (deterministic per task)
SCRAMBLES = 6            # sphere re-run version (JUDGMENT, pinned in A0B)
SCRAMBLE_SECONDS = 60.0


def vkey(kind, val):
    """One example's answer as a comparable key: strict about type (True is not 1, 4.0 is not 4)."""
    if kind == 'ok':
        return ('ok', run.canon(run.loose(val)))
    if kind == 'err':
        return ('err', val)
    return (kind,)


def _expected_keys(task):
    keys, idx = [], []
    for i, e in enumerate(task['examples']):
        exp = e['expected']
        if 'value' in exp and 'error' not in exp:     # flags such as "unchanged" travel with the example
            keys.append(vkey('ok', exp['value']))
            idx.append(i)
        elif 'error' in exp:
            keys.append(('err', exp['error']))
        else:
            keys.append(('other', run.canon(exp)))
    return keys, idx


def permutation_test(task, vectors, partial, alpha=ALPHA):
    keys, idx = _expected_keys(task)
    vals = [keys[i] for i in idx]
    if len(set(vals)) < 2:
        return {'state': 'NOT_CHECKABLE', 'method': 'ALL_PAIRINGS', 'why': 'fewer than two different answers'}

    def tup(perm):
        k = list(keys)
        for j, p in enumerate(perm):
            k[idx[j]] = vals[p]
        return tuple(k)

    real = tuple(keys)
    if len(idx) <= EXACT_UP_TO:
        pairings = {tup(p) for p in itertools.permutations(range(len(idx)))}
        method = 'ALL_PAIRINGS'
    else:
        seed = int(hashlib.sha256(run.canon(task['examples']).encode()).hexdigest()[:12], 16)
        rng = random.Random(seed)
        pairings = [real]
        for _ in range(SAMPLE):
            perm = list(range(len(idx)))
            rng.shuffle(perm)
            pairings.append(tup(perm))
        method = f'SAMPLED_{SAMPLE}_PAIRINGS'
    total = len(pairings)
    fits = sum(1 for t in pairings if t != real and t in vectors) + 1      # the real pairing was fitted
    p = fits / total
    if p > alpha:
        state = 'NOT_RULED_OUT'
    elif partial:
        state = 'SCRAMBLE_INCOMPLETE'
    else:
        state = 'UNLIKELY_BY_CHANCE'
    return {'state': state, 'method': method, 'p': round(p, 6), 'alpha_JUDGMENT': alpha,
            'pairings': total, 'pairings_fitted': fits, 'smallest_possible_p': round(1 / total, 6),
            'patterns_the_search_can_make': len(vectors), 'search_complete': not partial,
            'note': 'Same inputs, answers re-paired. p is the share of pairings this search could also '
                    'explain. On noise, a fit is reported UNLIKELY_BY_CHANCE at most ALPHA of the time.'}


def claim(verdict, coin):
    if verdict != 'SINGLE':
        return None
    return {'UNLIKELY_BY_CHANCE': 'ONE_RULE_FITS_AND_CHANCE_IS_UNLIKELY',
            'NOT_RULED_OUT': 'ONE_RULE_FITS_BUT_CHANCE_IS_NOT_RULED_OUT',
            'SCRAMBLES_DID_NOT_FIT': 'ONE_RULE_FITS_AND_A_FEW_SCRAMBLES_DID_NOT'}.get(
        coin.get('state'), 'ONE_RULE_FITS_CHANCE_UNCHECKED')


# ---------------------------------------------------------------- re-run version, for the frozen sphere
def _derangement_impossible(keys):
    """A re-pairing that moves every answer exists unless one answer fills more than half the examples
    (Hall's marriage theorem on the multiset of answers)."""
    from collections import Counter
    return max(Counter(keys).values()) * 2 > len(keys)


def scrambles(task, k=SCRAMBLES):
    """Derangements of the answers: every value example gets an answer different from its own.
    Up to 8 examples: lexicographic order. Above that, seeded shuffles (seed: the examples themselves), because
    lexicographic order only reshuffles the tail and never moves every answer (stupid attack Z15)."""
    keys, idx = _expected_keys(task)
    vals = [task['examples'][i]['expected']['value'] for i in idx]
    vk = [keys[i] for i in idx]
    if len(set(vk)) < 2 or _derangement_impossible(vk):
        return []
    n = len(idx)
    if n <= EXACT_UP_TO:
        perms = itertools.permutations(range(n))
    else:
        seed = int(hashlib.sha256(run.canon(task['examples']).encode()).hexdigest()[:12], 16)
        rng = random.Random(seed)

        def _shuffles():
            for _ in range(200 * k):
                pm = list(range(n))
                rng.shuffle(pm)
                yield pm
        perms = _shuffles()
    out, seen = [], {tuple(vk)}
    for perm in perms:
        if len(out) >= k:
            break
        if any(vk[p] == vk[j] for j, p in enumerate(perm)):
            continue
        kk = tuple(vk[p] for p in perm)
        if kk in seen:
            continue
        seen.add(kk)
        exs = [dict(e) for e in task['examples']]
        for j, p in enumerate(perm):
            exs[idx[j]] = dict(exs[idx[j]], expected=dict(exs[idx[j]]['expected'], value=vals[p]))
        out.append(dict(task, examples=exs, id=f"{task.get('id')}~scramble{len(out) + 1}"))
    return out


def distinct_pairings(keys):
    """How many different ways the answers can be dealt to the examples: n! / (product of repeats!)."""
    out = math.factorial(len(keys))
    for c in Counter(keys).values():
        out //= math.factorial(c)
    return out


def rerun_check(task, fits, k=SCRAMBLES, seconds=SCRAMBLE_SECONDS, alpha=ALPHA):
    """fits(scrambled_task, seconds_left) -> True (fitted), False (searched to the end) or None (unfinished)."""
    keys, idx = _expected_keys(task)
    vk = [keys[i] for i in idx]
    total = distinct_pairings(vk)
    sc = scrambles(task, k)
    if sc and Fraction(1, total) > Fraction(str(alpha)):
        return {'state': 'NOT_RULED_OUT', 'method': 'COUNTED_PAIRINGS', 'pairings': total,
                'smallest_possible_p': round(1 / total, 6), 'alpha_JUDGMENT': alpha,
                'why': f'only {total} different pairings exist, so even a perfect search could not get p below '
                       f'1/{total}, which is above alpha'}
    if not sc:
        why = ('fewer than two different answers' if len(set(vk)) < 2 else
               'one answer fills more than half the examples, so no re-pairing moves every answer'
               if _derangement_impossible(vk) else 'no derangement found within the attempt limit')
        return {'state': 'NOT_CHECKABLE', 'method': 'RERUN', 'why': why}
    t_end = time.monotonic() + seconds
    fitted, unfinished, tried = [], 0, 0
    for s in sc:
        left = t_end - time.monotonic()
        if left <= 1.0:
            unfinished += len(sc) - tried
            break
        tried += 1
        r = fits(s, left)
        if r is True:
            fitted.append(s['id'])
            break
        if r is None:
            unfinished += 1
    if fitted:
        state = 'NOT_RULED_OUT'
    elif unfinished:
        state = 'SCRAMBLE_INCOMPLETE'
    else:
        state = 'SCRAMBLES_DID_NOT_FIT'
    out = {'state': state, 'method': f'RERUN_{tried}_DERANGEMENTS', 'scrambles_tried': tried, 'fitted': fitted,
           'unfinished': unfinished, 'pairings': total}
    if state == 'SCRAMBLES_DID_NOT_FIT':
        out['fit_rate_upper_95'] = round(1 - 0.05 ** (1 / tried), 3)
        out['note'] = 'A few re-runs only bound how often the sphere fits noise here; this is not a p-value.'
    return out

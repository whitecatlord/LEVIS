"""Tests for the associative layer. Every negative check has a paired positive witness.

    python -I test_assoc.py

The tasks here were written by Claude from library parts, so they test MECHANICS only. They are
contaminated by construction and are never evidence that association transfers across disciplines;
that is A1 and A2, on targets Codex writes blind.
"""
import copy
import itertools
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assoc import a1, basis, custody, engine, fingerprint, library, plaindata, seams, transfer  # noqa: E402
from sphere import repair, run, tree  # noqa: E402

SEED, EXCLUDED = library.build_seed()


def lib(**kw):
    return library.Library(SEED, **kw)


def mk(name, src, rows, arity=1):
    exs = []
    for args, v in rows:
        exs.append({'args': [args] if arity == 1 else list(args), 'expected': {'value': v}})
    return {'id': name, 'name': name, 'source': src, 'examples': exs, 'globals': {}}


def wit(src, name, inputs):
    """An honest answerer transcript on the given inputs (what the engine builds from the answerer)."""
    ns = {}
    exec(src, ns)
    return {'by': 'ANSWERER', 'transcript': [{'input': list(a), 'expected': {'value': ns[name](*copy.deepcopy(a))}}
                                             for a in inputs]}


def reps(res):
    return [g['rep_where'] for g in res['groups']]


def all_sources(res):
    return ' '.join(g['rep_source'] for g in res['groups'])


class Basis(unittest.TestCase):
    def test_d4_is_a_closed_group_of_eight_with_inverses(self):
        g = [[1, 2], [3, 4]]
        images = {k: run.canon(f(g)) for k, f in basis.D4.items()}
        self.assertEqual(len(set(images.values())), 8)
        for a, fa in basis.D4.items():
            for b, fb in basis.D4.items():
                self.assertIn(run.canon(fb(fa(g))), set(images.values()))
            self.assertEqual(basis.D4[basis.D4_INVERSE[a]](fa(g)), g)

    def test_d4_refuses_ragged_and_haskell_transpose_skips_missing(self):
        with self.assertRaises(basis.NotApplicable):
            basis.d4_tr([[1, 2], [3]])
        self.assertEqual(basis.hs_transpose([[1, 2, 3], [4, 5], [6]]), [[1, 4, 6], [2, 5], [3]])
        self.assertEqual(basis.d4_tr([[1, 2], [3, 4]]), [[1, 3], [2, 4]])

    def test_list_adapters_keep_their_container(self):
        self.assertEqual((basis.hs_reverse('abc'), basis.hs_sort((3, 1)), basis.hs_nub([2, 1, 2])),
                         ('cba', (1, 3), [2, 1]))

    def test_basis_is_exactly_the_rule(self):
        self.assertEqual(basis.BASIS_NAMES, sorted(
            ['identity', 'hs_map', 'hs_flip', 'hs_reverse', 'hs_sort', 'hs_nub', 'hs_transpose'] +
            ['d4_' + k for k in ('r90', 'r180', 'r270', 'fh', 'fv', 'tr', 'atr')]))


class Library(unittest.TestCase):
    def test_seed_rule_is_deterministic_and_keeps_capabilities_out(self):
        s2, x2 = library.build_seed()
        self.assertEqual(library.seed_digest(SEED, EXCLUDED), library.seed_digest(s2, x2))
        for q, why in (('builtins.eval', 'CAPABILITY'), ('builtins.open', 'CAPABILITY'),
                       ('builtins.hash', 'NOT_DETERMINISTIC_ACROSS_PROCESSES'),
                       ('itertools.permutations', 'GROWS_TOO_FAST'), ('operator.is_', 'IDENTITY_NOT_VALUE')):
            self.assertEqual(EXCLUDED[q], why, q)
        quals = {e['qual'] for e in SEED}
        self.assertIn('statistics.median', quals)                          # positive witness
        self.assertNotIn('statistics.Counter', quals)                      # re-export, counted at home
        self.assertNotIn('itertools.groupby', quals)                       # hides iterators in its output

    def test_guard_caps_inputs_and_outputs(self):
        s = next(e for e in SEED if e['qual'] == 'builtins.sum')['fn']
        self.assertEqual(s([1, 2, 3]), 6)
        with self.assertRaises(run.StepLimit):
            s(list(range(library.LEN_ARG_CAP + 1)))
        comb = next(e for e in SEED if e['qual'] == 'itertools.combinations')['fn']
        self.assertEqual(len(comb([1, 2, 3, 4], 2)), 6)
        with self.assertRaises(run.StepLimit):
            comb(list(range(40)), 20)

    def test_learning_needs_confirmation_to_have_influence(self):
        L = lib()
        r = L.learn('tri', 'def tri(n):\n    return n * (n + 1) // 2\n', 1, {'task': 't'}, None)
        self.assertEqual(r['status'], 'UNCONFIRMED')
        self.assertNotIn(r['admitted'], [e['id'] for e in L.entries()])
        tri = 'def tri(n):\n    return n * (n + 1) // 2\n'
        r2 = L.learn('tri', tri, 1, {'task': 't', 'example_inputs': [[1], [2]]}, wit(tri, 'tri', [[7], [9]]))
        self.assertEqual(r2['status'], 'CONFIRMED')
        self.assertIn(r2['admitted'], [e['id'] for e in L.entries()])
        self.assertIn(r['admitted'], [e['id'] for e in lib(allow_unconfirmed=True).entries()] + [r['admitted']])

    def test_learning_refuses_unsafe_mutating_and_self_confirmed(self):
        L = lib()
        conf = {'by': 'ANSWERER', 'agreed': 3, 'disagreed': 0}
        self.assertEqual(L.learn('f', "def f(x):\n    m = __import__('os')\n    return x\n", 1, {}, conf)['refused'],
                         'UNSAFE_SOURCE')
        self.assertEqual(L.learn('f', 'def f(xs):\n    xs.sort()\n    return xs\n', 1, {}, conf)['refused'],
                         'MUTATES_INPUT')
        self.assertEqual(L.learn('f', 'def f(x):\n    return x\n', 1, {'learned_from_library_only': True},
                                 conf)['refused'], 'SELF_CONFIRMATION')
        self.assertIn('admitted', L.learn('f', 'def f(x):\n    return x\n', 1, {}, conf))

    def test_learned_log_is_hash_chained_and_tampering_is_refused(self):
        d = Path(tempfile.mkdtemp())
        log = d / 'learned.jsonl'
        L = lib(log_path=log)
        conf = {'by': 'ANSWERER', 'agreed': 2, 'disagreed': 0}
        L.learn('tri', 'def tri(n):\n    return n * (n + 1) // 2\n', 1, {'task': 'a'}, conf)
        L.learn('sq', 'def sq(n):\n    return n * n\n', 1, {'task': 'b'}, conf)
        self.assertEqual(len(lib(log_path=log).learned), 2)
        lines = log.read_text(encoding='utf-8').splitlines()
        rec = json.loads(lines[0])
        rec['source'] = 'def tri(n):\n    return n\n'
        log.write_text(json.dumps(rec, sort_keys=True) + '\n' + lines[1] + '\n', encoding='utf-8')
        with self.assertRaises(library.LedgerTampered):
            lib(log_path=log)
        log.write_text(lines[1] + '\n', encoding='utf-8')                  # an entry deleted, the rest intact
        with self.assertRaises(library.LedgerTampered):
            lib(log_path=log)
        log.write_text(lines[1] + '\n' + lines[0] + '\n', encoding='utf-8')  # entries reordered
        with self.assertRaises(library.LedgerTampered):
            lib(log_path=log)


class Transfer(unittest.TestCase):
    L = lib()

    def test_finds_mapped_and_reoriented_forms(self):
        rowmax = mk('rowmax', 'def rowmax(g):\n    return g[0]\n',
                    [([[1, 5], [7, 2]], [5, 7]), ([[0, 0, 9], [4, 4, 1], [3, 8, 8]], [9, 4, 8])])
        self.assertIn('identity>map builtins.max', reps(transfer.transfer(rowmax, self.L)))
        colsum = mk('colsum', 'def colsum(g):\n    return g[0]\n',
                    [([[1, 2], [3, 4]], [4, 6]), ([[1, 0, 2], [5, 5, 5]], [6, 5, 7])])
        self.assertIn('map builtins.sum', ' '.join(reps(transfer.transfer(colsum, self.L))))

    def test_twins_that_agree_on_the_examples_are_kept_so_no_false_single(self):
        mid = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2), ([9, 4, 7, 1, 5], 5), ([2, 8, 6], 6)])
        res = transfer.transfer(mid, self.L)
        self.assertEqual(res['verdict'], 'AMBIGUOUS')
        r = ' '.join(reps(res))
        for q in ('statistics.median', 'statistics.median_low', 'statistics.median_high'):
            self.assertIn(q, r)
        self.assertTrue(res['questions'])

    def test_scalars_keep_their_type(self):
        t = mk('tot', 'def tot(xs):\n    return xs[0]\n', [([1, 2, 3], 6), ([4, 4], 8)])
        res = transfer.transfer(t, self.L)
        src = all_sources(res)
        self.assertIn('L_builtins_sum', src)                         # positive witness
        self.assertNotIn('L_math_fsum', src)                         # 6.0 is not 6
        self.assertNotIn('L_statistics_fsum', src)

    def test_chain_of_two_only_when_nothing_simpler_fits(self):
        t = mk('absum', 'def absum(xs):\n    return sum(xs)\n', [([1, -5], 4), ([2, 3], 5), ([-7, 1, 1], 5)])
        res = transfer.transfer(t, self.L)
        self.assertIn('L_builtins_abs(L_builtins_sum(xs))', all_sources(res))
        plain = mk('tot', 'def tot(xs):\n    return 0\n', [([1, 2, 3], 6), ([4, 4], 8)])
        self.assertNotIn('L_builtins_abs(', all_sources(transfer.transfer(plain, self.L)))   # phase A won

    def test_one_example_is_never_single(self):
        t = mk('one', 'def one(xs):\n    return xs[0]\n', [([3, 1, 2], 2)])
        self.assertNotEqual(transfer.transfer(t, self.L)['verdict'], 'SINGLE')

    def test_no_structure_gives_none_not_a_forced_fit(self):
        t = mk('noise', 'def noise(xs):\n    return 0\n',
               [([3, 1, 2], 17), ([5], -4), ([2, 2], 99), ([0, 7, 1, 4], 23), ([9, 9, 9], 1), ([1, 2], 50)])
        res = transfer.transfer(t, self.L)
        self.assertEqual(res['verdict'], 'NONE')
        self.assertEqual(res['groups'], [])
        self.assertGreater(sum(res['ledger']['reasons'].values()), 0)

    def test_running_out_of_budget_is_incomplete(self):
        rowmax = mk('rowmax', 'def rowmax(g):\n    return g[0]\n', [([[1, 5], [7, 2]], [5, 7])])
        res = transfer.transfer(rowmax, self.L, budget=10)
        self.assertEqual((res['verdict'], res['refusal']), ('INCOMPLETE', 'ASSOCIATION_BUDGET_EXHAUSTED'))

    def test_shape_order_only_reorders(self):
        t = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2), ([4, 1, 3, 2], 2.5), ([9, 4, 7, 1, 5], 5)])
        a = transfer.transfer(t, self.L)
        b = transfer.transfer(t, library.Library(list(reversed(SEED))))
        self.assertEqual((a['verdict'], a['behavior_groups'], a['survivors']),
                         (b['verdict'], b['behavior_groups'], b['survivors']))

    def test_names_never_matter(self):
        rng = random.Random(7)
        names = [f'X{i}' for i in range(len(SEED))]
        rng.shuffle(names)
        renamed = []
        for e, n in zip(SEED, names):
            e2 = dict(e, qual=n, id='L_' + n, doc='')
            renamed.append(e2)
        t = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2), ([4, 1, 3, 2], 2.5), ([9, 4, 7, 1, 5], 5)])
        a = transfer.transfer(t, self.L)
        b = transfer.transfer(t, library.Library(renamed))
        self.assertEqual((a['verdict'], a['behavior_groups'], a['survivors']),
                         (b['verdict'], b['behavior_groups'], b['survivors']))

    def test_two_argument_targets_and_flip(self):
        t = mk('sub', 'def sub(a, b):\n    return a + b\n', [((5, 2), -3), ((1, 4), 3), ((10, 0), -10)], arity=2)
        res = transfer.transfer(t, self.L)
        self.assertTrue(any(r.startswith('flip operator.') and r.endswith('sub') for r in reps(res)), reps(res))
        self.assertEqual(res['verdict'], 'SINGLE')

    def test_three_arguments_are_named_not_covered(self):
        t = mk('f', 'def f(a, b, c):\n    return a\n', [((1, 2, 3), 6)], arity=3)
        res = transfer.transfer(t, self.L)
        self.assertEqual((res['verdict'], res['refusal']), ('NONE', 'ARITY_NOT_COVERED'))

    def test_ledger_points_at_a_two_part_explanation(self):
        t = mk('pick', 'def pick(xs):\n    return xs[0]\n',
               [([1, 5, 3], 5), ([4, 2], 2), ([7, 1, 9], 9), ([6, 8], 6)])
        res = transfer.transfer(t, self.L)
        pairs = res['ledger']['two_part_explanations']
        self.assertTrue(any(('max' in p['first'] and 'min' in p['second']) or
                            ('min' in p['first'] and 'max' in p['second']) for p in pairs), pairs)


class Engine(unittest.TestCase):
    def test_sphere_verdicts_are_untouched(self):
        t = mk('inc', 'def inc(x):\n    return x - 1\n', [(1, 2), (5, 6), (0, 1)])
        base = repair.repair(t)
        res = engine.associate(t, lib(), check_custody=False)
        self.assertNotEqual(base['verdict'], 'NONE')
        self.assertEqual((res['verdict'], reps(res)), (base['verdict'], reps(base)))
        self.assertEqual(res['association']['state'], 'NOT_RUN')
        self.assertIn('library_state', res)
        if res['verdict'] == 'SINGLE':
            self.assertIn(res['coincidence']['method'][:5], ('RERUN', 'ALL_P', 'COUNT'))   # beside, not instead
            self.assertEqual(res['coincidence']['state'], 'NOT_RULED_OUT')     # three examples: 6 pairings (V1_2)

    def test_association_speaks_only_where_the_numbers_are_silent(self):
        t = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2), ([4, 1, 3, 2], 2.5), ([9, 4, 7, 1, 5], 5)])
        self.assertEqual(repair.repair(t)['verdict'], 'NONE')
        res = engine.associate(t, lib(), check_custody=False)
        self.assertEqual((res['base_verdict'], res['association']['state']), ('NONE', 'RAN'))
        self.assertIn('statistics.median', ' '.join(reps(res)))

    def test_site_association_one_level_down(self):
        src = 'def dev(xs):\n    m = xs[0]\n    return [x - m for x in xs]\n'
        t = mk('dev', src, [([3, 1, 2], [1, -1, 0]), ([5, 9, 1], [0, 4, -4]),
                            ([1, 3, 5, 7], [-3.0, -1.0, 1.0, 3.0])])
        res = engine.associate(t, lib(), check_custody=False)
        self.assertEqual(res['association']['stage'], 'SITE')
        self.assertIn('L_statistics_median(xs)', all_sources(res))
        if res['verdict'] == 'SINGLE':                       # three examples: at most 6 pairings, never ruled out
            self.assertEqual(res['coincidence']['state'], 'NOT_RULED_OUT')

    def test_site_association_runs_for_three_arguments_too(self):
        src = 'def dev3(xs, a, b):\n    m = xs[0]\n    return [x - m + a * b for x in xs]\n'
        t = mk('dev3', src, [(([3, 1, 2], 0, 5), [1, -1, 0]), (([5, 9, 1], 1, 0), [0, 4, -4]),
                             (([1, 3, 5, 7], 2, 1), [-1.0, 1.0, 3.0, 5.0]), (([4, 8, 6], 3, 2), [4, 8, 6]),
                             (([10, 0, 20], 4, 4), [16, 6, 26])], arity=3)
        res = engine.associate(t, lib(), check_custody=False)
        self.assertEqual(res['association']['stage'], 'SITE')
        self.assertIn('L_statistics_median(xs)', all_sources(res))

    def test_association_record_names_every_stage_it_ran(self):
        t = mk('noise', 'def noise(xs):\n    return xs\n', [([4, 1], 17), ([2, 8, 3], -6), ([9], 40)])
        res = engine.associate(t, lib(), check_custody=False)
        self.assertEqual(res['verdict'], 'NONE')
        self.assertEqual([r['stage'] for r in res['association']['ran']], ['WHOLE_FUNCTION', 'SITE'])
        self.assertTrue(all(r['verdict'] == 'NONE' for r in res['association']['ran']))

    def test_learned_sphere_is_used_later(self):
        L = lib()
        tri = 'def tri(n):\n    return n * (n + 1) // 2\n'
        L.learn('tri', tri, 1, {'task': 'a', 'example_inputs': [[1]]}, wit(tri, 'tri', [[7], [9]]))
        t = mk('tris', 'def tris(xs):\n    return xs\n', [([1, 2, 3], [1, 3, 6]), ([4, 0], [10, 0])])
        self.assertIn('L_learned_1_tri', all_sources(transfer.transfer(t, L)))
        self.assertNotIn('L_learned', all_sources(transfer.transfer(t, lib())))     # positive witness

    def test_engine_learns_only_from_single(self):
        L = lib()
        amb = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([2, 3, 1], 2), ([9, 5, 7, 1, 4], 5), ([6, 2, 8], 6),
                                                          ([7, 3, 5], 5), ([1, 4, 9], 4)])
        r = engine.associate(amb, L, learn=True, check_custody=False)
        self.assertEqual((r['base_verdict'], r['verdict']), ('NONE', 'AMBIGUOUS'))
        self.assertFalse(r['learning']['learned'])
        self.assertEqual(L.learned, [])


class Seams(unittest.TestCase):
    def test_tree_seam_filled_by_association_when_the_dsl_cannot(self):
        neg = tree.Sphere('neg', fn=lambda v: -v)
        table = [([3, 1, 2], -2), ([9, 4, 7], -7), ([5, 1, 8, 2, 6], -5)]
        self.assertEqual(tree.fill_gap([neg], table, 0)[0], [])
        found, _, info = seams.fill_gap([neg], table, 0, lib())
        self.assertTrue(any('statistics.median' in f['stage'] for f in found), found)
        self.assertFalse(info['incomplete'])
        self.assertEqual(seams.fill_gap([neg], table, 7, lib())[1][0]['refused'], 'POSITION_OUT_OF_RANGE')


class Custody(unittest.TestCase):
    def test_custody_refuses_a_changed_basis_or_library(self):
        d = Path(tempfile.mkdtemp())
        p = d / 'A0.json'
        p.write_text(json.dumps(custody.record('test', [], [], [], [])), encoding='utf-8')
        self.assertIn('NO_CODE_PIN', custody.verify(lib(), p))
        (d / custody.PIN_NAME).write_text(json.dumps(custody.code_pin_record('test', [], [])), encoding='utf-8')
        self.assertEqual(custody.verify(lib(), p), [])
        self.assertEqual(custody.verify(library.Library(SEED[1:]), p), ['LIBRARY_SEED_IS_NOT_THE_FROZEN_SEED'])
        old = list(basis.BASIS_NAMES)
        try:
            basis.BASIS_NAMES.append('hs_new_adapter')
            self.assertIn('BASIS_CHANGED', custody.verify(lib(), p))
            t = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2)])
            res = engine.associate(t, lib(), custody_path=p)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'LIBRARY_OR_BASIS_NOT_IN_CUSTODY'))
        finally:
            basis.BASIS_NAMES[:] = old
        self.assertEqual(custody.verify(lib(), p), [])


class RedTeamFixes(unittest.TestCase):
    """One test per break the operator-style red team found (levis_checks/assoc_redteam.py), written first."""
    TRI = 'def tri(n):\n    return n * (n + 1) // 2\n'
    NOISE = [([5, 4, 3], 5), ([7, 3], 3), ([9, 3, 4], 6), ([6, 4, 6], 4)]      # what H01 caught

    def test_h04_a_note_saying_confirmed_is_not_a_witness(self):
        L = lib()
        r = L.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, {'by': 'ANSWERER', 'agreed': 5, 'disagreed': 0})
        self.assertEqual((r['status'], r['witness']['state']), ('UNCONFIRMED', 'NO_TRANSCRIPT'))
        lie = {'by': 'ANSWERER', 'agreed': 9, 'transcript': [{'input': [11], 'expected': {'value': 0}}]}
        r = L.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, lie)
        self.assertEqual((r['status'], r['witness']['state'], r['witness']['disagreed']),
                         ('UNCONFIRMED', 'WITNESS_DISAGREES', 1))
        ok = L.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, wit(self.TRI, 'tri', [[11], [12]]))
        self.assertEqual((ok['status'], ok['witness']['agreed']), ('CONFIRMED', 2))      # positive witness

    def test_h03_a_witness_must_see_something_the_task_did_not_show(self):
        L = lib()
        r = L.learn('tri', self.TRI, 1, {'example_inputs': [[1], [2], [3]]}, wit(self.TRI, 'tri', [[1], [2], [3]]))
        self.assertEqual((r['status'], r['witness']['state']), ('UNCONFIRMED', 'WITNESS_SAW_NOTHING_NEW'))
        r = L.learn('tri', self.TRI, 1, {}, wit(self.TRI, 'tri', [[7]]))
        self.assertEqual((r['status'], r['witness']['state']), ('UNCONFIRMED', 'FRESHNESS_UNKNOWN'))

    def test_h05_trust_does_not_travel_through_a_call(self):
        L = lib()
        a = L.learn('seven', 'def seven(x):\n    return x * 7\n', 1, {}, None)['admitted']
        self.assertNotIn(a, L.globals())
        wrap = f'def wrap(x):\n    return {a}(x) + 1\n'
        r = L.learn('wrap', wrap, 1, {'example_inputs': [[1]]}, wit('def wrap(x):\n    return x * 7 + 1\n', 'wrap', [[9]]))
        self.assertEqual(r.get('refused'), 'DEPENDS_ON_UNCONFIRMED')
        self.assertEqual(L.learn('g', 'def g(x):\n    return L_nothing_here(x)\n', 1, {}, None).get('refused'),
                         'UNKNOWN_LIBRARY_NAME')
        s7 = 'def seven2(x):\n    return x * 7\n'
        b = L.learn('seven2', s7, 1, {'example_inputs': [[1]]}, wit(s7, 'seven2', [[4]]))['admitted']
        w2 = f'def wrap2(x):\n    return {b}(x) + 1\n'
        r2 = L.learn('wrap2', w2, 1, {'example_inputs': [[1]]}, wit('def wrap2(x):\n    return x * 7 + 1\n', 'wrap2', [[9]]))
        self.assertEqual(r2['status'], 'CONFIRMED')                    # confirmed calling confirmed is fine

    def test_h06_same_answer_in_every_room(self):
        L = lib()
        u = 'def u(xs):\n    return list({str(x) for x in xs})\n'
        r = L.learn('u', u, 1, {'example_inputs': [[[1]]]}, wit(u, 'u', [[[5]]]))
        self.assertEqual(r.get('refused'), 'NOT_DETERMINISTIC_ACROSS_PROCESSES')
        u2 = 'def u2(xs):\n    return sorted({str(x) for x in xs})\n'
        self.assertEqual(L.learn('u2', u2, 1, {'example_inputs': [[[1]]]}, wit(u2, 'u2', [[[5, 6]]]))['status'],
                         'CONFIRMED')

    def test_h19_the_witness_inputs_are_checked_for_damage(self):
        m = 'def m(xs):\n    if len(xs) > 7:\n        xs.append(0)\n    return len(xs)\n'
        r = lib().learn('m', m, 1, {'example_inputs': [[[1]]]}, wit(m, 'm', [[list(range(9))]]))
        self.assertEqual(r.get('refused'), 'MUTATES_INPUT')

    def test_h19_ordering_never_touches_the_evidence(self):
        L = lib(allow_unconfirmed=True)
        L.learn('m', 'def m(xs):\n    if len(xs) > 7:\n        xs.append(0)\n    return len(xs)\n', 1, {}, None)
        self.assertTrue(L.learned)
        t = mk('n', 'def n(xs):\n    return 0\n', [(list(range(9)), 9), ([4] * 10, 10), ([1, 2], 2)])
        before = copy.deepcopy(t['examples'])
        transfer.transfer(t, L)
        self.assertEqual(t['examples'], before)
        box = ([1],)
        transfer.apply(lambda b: b[0].append(2), box)
        self.assertEqual(box, ([1],))

    def test_h24_a_rewritten_diary_must_still_pass_its_own_witnesses(self):
        d = Path(tempfile.mkdtemp())
        log = d / 'learned.jsonl'
        L = lib(log_path=log)
        L.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, wit(self.TRI, 'tri', [[11]]))
        rec = json.loads(log.read_text(encoding='utf-8').splitlines()[0])
        rec['source'] = 'def tri(n):\n    return n\n'               # rewritten, then signed again properly
        rec.pop('hash')
        rec['hash'] = library.hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()
        log.write_text(json.dumps(rec, sort_keys=True) + '\n', encoding='utf-8')
        with self.assertRaises(library.LedgerTampered):
            lib(log_path=log)

    def test_h02_every_result_names_the_library_it_used(self):
        d = Path(tempfile.mkdtemp())
        log = d / 'learned.jsonl'
        lib(log_path=log).learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, wit(self.TRI, 'tri', [[11]]))
        t = mk('tris', 'def tris(xs):\n    return xs\n', [([1, 2, 3], [1, 3, 6]), ([4, 0], [10, 0]), ([5], [15])])
        r1 = engine.associate(t, lib(log_path=log), check_custody=False)
        log.write_text('', encoding='utf-8')
        r2 = engine.associate(t, lib(log_path=log), check_custody=False)
        self.assertEqual(r1['library_state']['confirmed'], ['L_learned_1_tri'])
        self.assertNotEqual(r1['library_state'], r2['library_state'])
        self.assertIn('library_state', transfer.transfer(t, lib()))

    def test_h07_the_patient_is_found_by_name_and_reserved_names_are_refused(self):
        helper_first = ('def helper(v):\n    return v\n'
                        'def dev(xs):\n    m = xs[0]\n    return [x - m for x in xs]\n')
        rows = [([3, 1, 2], [1, -1, 0]), ([5, 9, 1], [0, 4, -4]), ([1, 3, 5, 7], [-3.0, -1.0, 1.0, 3.0])]
        res = engine.associate(mk('dev', helper_first, rows), lib(), check_custody=False)
        self.assertIn('L_statistics_median(xs)', all_sources(res))
        impostor = ('def L_statistics_median(xs):\n    return sorted(xs)[len(xs) // 2]\n'
                    'def dev(xs):\n    m = xs[0]\n    return [x - m for x in xs]\n')
        res = engine.associate(mk('dev', impostor, rows), lib(), check_custody=False)
        site = [r for r in res['association']['ran'] if r['stage'] == 'SITE'][0]
        self.assertEqual(site['refusal'], 'RESERVED_NAME_IN_TASK')
        self.assertNotIn('L_statistics_median(', all_sources(res))

    def test_h01_a_pattern_found_in_noise_is_flagged(self):
        res = transfer.transfer(mk('noise', 'def noise(xs):\n    return 0\n', self.NOISE), lib())
        self.assertEqual(res['verdict'], 'SINGLE')
        c = res['coincidence']
        self.assertEqual((c['state'], c['pairings'], c['smallest_possible_p']), ('NOT_RULED_OUT', 24, round(1 / 24, 6)))
        self.assertEqual(res['claim'], 'ONE_RULE_FITS_BUT_CHANCE_IS_NOT_RULED_OUT')
        self.assertEqual(res['eligibility'], 'ELIGIBLE_FOR_EXTERNAL_CHECK')   # the check is what can rule it out

    def test_h01_a_real_rule_survives_the_scramble(self):
        rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]
        res = transfer.transfer(mk('absum', 'def absum(xs):\n    return 0\n', rows), lib())
        self.assertEqual(res['verdict'], 'SINGLE')
        c = res['coincidence']
        self.assertEqual((c['state'], c['pairings'], c['p']), ('UNLIKELY_BY_CHANCE', 720, round(1 / 720, 6)))
        self.assertEqual(res['claim'], 'ONE_RULE_FITS_AND_CHANCE_IS_UNLIKELY')

    def test_h01_permutation_p_value_arithmetic(self):
        from assoc import coincidence as co
        t = mk('x', 'def x(v):\n    return v\n', [([1], 10), ([2], 20), ([3], 30)])
        keys = [co.vkey('ok', v) for v in (10, 20, 30)]
        everything = {tuple(keys[i] for i in pm) for pm in itertools.permutations(range(3))}
        self.assertEqual(co.permutation_test(t, everything, False)['p'], 1.0)          # fits anything
        only = {tuple(keys)}
        r = co.permutation_test(t, only, False)
        self.assertEqual((r['p'], r['state']), (round(1 / 6, 6), 'NOT_RULED_OUT'))       # 3 examples: p >= 1/6
        r = co.permutation_test(t, only, False, alpha=0.2)
        self.assertEqual(r['state'], 'UNLIKELY_BY_CHANCE')
        self.assertEqual(co.permutation_test(t, only, True, alpha=0.2)['state'], 'SCRAMBLE_INCOMPLETE')
        tb = mk('b', 'def b(v):\n    return v\n', [([1], True), ([2], 1), ([3], 1)])
        self.assertEqual(co.permutation_test(tb, set(), False)['pairings'], 3)          # True and 1 differ
        dup = mk('d', 'def d(v):\n    return v\n', [([1], 5), ([2], 5)])
        self.assertEqual(co.permutation_test(dup, set(), False)['state'], 'NOT_CHECKABLE')

    def test_h01_scrambles_are_true_derangements_of_the_answers(self):
        from assoc import coincidence
        t = mk('x', 'def x(v):\n    return v\n', [([1], 1), ([2], 2), ([3], 3), ([4], 4)])
        sc = coincidence.scrambles(t, k=6)
        self.assertEqual(len(sc), 6)
        for s2 in sc:
            got = [e['expected']['value'] for e in s2['examples']]
            self.assertTrue(all(a != b for a, b in zip(got, [1, 2, 3, 4])))
            self.assertEqual([e['args'] for e in s2['examples']], [e['args'] for e in t['examples']])
        same = mk('y', 'def y(v):\n    return v\n', [([1], 5), ([2], 5)])
        self.assertEqual(coincidence.scrambles(same), [])

    def test_h01_the_recording_run_covers_chains_even_when_a_simple_answer_fits(self):
        rows = [([1, 2, 3], 6), ([5, -1], 4), ([10], 10), ([2, 2, 7, 1], 12), ([-3, -4], -7)]
        t = mk('tot', 'def tot(xs):\n    return 0\n', rows)
        found, s0, _ = transfer.search(t, lib())
        self.assertTrue(found)                                        # phase A fits: sum
        _, rs, _ = transfer.search(t, lib(), record=True)
        from assoc import coincidence as co
        chain = tuple(co.vkey('ok', abs(sum(x))) for x, _ in rows)    # a phase-B pattern: abs . sum
        self.assertIn(chain, rs.vectors)
        self.assertGreater(rs.evals, s0.evals)

    def test_h01_an_unfinished_recording_never_claims_chance_is_unlikely(self):
        rows = [([1, 2, 3], 6), ([5, -1], 4), ([10], 10), ([2, 2, 7, 1], 12), ([-3, -4], -7)]
        t = mk('tot', 'def tot(xs):\n    return 0\n', rows)
        _, s0, _ = transfer.search(t, lib())
        res = transfer.transfer(t, lib(), budget=s0.evals + 5)
        self.assertEqual(res['verdict'], 'SINGLE')
        self.assertEqual(res['coincidence']['search_complete'], False)
        self.assertNotEqual(res['coincidence']['state'], 'UNLIKELY_BY_CHANCE')

    def test_engine_learns_confirmed_through_the_answerers_own_transcript(self):
        rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]
        t = mk('absum', 'def absum(xs):\n    return 0\n', rows)

        def oracle(args):
            return ('ok', repr(abs(sum(args[0]))))
        L = lib()
        res = engine.associate(t, L, oracle=oracle, learn=True, check_custody=False)
        self.assertEqual(res['verdict'], 'SINGLE')
        lr = res['learning']
        self.assertEqual((lr['status'], lr['witness']['state']), ('CONFIRMED', 'CONFIRMED'))
        self.assertGreater(lr['witness']['fresh'], 0)
        self.assertEqual(L.records[-1]['confirmation']['by'], 'ANSWERER')
        self.assertTrue(L.records[-1]['confirmation']['transcript'])

    def test_h16_custody_pins_the_reader_too(self):
        d = Path(tempfile.mkdtemp())
        pin = d / 'PIN.json'
        rec = custody.code_pin_record('test', [], [])
        self.assertIn('assoc/fingerprint.py', rec['code'])
        pin.write_text(json.dumps(rec), encoding='utf-8')
        self.assertEqual(custody.verify_pin(pin), [])
        bad = json.loads(json.dumps(rec))
        bad['code']['assoc/fingerprint.py'] = '0' * 64
        pin.write_text(json.dumps(bad), encoding='utf-8')
        self.assertIn('CODE_CHANGED_SINCE_PIN:assoc/fingerprint.py', custody.verify_pin(pin))
        bad = json.loads(json.dumps(rec))
        first = sorted(bad['behaviour'])[0]
        bad['behaviour'][first] = 'x'
        pin.write_text(json.dumps(bad), encoding='utf-8')
        self.assertIn(f'FROZEN_FUNCTION_BEHAVES_DIFFERENTLY_HERE:{first}', custody.verify_pin(pin))
        self.assertEqual(custody.verify_pin(d / 'missing.json'), ['NO_CODE_PIN'])

    def test_h18_the_last_digit_of_a_float_is_not_a_different_library(self):
        import math as m
        orig = m.exp
        custody._BEHAVIOUR.clear()
        base = custody.behaviour(['math.exp'])['math.exp']
        try:
            m.exp = lambda x: orig(x) * (1 + 2 ** -52)          # another platform's libm: last digit only
            custody._BEHAVIOUR.clear()
            self.assertEqual(custody.behaviour(['math.exp'])['math.exp'], base)
            m.exp = lambda x: orig(x) * (1 + 1e-6)              # a different function
            custody._BEHAVIOUR.clear()
            self.assertNotEqual(custody.behaviour(['math.exp'])['math.exp'], base)
        finally:
            m.exp = orig
            custody._BEHAVIOUR.clear()

    def test_h01_a_site_repair_gets_the_exact_scramble_too(self):
        src = 'def dev(xs):\n    m = xs[0]\n    return [x - m for x in xs]\n'
        rows = [([3, 1, 2], [1, -1, 0]), ([5, 9, 1], [0, 4, -4]), ([1, 3, 5, 7], [-3.0, -1.0, 1.0, 3.0]),
                ([10, 0, 4], [6, -4, 0]), ([2, 8, 6, 4, 0], [-2, 4, 2, 0, -4]), ([7], [0])]
        t = mk('dev', src, rows)
        t['examples'].append({'args': [[]], 'expected': {'error': 'StatisticsError'}})
        res = engine.associate(t, lib(), check_custody=False)
        self.assertEqual((res['verdict'], res['association']['stage']), ('SINGLE', 'SITE'))
        c = res['coincidence']
        self.assertEqual((c['state'], c['pairings']), ('UNLIKELY_BY_CHANCE', 720))   # the error example stays put

    def test_h17_line_endings_are_not_a_change(self):
        d = Path(tempfile.mkdtemp())
        (d / 'a.py').write_bytes(b'x = 1\ny = 2\n')
        (d / 'b.py').write_bytes(b'x = 1\r\ny = 2\r\n')
        self.assertEqual(custody._sha(d / 'a.py'), custody._sha(d / 'b.py'))
        a0 = json.loads(custody.A0_PATH.read_text(encoding='utf-8'))
        self.assertEqual(custody._sha(custody.HERE / 'basis.py'), a0['basis']['source_sha256'])

    def test_transfer_refuses_a_task_that_does_not_define_its_function(self):
        res = transfer.transfer(mk('ghost', 'def other(xs):\n    return 0\n', [([1, 2], 3), ([4], 4)]), lib())
        self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'TASK_DOES_NOT_DEFINE_ITS_FUNCTION'))


class StupidFixes(unittest.TestCase):
    """One test per break found by levis_checks/assoc_stupid.py (the inputs nobody sensible would send)."""
    TRI = 'def tri(n):\n    return n * (n + 1) // 2\n'

    def _conf(self, x, y):
        return {'by': 'ANSWERER', 'transcript': [{'input': [x], 'expected': {'value': y}}]}

    def test_z15_many_examples_still_get_real_derangements(self):
        from assoc import coincidence as co
        rows = [([i], 1000 + 7 * i) for i in range(300)]
        sc = co.scrambles(mk('x', 'def x(v):\n    return v\n', rows))
        self.assertEqual(len(sc), co.SCRAMBLES)
        for s2 in sc:
            self.assertTrue(all(a['expected']['value'] != b[1] for a, b in zip(s2['examples'], rows)))
        self.assertEqual(co.rerun_check(mk('x', 'def x(v):\n    return v\n', rows), lambda s, left: False)['state'],
                         'SCRAMBLES_DID_NOT_FIT')
        crowded = mk('c', 'def c(v):\n    return v\n', [([i], 5) for i in range(6)] + [([7], 1), ([8], 2)])
        r = co.rerun_check(crowded, lambda s, left: False)
        self.assertEqual(r['state'], 'NOT_CHECKABLE')
        self.assertIn('more than half', r['why'])

    def test_flagged_examples_are_still_re_paired(self):
        """The task-file format marks every example "unchanged": true. Those must still be scrambled."""
        from assoc import coincidence as co
        rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]
        t = mk('absum', 'def absum(xs):\n    return 0\n', rows)
        for ex in t['examples']:
            ex['expected']['unchanged'] = True
        res = transfer.transfer(t, lib())
        c = res['coincidence']
        self.assertEqual((res['verdict'], c['state'], c['pairings']), ('SINGLE', 'UNLIKELY_BY_CHANCE', 720))
        sc = co.scrambles(t)
        self.assertTrue(sc)
        self.assertTrue(all(e['expected'].get('unchanged') for s2 in sc for e in s2['examples']))   # flag kept
        two = mk('two', 'def two(xs):\n    return 0\n', [([9, 1, 5], 5), ([4, 2], 3.0)])
        for ex in two['examples']:
            ex['expected']['unchanged'] = True
        self.assertNotIn('fewer than two', co.rerun_check(two, lambda s2, left: False).get('why', ''))

    def test_z18_a_diary_that_cannot_be_written_changes_nothing(self):
        d = Path(tempfile.mkdtemp())
        with self.assertRaises(library.LedgerUnavailable):
            lib(log_path=d)                                        # the 'file' is a folder
        L = lib(log_path=d / 'learned.jsonl')
        L.log_path = d                                             # becomes unwritable after opening
        before, head = len(L.learned), L.state()['head']
        r = L.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, self._conf(11, 66))
        self.assertEqual(r.get('refused'), 'LEARNED_LOG_NOT_WRITABLE')
        self.assertEqual((len(L.learned), L.state()['head']), (before, head))

    def test_z19_two_hands_one_diary(self):
        d = Path(tempfile.mkdtemp())
        log = d / 'learned.jsonl'
        A, B = lib(log_path=log), lib(log_path=log)
        self.assertEqual(A.learn('tri', self.TRI, 1, {'example_inputs': [[1]]}, self._conf(11, 66))['status'],
                         'CONFIRMED')
        sq = 'def sq(n):\n    return n * n\n'
        self.assertEqual(B.learn('sq', sq, 1, {'example_inputs': [[1]]}, self._conf(9, 81)).get('refused'),
                         'LEARNED_LOG_CHANGED_SINCE_LOADED')
        self.assertEqual(len(lib(log_path=log).learned), 1)        # the diary still opens
        self.assertEqual(lib(log_path=log).learn('sq', sq, 1, {'example_inputs': [[1]]}, self._conf(9, 81))['status'],
                         'CONFIRMED')
        self.assertEqual(len(lib(log_path=log).learned), 2)

    def test_z20_a_torn_lock_is_a_refusal_not_a_crash(self):
        d = Path(tempfile.mkdtemp())
        good = custody.A0_PATH.read_text(encoding='utf-8')
        cases = [('half', good[: len(good) // 2], None), ('empty', '{}', None), ('pin_empty', None, '{}'),
                 ('pin_list', None, '[1, 2]'), ('pin_half', None, '{"code": {"a.py"')]
        for name, a0, pin in cases:
            a0p, pinp = d / f'{name}_A0.json', d / f'{name}_PIN.json'
            a0p.write_text(a0 if a0 is not None else good, encoding='utf-8')
            if pin is not None:
                pinp.write_text(pin, encoding='utf-8')
            probs = custody.verify(lib(), a0p, pinp)
            self.assertTrue(probs, name)
            if a0 is not None:
                self.assertTrue(any(p.startswith('CUSTODY_RECORD_') for p in probs), (name, probs))
            if pin is not None:
                self.assertTrue(any(p.startswith('CODE_PIN_') for p in probs), (name, probs))

    def test_z22_an_answerer_cannot_pull_the_fire_alarm(self):
        rows = [([1, -5], 4), ([2, 3], 5), ([-7, 1], 6), ([9], 9), ([-1, -1], 2), ([0, 3, -10], 7)]

        def alarm(args):
            raise SystemExit('fire alarm')
        res = engine.associate(mk('absum', 'def absum(xs):\n    return 0\n', rows), lib(), oracle=alarm,
                               learn=True, check_custody=False)
        self.assertEqual(res['verdict'], 'SINGLE')
        self.assertNotEqual((res.get('answerer') or {}).get('state'), 'OK')

        def operator_stop(args):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):                 # the operator's own Ctrl-C still stops it
            engine.associate(mk('absum', 'def absum(xs):\n    return 0\n', rows), lib(), oracle=operator_stop,
                             check_custody=False)

    def test_a_function_named_after_a_builtin_is_refused_at_the_door(self):
        rows = [([3, 1, 2], 6), ([5, 4], 9), ([9, 7, 8, 6], 30)]
        res = engine.associate(mk('sum', 'def sum(xs):\n    return 0\n', rows), lib(), check_custody=False)
        self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'TASK_NAME_SHADOWS_A_PYTHON_BUILTIN'))
        self.assertIn('calls itself', ' '.join(res['refusal_detail']))
        ok = engine.associate(mk('total', 'def total(xs):\n    return 0\n', rows), lib(), check_custody=False)
        self.assertEqual(ok['verdict'], 'SINGLE')                    # the same task under its own name

    def test_examples_must_be_plain_data(self):
        class Liar:
            def __eq__(self, o):
                return True
            __hash__ = object.__hash__
        loop = [1, 2]
        loop.append(loop)
        deep = 0
        for _ in range(3000):
            deep = [deep]
        bad = {'contains itself': (loop, 3), 'nested deeper': (deep, 1), 'a generator': ((x for x in [1, 2]), 2),
               'a range': (range(10 ** 18), 10 ** 18), 'too long to write down': ([10 ** 5000], 1),
               'a Liar': ([1], Liar()), 'builtin_function_or_method': ([1], len)}
        for why, (arg, want) in bad.items():
            t = mk('g', 'def g(xs):\n    return 0\n', [(arg, want), ([4], 4), ([5, 6], 11)])
            res = engine.associate(t, lib(), check_custody=False)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'EXAMPLES_ARE_NOT_PLAIN_DATA'), why)
            self.assertIn(why, ' '.join(res['refusal_detail']))
            json.dumps(res, default=repr)                          # the refusal itself can be written down
        ok = mk('p', 'def p(xs):\n    return 0\n', [((1, 'a', None, True, 2.5, float('nan')), 6), ({'k': [1]}, 1),
                                                       (b'ab', 2), ([[1, [2]]], 1)])
        self.assertNotEqual(engine.associate(ok, lib(), check_custody=False).get('refusal'),
                            'EXAMPLES_ARE_NOT_PLAIN_DATA')


class A1Harness(unittest.TestCase):
    def test_mcnemar_and_bm25(self):
        self.assertAlmostEqual(a1.mcnemar_one_sided(8, 1), 10 / 512)
        self.assertEqual(a1.mcnemar_one_sided(1, 1), 0.75)
        docs = [a1.tokens('statistics.median middle value'), a1.tokens('builtins.sum add up')]
        self.assertEqual(a1.bm25_rank(a1.tokens('median'), docs)[0], 0)

    def test_run_pairs_reports_both_rankings(self):
        pairs = [{'target': mk('middle', 'def middle(xs):\n    return xs[0]\n',
                               [([3, 1, 2], 2), ([4, 1, 3, 2], 2.5), ([9, 4, 7, 1, 5], 5)]),
                  'equivalent': 'statistics.median'}]
        out = a1.run_pairs(pairs, SEED)
        self.assertEqual(out['scored'], 1)
        self.assertIn(out['decision'], ('SHAPE_BEATS_WORDS', 'NO_LARGE_EFFECT_SHOWN'))
        self.assertLessEqual(out['rows'][0]['shape_rank'], 5)



class V12Fixes(unittest.TestCase):
    """One test per V1_2 change, written before the change. Sources: Codex's Windows review (C1-C7) and his notes."""

    def _rec(self, d, kept=None, extra_excluded=None):
        rec = custody.record('test', [], [], [], [])
        if extra_excluded:
            rec['seed_library']['excluded'].update(extra_excluded)
        rec['seed_library']['digest'] = library.seed_digest(kept if kept is not None else SEED,
                                                            rec['seed_library']['excluded'])
        p = d / 'A0.json'
        p.write_text(json.dumps(rec), encoding='utf-8')
        (d / custody.PIN_NAME).write_text(json.dumps(custody.code_pin_record('test', [], [])), encoding='utf-8')
        return p

    def test_c7_a_name_the_rule_threw_away_is_reported_not_refused(self):
        """Frozen with a synthetic extra exception name absent on every test host. The kept library
        is identical, so association may run; the difference is written into the result, never hidden."""
        p = self._rec(Path(tempfile.mkdtemp()), extra_excluded={'builtins.LevisFrozenOnlyError': 'EXCEPTION_CLASS'})
        self.assertEqual(custody.verify(lib(), p), [])
        notes = custody.check(lib(), p)['notes']
        self.assertTrue(any('builtins.LevisFrozenOnlyError' in n for n in notes), notes)
        t = mk('mid', 'def mid(xs):\n    return xs[0]\n', [([3, 1, 2], 2), ([4, 9, 5], 5)])
        res = engine.associate(t, lib(), custody_path=p)
        self.assertNotEqual(res['verdict'], 'REFUSED')
        self.assertTrue(any('builtins.LevisFrozenOnlyError' in n for n in res['custody_notes']))

    def test_c7_a_different_kept_library_is_still_refused(self):
        d = Path(tempfile.mkdtemp())
        p = self._rec(d, kept=SEED[1:], extra_excluded={'builtins.WindowsError': 'EXCEPTION_CLASS'})
        self.assertTrue(any(x.startswith('SEED_RULE_GIVES_A_DIFFERENT_LIBRARY_HERE') for x in custody.verify(lib(), p)))
        changed = [dict(SEED[0], arity=3 - SEED[0]['arity'])] + SEED[1:]       # same names, one arity differs
        p = self._rec(Path(tempfile.mkdtemp()), kept=changed)
        self.assertTrue(any(x.startswith('SEED_RULE_GIVES_A_DIFFERENT_LIBRARY_HERE') for x in custody.verify(lib(), p)))
        rec = json.loads(p.read_text(encoding='utf-8'))
        rec['seed_library']['excluded'] = ['not', 'a', 'dict']
        p.write_text(json.dumps(rec), encoding='utf-8')
        self.assertIn('CUSTODY_RECORD_MALFORMED', custody.verify(lib(), p))

    def test_c1_every_room_really_uses_its_own_seed(self):
        from assoc import crossroom
        a, b, c = (crossroom.room_identity(s) for s in ('1', '1', '2'))
        self.assertEqual(a['ignore_environment'], 0)
        self.assertEqual(a['hash_probe'], b['hash_probe'])         # same seed, same room: reproducible
        self.assertNotEqual(a['hash_probe'], c['hash_probe'])      # another seed, another room
        L = lib()
        s2 = 'def dbl(x):\n    return 2 * x\n'
        r = L.learn('dbl', s2, 1, {'example_inputs': [[1]]}, wit(s2, 'dbl', [[4]]))
        self.assertEqual(r['status'], 'CONFIRMED')
        self.assertEqual(len(set(r['rooms']['hash_probes'].values())), len(crossroom.SEEDS))
        real = crossroom._launch
        try:            # three rooms that all ignored their seeds and happened to agree: not a cross-room check
            crossroom._launch = lambda seed, job: dict(real('1', job), ignore_environment=1)
            self.assertEqual(crossroom.check(L, s2, 'dbl', [[4]], [['ok', '8']])['state'], 'FAILED')
            crossroom._launch = lambda seed, job: real('1', job)
            self.assertEqual(crossroom.check(L, s2, 'dbl', [[4]], [['ok', '8']])['why'], 'ROOMS_DID_NOT_USE_THEIR_SEEDS')
        finally:
            crossroom._launch = real
        self.assertEqual(crossroom.check(L, s2, 'dbl', [[4]], [['ok', '8']])['state'], 'SAME')

    def test_c2_a_number_that_is_not_a_number_is_turned_away_untouched(self):
        touched = []

        class Number(int):
            def bit_length(self):
                touched.append(1)
                return 1

        class Word(str):
            pass

        for bad in (Number(5), [Word('a')], {Number(1): 2}, {Number(1)}, 2.5.__class__.__new__(type('F', (float,), {}), 2.5)):
            t = mk('g', 'def g(xs):\n    return 0\n', [(bad, 1), ([4], 4)])
            res = engine.associate(t, lib(), check_custody=False)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'EXAMPLES_ARE_NOT_PLAIN_DATA'), repr(bad))
        self.assertEqual(touched, [])          # Number.bit_length was never called

        class Key:
            def __hash__(self):
                return hash('examples')

            def __eq__(self, other):
                touched.append(2)
                return False
        odd = mk('g', 'def g(xs):\n    return 0\n', [([1], 1), ([4], 4)])
        odd[Key()] = 1
        touched.clear()              # building the dict compared the keys once; from here nothing may
        self.assertEqual(engine.associate(odd, lib(), check_custody=False)['refusal'], 'EXAMPLES_ARE_NOT_PLAIN_DATA')
        ex = {'args': [[1]], 'expected': {'value': 1}, Key(): 0}
        bad_ex = {'id': 'g', 'name': 'g', 'source': 'def g(xs):\n    return 0\n', 'examples': [ex]}
        self.assertEqual(engine.associate(bad_ex, lib(), check_custody=False)['refusal'], 'EXAMPLES_ARE_NOT_PLAIN_DATA')
        self.assertEqual(touched, [])
        class Sly(str):
            def __str__(self):
                return 'harmless'
        sly = mk('x', 'def sum(xs):\n    return 0\n', [([1], 1), ([2], 2)])
        sly['name'] = Sly('sum')
        self.assertEqual(engine.associate(sly, lib(), check_custody=False)['refusal'], 'TASK_NAME_IS_NOT_TEXT')
        ok = mk('g', 'def g(xs):\n    return 0\n', [(5, 1), (True, 1), (2.5, 2)])
        self.assertNotEqual(engine.associate(ok, lib(), check_custody=False).get('refusal'), 'EXAMPLES_ARE_NOT_PLAIN_DATA')

    def test_c3_an_endless_stream_of_examples_is_never_read(self):
        ex = {'args': [[1, 2]], 'expected': {'value': 3}}

        def endless():
            for i in range(10 ** 9):
                if i > 50:
                    raise AssertionError('the gate read past the first examples')
                yield ex
        for examples in (endless(), itertools.repeat(ex), (ex for _ in range(3))):
            res = engine.associate({'id': 's', 'name': 's', 'source': 'def s(xs):\n    return 0\n',
                                    'examples': examples}, lib(), check_custody=False)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'EXAMPLES_ARE_NOT_PLAIN_DATA'))
        for weird in ([ex, 'not an example'], [ex, {'args': [1]}], [ex, {'expected': {'value': 1}}]):
            res = engine.associate({'id': 's', 'name': 's', 'source': 'def s(xs):\n    return 0\n',
                                    'examples': weird}, lib(), check_custody=False)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'EXAMPLES_ARE_NOT_PLAIN_DATA'), weird)
        many = {'id': 'm', 'name': 'm', 'source': 'def m(xs):\n    return 0\n',
                'examples': [ex] * (plaindata.MAX_EXAMPLES + 1)}
        self.assertEqual(engine.associate(many, lib(), check_custody=False)['refusal'], 'EXAMPLES_ARE_NOT_PLAIN_DATA')

    def test_c5_a_task_that_never_finishes_loading_is_refused_by_name(self):
        for top in ('while True:\n    pass\n', 'K = [i for i in range(10 ** 9)]\n'):
            t = mk('g', top + 'def g(x):\n    return x\n', [(1, 2), (2, 3)])
            res = engine.associate(t, lib(), check_custody=False)
            self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'TASK_SOURCE_DOES_NOT_FINISH_LOADING'))
        t = mk('g', 'K = 1\ndef g(x):\n    return x + K\n', [(1, 2), (2, 3)])
        self.assertNotEqual(engine.associate(t, lib(), check_custody=False)['verdict'], 'REFUSED')

        def stopped(*a, **k):
            raise run.StepLimit()
        real = engine._associate
        try:            # a step limit from anywhere else in the frozen sphere: a named refusal, not the end of the run
            engine._associate = stopped
            res = engine.associate(t, lib(), check_custody=False)
        finally:
            engine._associate = real
        self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'STEP_LIMIT_OUTSIDE_A_CANDIDATE'))

    def test_c4_true_is_not_1_in_this_layer(self):
        ex = {'args': [5], 'expected': {'value': 1}}
        self.assertFalse(transfer.passes(lambda x: True, ex))
        self.assertFalse(transfer.passes(lambda x: 1.0, ex))
        self.assertTrue(transfer.passes(lambda x: 1, ex))
        self.assertTrue(run.passes_example(lambda x: True, ex))       # the frozen sphere's own check is looser
        found = [(1, 0, 'x > 0', 'stub', None)]
        t = mk('pos', 'def pos(x):\n    return 0\n', [(5, 1), (0, 0), (3, 1)])
        _, survivors, rejected = transfer.verify(t, lib(), found)
        self.assertEqual((survivors, rejected[0]['why']), ([], 'FAILS_IN_HARDENED_RUNNER'))
        _, survivors, _ = transfer.verify(t, lib(), [(1, 0, 'int(x > 0)', 'stub', None)])
        self.assertEqual(len(survivors), 1)                            # positive witness: an int answer passes

    def test_c4_the_search_itself_keeps_kinds_apart(self):
        """Since V1_2 the final check is strict too, so the search's own strictness is no longer visible in the
        verdict; look at it directly (the scout mutation run found 'floats pass as ints' surviving)."""
        rows = [([3, 1, 2], 2), ([4, 1, 3, 2], 2.5), ([9, 4, 7, 1, 5], 5), ([6, 6], 6), ([1, 2, 3, 10], 2.5)]
        found, _, _ = transfer.search(mk('mid', 'def mid(xs):\n    return 0\n', rows), lib())
        ints = mk('tot', 'def tot(xs):\n    return 0\n', [([1, 2, 3], 6), ([4, 6], 10), ([1, 1, 7], 9)])
        found_ints, _, _ = transfer.search(ints, lib())
        self.assertTrue(any('statistics_median' in f[2] for f in found))           # a float answer is fine as a float
        self.assertIn('L_builtins_sum(xs)', [f[2] for f in found_ints])
        self.assertNotIn('L_math_fsum(xs)', [f[2] for f in found_ints])             # fsum gives 6.0, not 6

    def test_c4_no_site_candidate_answers_true_for_1(self):
        from assoc import sites
        t = mk('g', 'def g(x):\n    return x\n', [(5, 1), (0, 0), (-3, 1), (7, 1), (0, 0), (2, 1)])
        res = sites.site_association(t, lib())
        self.assertNotIn('L_builtins_bool(x)', all_sources(res))
        for g in res['groups']:
            fn = run.define(g['rep_source'], 'g', transfer._with_library(t, lib())['globals'])
            self.assertTrue(all(transfer.passes(fn, ex) for ex in t['examples']), g['rep_source'])

    def test_c4_a_sphere_answer_that_passes_only_loosely_says_so(self):
        t = mk('pos', 'def pos(x):\n    return x > 1\n', [(5, 1), (0, 0), (1, 1), (-2, 0), (3, 1)])
        res = engine.associate(t, lib(), check_custody=False)
        self.assertIn(res['verdict'], ('SINGLE', 'AMBIGUOUS'))
        self.assertIn(res['strict']['state'], ('SOME_GROUPS_PASS_ONLY_LOOSELY', 'NO_GROUP_PASSES_STRICTLY'))
        self.assertFalse(res['strict']['groups'][0]['passes_strictly'])
        good = mk('inc', 'def inc(x):\n    return x + 2\n', [(1, 2), (2, 3), (5, 6)])
        r2 = engine.associate(good, lib(), check_custody=False)
        if r2['verdict'] in ('SINGLE', 'AMBIGUOUS'):
            self.assertEqual(r2['strict']['state'], 'EVERY_GROUP_PASSES_STRICTLY')

    def test_n10_too_few_pairings_can_never_rule_chance_out(self):
        from assoc import coincidence as co
        two = mk('two', 'def two(xs):\n    return 0\n', [([9, 1, 5], 5), ([4, 2], 3)])
        r = co.rerun_check(two, lambda s2, left: False)
        self.assertEqual((r['state'], r['pairings']), ('NOT_RULED_OUT', 2))
        four = mk('f', 'def f(x):\n    return x\n', [([i], i * 3) for i in range(4)])
        self.assertEqual(co.rerun_check(four, lambda s2, left: False)['state'], 'NOT_RULED_OUT')        # 24 <= 100
        pairs = mk('p', 'def p(x):\n    return x\n', [([i], i // 2) for i in range(6)])
        self.assertEqual(co.rerun_check(pairs, lambda s2, left: False)['pairings'], 90)                  # 720/8
        five = mk('v', 'def v(x):\n    return x\n', [([i], i * 3) for i in range(5)])
        self.assertEqual(co.rerun_check(five, lambda s2, left: False)['state'], 'SCRAMBLES_DID_NOT_FIT')  # 120
        self.assertEqual(co.claim('SINGLE', r), 'ONE_RULE_FITS_BUT_CHANCE_IS_NOT_RULED_OUT')

    def test_harness_output_survives_a_windows_console(self):
        import os
        import subprocess
        env = dict(os.environ, PYTHONIOENCODING='cp1252')
        for h in ('assoc_stupid', 'assoc_redteam', 'assoc_mutation_check'):
            code = (f"import sys; sys.path.insert(0, {str(HERE / 'levis_checks')!r}); import {h} as h; "
                    "h.console_safe(); print('def ﬁx(xs) → π')")
            p = subprocess.run([sys.executable, '-c', code], capture_output=True, env=env, timeout=120)
            self.assertEqual(p.returncode, 0, (h, p.stderr[-300:]))

    def test_the_brief_s_task_example_is_a_task_the_loader_reads(self):
        from sphere import tasks
        brief = sorted(HERE.glob('CODEX_ASSOC_BLIND_BRIEF_*.md'))[-1].read_text(encoding='utf-8')
        block = brief.split('<!-- TASK EXAMPLE -->\n```\n', 1)[1].split('```', 1)[0]
        t = tasks.parse(block, 'EXAMPLE')
        self.assertEqual(t['name'], 'middle')
        self.assertNotIn('Function name:', brief)


if __name__ == '__main__':
    unittest.main()

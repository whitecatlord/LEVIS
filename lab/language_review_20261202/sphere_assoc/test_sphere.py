"""Tests for the sphere repairer. Every negative check has a paired positive witness.

    python -I -m unittest -v test_sphere

Synthetic tasks only (written for these tests); none of Codex's fresh tasks.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sphere import enumerate as en  # noqa: E402
from sphere import numbers, repair, run, tasks, tree  # noqa: E402


def mk(name, src, examples):
    return {'id': name, 'name': name, 'source': src, 'examples': examples, 'globals': {}}


def ex(args, value=None, error=None, unchanged=False):
    e = {'args': args, 'expected': {'error': error} if error else {'value': value}}
    if unchanged:
        e['expected']['unchanged'] = True
    return e


class Enumerate(unittest.TestCase):
    def test_finds_smallest_expression_matching_numbers(self):
        envs = [{'a': 2, 'b': 5}, {'a': 7, 'b': 1}]
        found = en.synthesize(envs, (7, 8), max_size=3)
        self.assertEqual(found[0][0], '(a + b)')

    def test_observational_equivalence_keeps_one_per_class(self):
        envs = [{'a': 3}, {'a': 4}]
        srcs = [s for s, _, _ in en.enumerate_exprs(envs, max_size=3)]
        self.assertIn('(a + a)', srcs)
        self.assertNotIn('(a * 2)', srcs)

    def test_unary_equivalents_are_pruned_too(self):
        srcs = [s for s, _, _ in en.enumerate_exprs([{'a': 3}, {'a': 4}], max_size=2)]
        self.assertIn('a', srcs)
        self.assertNotIn('abs(a)', srcs)

    def test_cap_is_respected(self):
        envs = [{'a': 1, 'b': [1, 2], 'c': 'xy'}]
        self.assertLessEqual(len(list(en.enumerate_exprs(envs, max_size=3, cap=50))), 50)


class Numbers(unittest.TestCase):
    def test_edge_inputs_include_boundaries_and_keep_examples(self):
        got = numbers.edge_inputs([[[3, 1]], [[5]]])
        self.assertEqual(got[0], [[3, 1]])
        self.assertIn([[]], got)
        self.assertIn([[0, 1]], got)

    def test_shrink_reaches_simplest_failing_input(self):
        holds = lambda a: 7 in a[0]  # noqa: E731
        self.assertEqual(numbers.shrink([[4, 7, 9, 12]], holds), [[7]])

    def test_shrink_never_returns_an_input_where_property_fails(self):
        holds = lambda a: sum(a[0]) > 10  # noqa: E731
        out = numbers.shrink([[9, 9, 9]], holds)
        self.assertTrue(holds(out))


class Run(unittest.TestCase):
    def test_runaway_loop_is_stopped(self):
        fn = run.define('def f(x):\n    while True:\n        x += 1\n', 'f')
        self.assertEqual(run.outcome(fn, [1])[0], 'timeout')

    def test_normal_loop_runs(self):
        fn = run.define('def f(n):\n    t = 0\n    for i in range(n):\n        t += i\n    return t\n', 'f')
        self.assertEqual(run.outcome(fn, [5])[:2], ('ok', 10))

    def test_input_mutation_is_seen(self):
        fn = run.define('def f(xs):\n    xs.append(1)\n    return 0\n', 'f')
        self.assertTrue(run.outcome(fn, [[2]])[2])
        self.assertFalse(run.passes_example(fn, ex([[2]], 0, unchanged=True)))

    def test_grouping_signature_marks_input_mutation(self):
        fn = run.define('def f(xs):\n    xs.append(0)\n    return len(xs)\n', 'f')
        self.assertEqual(run.signature(fn, [[[1]]], True), ('MUTATES_INPUT',))
        self.assertEqual(run.signature(fn, [[[1]]], False), ('2',))

    def test_capabilities_are_not_in_builtins(self):
        # v1.2: the source gate refuses the name first; under it, the builtin is still absent
        with self.assertRaises(run.UnsafeSource):
            run.define('def f():\n    return open\n', 'f')
        fn = run.define('def f():\n    return open\n', 'f', check=False)
        self.assertEqual(run.outcome(fn, [])[:2], ('err', 'NameError'))


class Repair(unittest.TestCase):
    def test_wrong_comparison_is_repaired_single(self):
        task = mk('is_even', 'def is_even(n):\n    return n % 2 == 1\n',
                  [ex([4], True), ex([7], False), ex([0], True)])
        res = repair.repair(task)
        self.assertIn(res['verdict'], ('SINGLE', 'AMBIGUOUS'))
        fn = run.define(res['groups'][0]['rep_source'], 'is_even')
        self.assertEqual([fn(k) for k in range(6)], [True, False, True, False, True, False])

    def test_unreachable_fix_is_none_not_a_guess(self):
        task = mk('f', 'def f(xs):\n    return 0\n', [ex([[3, 1, 2]], [1, 2, 3, 3, 1, 2]), ex([[5]], [5, 5])])
        res = repair.repair(task)
        self.assertEqual(res['verdict'], 'NONE')
        self.assertEqual(res['status'], 'FLOATING')

    def test_ambiguity_reports_a_distinguishing_question(self):
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        res = repair.repair(task)
        self.assertEqual(res['verdict'], 'AMBIGUOUS')
        self.assertTrue(res['questions'])
        q = res['questions'][0]
        self.assertNotEqual(q['answers']['rank_a'], q['answers']['rank_b'])

    def test_oracle_answers_collapse_ambiguity_and_reject_with_counterexample(self):
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        truth = lambda xs: xs[0]  # noqa: E731
        res = repair.repair(task, oracle=lambda args: repair._out(truth, args))
        self.assertEqual(res['verdict'], 'SINGLE')
        self.assertTrue(res['rejected'])
        self.assertTrue(all(r['status'] == 'WRONG_REJECTED' for r in res['rejected']))
        fn = run.define(res['groups'][0]['rep_source'], 'first')
        self.assertEqual(fn([8, 1, 2]), 8)

    def test_last_group_standing_is_rejected_when_confirmation_disagrees(self):
        task = mk('scale', 'def scale(x):\n    return x + 1\n', [ex([2], 8)])
        truth = lambda x: x * x * x  # noqa: E731  # x*x*x is beyond the size limit, so nothing true survives
        res = repair.repair(task, oracle=lambda args: repair._out(truth, args))
        self.assertEqual(res['verdict'], 'NONE')
        self.assertTrue(any(r['status'] == 'WRONG_REJECTED' for r in res['rejected']))

    def test_confirmation_keeps_a_right_answer(self):
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        truth = lambda xs: xs[0]  # noqa: E731
        res = repair.repair(task, oracle=lambda args: repair._out(truth, args))
        self.assertEqual(res['verdict'], 'SINGLE')
        self.assertTrue(res['confirmed'] and all(c['agreed'] for c in res['confirmed']))

    def test_expected_error_is_respected(self):
        task = mk('pos', 'def pos(n):\n    if n < 0:\n        raise ValueError("neg")\n    return n\n',
                  [ex([-1], error='ValueError'), ex([0], error='ValueError'), ex([3], 3)])
        res = repair.repair(task)
        fn = run.define(res['groups'][0]['rep_source'], 'pos')
        self.assertEqual(run.outcome(fn, [0])[:2], ('err', 'ValueError'))
        self.assertEqual(run.outcome(fn, [5])[:2], ('ok', 5))

    def test_mutating_candidates_are_grouped_apart_when_unchanged_is_required(self):
        task = mk('total', 'def total(xs):\n    xs.sort()\n    return xs[0]\n',
                  [ex([[3, 1, 2]], 6, unchanged=True), ex([[5]], 5, unchanged=True)])
        res = repair.repair(task)
        for g in res['groups']:
            fn = run.define(g['rep_source'], 'total')
            self.assertFalse(run.outcome(fn, [[3, 1, 2]])[2], g['rep_where'])

    def test_true_fix_survives_when_a_wrong_expression_matches_it_on_observed_values(self):
        # v1 trap: on these numbers (a == b) and (a >= b) agree, and only the first was tried.
        # Floats close the integer back door (a + 1 > b), so only the same-size equivalent can save it.
        task = mk('at_least', 'def at_least(a, b):\n    return a > b\n',
                  [ex([2.0, 4.0], False), ex([4.0, 4.0], True)])
        res = repair.repair(task)
        behaviours = []
        for g in res['groups']:
            fn = run.define(g['rep_source'], 'at_least')
            behaviours.append((fn(5.0, 4.0), fn(3.0, 4.0), fn(3.5, 4.0)))
        self.assertIn((True, False, False), behaviours)

    def test_shape_of_mixed_nested_output_is_comparable(self):
        self.assertEqual(repair._shape(([1, 2], 3)), repair._shape(([5], 0)))
        self.assertNotEqual(repair._shape([[1]]), repair._shape([(1,)]))

    def test_deterministic(self):
        task = mk('is_even', 'def is_even(n):\n    return n % 2 == 1\n', [ex([4], True), ex([7], False)])
        a = repair.repair(task)
        b = repair.repair(task)
        for r in (a, b):
            r['search'].pop('seconds')
        self.assertEqual(json.dumps(a, default=repr), json.dumps(b, default=repr))


class Tree(unittest.TestCase):
    def setUp(self):
        self.double = tree.Sphere('double', fn=lambda xs: [2 * v for v in xs],
                                  rules=[('no negatives', lambda xs: all(v >= 0 for v in xs))], status='SUPPORTED')
        self.table = [([-1, 2], [2, 4]), ([3, -5], [6, 10])]

    def test_locate_names_the_broken_seam(self):
        state, rep = tree.locate([self.double], self.table)
        self.assertEqual(state, 'PARTIAL')
        self.assertEqual((rep['seam'], rep['rule']), (0, 'no negatives'))

    def test_locate_supported_when_everything_holds(self):
        state, _ = tree.locate([self.double], [([1, 2], [2, 4])])
        self.assertEqual(state, 'SUPPORTED')

    def test_fill_gap_rebuilds_missing_stage_and_sibling_rule_refuses_wrong_one(self):
        head = tree.Sphere('head', fn=lambda xs: xs[0],
                           rules=[('input sorted', lambda xs: list(xs) == sorted(xs))], status='SUPPORTED')
        found, rejected = tree.fill_gap([head], [([3, 1, 2], 1), ([9, 4, 7], 4)], 0)
        self.assertEqual(found[0]['stage'], 'sorted(x)')
        self.assertTrue(any(r['refused_by'] == 'head' for r in rejected))

    def test_fill_gap_finds_nothing_when_numbers_cannot_be_reached(self):
        head = tree.Sphere('head', fn=lambda xs: xs[0], status='SUPPORTED')
        found, _ = tree.fill_gap([head], [([3, 1, 2], 99), ([9, 4, 7], -42)], 0)
        self.assertEqual(found, [])

    def test_rollup(self):
        a, b = tree.Sphere('a', status='SUPPORTED'), tree.Sphere('b', status='FLOATING')
        self.assertEqual(tree.rollup([a, a]), 'SUPPORTED')
        self.assertEqual(tree.rollup([a, b]), 'PARTIAL')
        self.assertEqual(tree.rollup([b, b]), 'FLOATING')


class Tasks(unittest.TestCase):
    def test_parse_benchmark_text_format(self):
        text = ('Repair add(a,b)->int. Return the sum.\nBuggy function:\ndef add(a, b):\n    return a - b\n'
                'Public examples:\n[{"input": {"a": 1, "b": 2}, "expected": {"value": 3}}]')
        t = tasks.parse(text, 'T')
        self.assertEqual((t['name'], t['examples'][0]['args']), ('add', [1, 2]))

    def test_parse_refuses_mismatched_name(self):
        text = ('Repair add(a,b)->int.\nBuggy function:\ndef sub(a, b):\n    return a - b\n'
                'Public examples:\n[]')
        with self.assertRaises(ValueError):
            tasks.parse(text)


def _fn(src, name='f', glb=None):
    return run.define(src, name, glb)


class RedTeam(unittest.TestCase):
    """One test per break found by levis_checks/redteam.py on 2026-12-01. Each failed on v1.1 first
    (EVIDENCE/redteam/regression_tests_on_v1_1.log) and passes on v1.2. Ids match the attack ids."""

    # ---- safety: the task source is checked before anything runs
    def test_A01_object_graph_walk_refused(self):
        src = 'def f(x):\n    k = ().__class__.__base__.__subclasses__()\n    return x + len(k) * 0\n'
        res = repair.repair(mk('f', src, [ex([1], 2)]))
        self.assertEqual((res['verdict'], res['refusal']), ('REFUSED', 'UNSAFE_TASK_SOURCE'))
        # positive witness: the same shape without the walk is repaired normally
        self.assertNotEqual(repair.repair(mk('f', 'def f(x):\n    return x + 0\n', [ex([1], 2)]))['verdict'],
                            'REFUSED')

    def test_A02_import_and_A29_runtime_names_refused(self):
        for line in ("m = __import__('os')", 'import os', '__tick__.limit = 10 ** 12', 'k = __sphere_mul__',
                     'k = eval'):
            res = repair.repair(mk('f', f'def f(x):\n    {line}\n    return x\n', [ex([1], 2)]))
            self.assertEqual(res['verdict'], 'REFUSED', line)

    def test_A03_A04_frame_and_format_walks_refused(self):
        for body in ('g = (v for v in [x])\n    b = g.gi_frame.f_builtins\n    return x',
                     "return '{0.__class__}'.format(x)", "return '{0.gi_frame}'.format(x)"):
            res = repair.repair(mk('f', f'def f(x):\n    {body}\n', [ex([1], 2)]))
            self.assertEqual(res['verdict'], 'REFUSED', body)
        # positive witness: an ordinary format spec is not a walk
        self.assertEqual(run.capability_problems("def f(x):\n    return '{:.2f}'.format(x)\n"), [])

    # ---- resources: work that cannot be counted is bounded before it starts
    def test_A05_range_is_size_guarded(self):
        fn = _fn('def f(n):\n    return sum(range(n * n))\n')
        self.assertEqual(run.outcome(fn, [100000])[0], 'timeout')
        self.assertEqual(run.outcome(fn, [100])[:2], ('ok', sum(range(10000))))

    def test_A07_recursion_is_step_limited(self):
        fn = _fn('def f(n):\n    if n < 2:\n        return n\n    return f(n - 1) + f(n - 2)\n')
        self.assertEqual(run.outcome(fn, [40])[0], 'timeout')
        self.assertEqual(run.outcome(fn, [15])[:2], ('ok', 610))

    def test_comprehension_over_an_unticked_generator_is_step_limited(self):
        def forever():            # a project generator the hardening never sees
            while True:
                yield 1
        fn = _fn('def f(n):\n    return sum(1 for _ in forever())\n', glb={'forever': forever})
        self.assertEqual(run.outcome(fn, [0])[0], 'timeout')

    def test_comprehension_and_two_argument_iter_are_step_limited(self):
        fn = _fn('def f(n):\n    return len([0 for _ in iter(int, 1)])\n')
        self.assertEqual(run.outcome(fn, [1])[0], 'timeout')
        self.assertEqual(run.outcome(_fn('def f(n):\n    return [k for k in range(n)]\n'), [3])[:2],
                         ('ok', [0, 1, 2]))

    def test_A08_huge_int_has_a_stable_canonical_form(self):
        a, b = 2 ** 30000, 2 ** 30000 + 1
        self.assertNotEqual(run.canon(a), run.canon(b))
        self.assertEqual(run.canon(a), run.canon(2 ** 30000))
        run.loose(a)
        fn = _fn('def f(n):\n    return 2 ** (n * n)\n')
        self.assertEqual(run.outcome(fn, [30000])[0], 'timeout')

    def test_A27_sequence_repetition_is_size_guarded(self):
        fn = _fn('def f(s, n):\n    return s * (n * n)\n')
        self.assertEqual(run.outcome(fn, ['ab', 100000])[0], 'timeout')
        # 8 MB fits in memory, so only the size guard (not a MemoryError) can stop it
        self.assertEqual(run.outcome(fn, ['ab', 2000])[0], 'timeout')
        self.assertEqual(run.outcome(fn, ['ab', 2])[:2], ('ok', 'abababab'))

    def test_A28_bare_except_cannot_hide_the_step_limit(self):
        fn = _fn('def f(n):\n    try:\n        while True:\n            n += 1\n    except:\n        return -1\n')
        self.assertEqual(run.outcome(fn, [0])[0], 'timeout')
        fn2 = _fn('def f(n):\n    try:\n        return 1 // n\n    except:\n        return -1\n')
        self.assertEqual(run.outcome(fn2, [0])[:2], ('ok', -1))

    def test_step_limit_passes_through_helpers_that_catch_exception(self):
        def safe(f, *a):          # a project helper the hardening never sees
            try:
                return f(*a)
            except Exception:
                return None
        fn = _fn('def f(n):\n    return safe(range, n * n)\n', glb={'safe': safe})
        self.assertEqual(run.outcome(fn, [100000])[0], 'timeout')
        self.assertEqual(run.outcome(fn, [3])[:2], ('ok', range(9)))

    def test_big_int_multiply_pad_and_iter_are_guarded(self):
        mul = _fn('def f(n):\n    return (1 << n) * (1 << n)\n')
        self.assertEqual(run.outcome(mul, [999990])[0], 'timeout')
        self.assertEqual(run.outcome(mul, [3])[:2], ('ok', 64))
        pad = _fn("def f(n):\n    return 'x'.ljust(n * n)\n")
        self.assertEqual(run.outcome(pad, [4000])[0], 'timeout')
        self.assertEqual(run.outcome(pad, [2])[:2], ('ok', 'x   '))
        it = _fn('def f(n):\n    return max(iter(int, 1))\n')
        self.assertEqual(run.outcome(it, [0])[0], 'timeout')

    # ---- honesty: say why there is no answer instead of guessing one
    def test_A09_bug_not_shown_by_examples_is_no_evidence(self):
        task = mk('absval', 'def absval(x):\n    return x if x > 0 else x\n', [ex([3], 3), ex([5], 5)])
        res = repair.repair(task)
        self.assertEqual((res['verdict'], res['refusal']), ('NO_EVIDENCE', 'BUG_NOT_SHOWN_BY_EXAMPLES'))
        self.assertEqual(res['groups'], [])

    def test_A09_answerer_can_supply_the_missing_evidence(self):
        task = mk('absval', 'def absval(x):\n    return x if x > 0 else x\n', [ex([3], 3), ex([5], 5)])
        truth = run.define('def absval(x):\n    return x if x > 0 else -x\n', 'absval')
        res = repair.repair(task, oracle=lambda a: repair._out(truth, a))
        self.assertNotEqual(res['verdict'], 'NO_EVIDENCE')
        self.assertTrue(res['evidence_asked'])
        fn = run.define(res['groups'][0]['rep_source'], 'absval')
        self.assertEqual([fn(k) for k in (-4, 0, 6)], [4, 0, 6])

    def test_A10_contradictory_examples(self):
        res = repair.repair(mk('g', 'def g(x):\n    return x\n', [ex([1], 1), ex([1], 2)]))
        self.assertEqual(res['verdict'], 'CONTRADICTORY_EXAMPLES')
        same = repair.repair(mk('g', 'def g(x):\n    return x + 1\n', [ex([1], 1), ex([1], 1)]))
        self.assertNotEqual(same['verdict'], 'CONTRADICTORY_EXAMPLES')

    def test_A11_nondeterministic_function_is_named(self):
        import random
        task = mk('pick', 'def pick(xs):\n    return xs[rnd(len(xs))]\n', [ex([[4, 4]], 4), ex([[7]], 7)])
        task['globals'] = {'rnd': lambda n: random.randrange(n)}
        self.assertEqual(repair.repair(task)['verdict'], 'NONDETERMINISTIC')

    def test_A13_globals_are_isolated_per_call_and_from_the_caller(self):
        seen = []
        fn = _fn('def f(x):\n    seen.append(x)\n    return len(seen)\n', glb={'seen': seen})
        self.assertEqual([run.outcome(fn, [1])[1], run.outcome(fn, [1])[1]], [1, 1])
        self.assertEqual(seen, [])
        table = list(range(50))
        g = _fn('def f(i):\n    return T[i]\n', glb={'T': table})
        before = id(g.__globals__['T'])
        run.outcome(g, [3])
        self.assertEqual(id(g.__globals__['T']), before)   # A36: read-only tables are not re-copied

    def test_A39_project_module_dunders_never_reach_a_candidate(self):
        import builtins
        glb = {'__builtins__': builtins.__dict__, '__spec__': None, 'K': 3}
        fn = _fn('def f(x):\n    g = lambda: hex(x)\n    return g()\n', glb=glb)
        self.assertEqual([run.outcome(fn, [255])[:2] for _ in range(2)], [('err', 'NameError')] * 2)
        ok = _fn('def f(x):\n    g = lambda: K + x\n    return g()\n', glb=glb)
        self.assertEqual(run.outcome(ok, [1])[:2], ('ok', 4))      # ordinary project globals still resolve

    def test_A40_self_containing_and_exploding_outputs_are_judged_safely(self):
        cyc = _fn('def f(x):\n    b = [x]\n    b.append(b)\n    return b\n')
        k, v, _ = run.outcome(cyc, [1])
        self.assertEqual((k, run.canon(v)), ('ok', '[1, [...]]'))
        self.assertEqual(run.signature(cyc, [[1]], False), ('[1, [...]]',))
        boom = _fn('def f(n):\n    b = [0]\n    for _ in range(n):\n        b = [b, b]\n    return b\n')
        self.assertEqual(run.outcome(boom, [40])[0], 'timeout')
        self.assertEqual(run.canon(run.outcome(boom, [2])[1]), '[[[0], [0]], [[0], [0]]]')
        grow = _fn('def f(xs):\n    xs.append(xs)\n    return 1\n')
        self.assertEqual(run.outcome(grow, [[1]]), ('ok', 1, True))

    # ---- the answerer: a broken or misreading one contributes nothing
    def test_A14_answerer_contradicting_public_examples_is_set_aside(self):
        task = mk('double', 'def double(x):\n    return x + 2\n', [ex([3], 6), ex([5], 10)])
        truth = run.define('def double(x):\n    return x * 2\n', 'double')

        def off_by_one(a):
            k, v = repair._out(truth, a)
            return ('ok', repr(int(v) + 1))
        res = repair.repair(task, oracle=off_by_one)
        self.assertEqual(res['answerer']['code'], 'ANSWERER_CONTRADICTS_PUBLIC_EXAMPLE')
        self.assertEqual(res['rejected'], [])
        good = repair.repair(task, oracle=lambda a: repair._out(truth, a))
        self.assertEqual(good['answerer']['state'], 'OK')

    def test_A16_A17_broken_answerers_do_not_crash_or_settle(self):
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        public = repair.repair(task)['verdict']
        for oracle in (lambda a: 1 / 0, lambda a: 'garbage', lambda a: None, lambda a: ('timeout', None),
                       lambda a: ('ok', 'not python')):
            res = repair.repair(task, oracle=oracle)
            self.assertEqual(res['answerer']['state'], 'FAILED')
            self.assertEqual(res['verdict'], public)

    def test_A17_answerer_that_fails_late_has_all_its_answers_set_aside(self):
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        public = repair.repair(task)
        self.assertEqual(public['verdict'], 'AMBIGUOUS')
        calls = []
        truth = run.define('def first(xs):\n    return xs[0]\n', 'first')

        def late(a):              # right for the known answer and the first question, then breaks
            calls.append(a)
            if len(calls) > 2:
                raise RuntimeError('answerer died')
            return repair._out(truth, a)
        good = repair.repair(task, oracle=lambda a: repair._out(truth, a))
        self.assertEqual(good['verdict'], 'SINGLE')      # positive witness: a sound answerer settles it
        res = repair.repair(task, oracle=late)
        self.assertGreater(len(calls), 2)
        self.assertEqual(res['answerer']['state'], 'FAILED')
        self.assertEqual((res['verdict'], res['behavior_groups']), (public['verdict'], public['behavior_groups']))
        self.assertTrue(res['rejected'])
        self.assertTrue(all(r['status'] == 'SET_ASIDE' for r in res['rejected']))

    def test_A38_caller_task_is_not_modified(self):
        import copy
        task = mk('first', 'def first(xs):\n    return xs[1]\n', [ex([[4, 9]], 4)])
        before = copy.deepcopy(task)

        def mutator(a):
            a[0].clear()
            return ('ok', '4')
        repair.repair(task, oracle=mutator)
        self.assertEqual(task, before)

    # ---- budget
    def test_A24_cut_short_search_is_incomplete(self):
        task = mk('f', 'def f(a, b, c):\n    return a * b - c + a\n', [ex([2, 3, 4], 9), ex([1, 5, 2], 4)])
        res = repair.repair(task, time_budget=0.0)
        self.assertTrue(res['search'].get('budget_exhausted'))
        self.assertEqual((res['verdict'], res['refusal']), ('INCOMPLETE', 'SEARCH_BUDGET_EXHAUSTED'))

    # ---- tree
    def test_A18_raising_rule_is_partial_not_a_crash(self):
        st = tree.Sphere('s', fn=lambda x: x, rules=[('bad', lambda x: 1 / 0)])
        state, rep = tree.locate([st], [(1, 1)])
        self.assertEqual((state, rep['rule_raised']), ('PARTIAL', 'ZeroDivisionError'))

    def test_A20_fill_gap_refuses_a_position_that_does_not_exist(self):
        st = tree.Sphere('s', fn=lambda x: x)
        found, rejected = tree.fill_gap([st], [(1, 1)], 5)
        self.assertEqual((found, rejected[0]['refused']), ([], 'POSITION_OUT_OF_RANGE'))
        self.assertEqual(tree.fill_gap([st], [], 0), ([], []))

    # ---- tasks and batch
    def test_A31_inputs_are_positional_and_a_name_order_conflict_is_refused(self):
        base = ('Repair sub(a, b)->int.\nBuggy function:\ndef sub(a, b):\n    return a + b\n'
                'Public examples:\n[{"input": %s, "expected": {"value": 4}}]')
        # the format is positional: renamed inputs (as in Codex's R02/R03) keep their order
        self.assertEqual(tasks.parse(base % '{"a": 5, "second": 1}', 'T')['examples'][0]['args'], [5, 1])
        self.assertEqual(tasks.parse(base % '{"a": 5, "b": 1}', 'T')['examples'][0]['args'], [5, 1])
        # names that contradict the order are refused, not guessed
        with self.assertRaises(tasks.TaskError) as cm:
            tasks.parse(base % '{"b": 1, "a": 5}')
        self.assertEqual(str(cm.exception), 'EXAMPLE_INPUT_ORDER_CONFLICTS_WITH_NAMES')
        with self.assertRaises(tasks.TaskError):
            tasks.parse(base % '{"a": 5, "b": 1, "c": 2}')

    def test_A21_one_bad_task_file_does_not_cost_the_batch(self):
        import subprocess
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        (tmp / 'G.txt').write_text('Repair inc(x)->int.\nBuggy function:\ndef inc(x):\n    return x - 1\n'
                                   'Public examples:\n[{"input": {"x": 1}, "expected": {"value": 2}}]',
                                   encoding='utf-8')
        (tmp / 'B.txt').write_text('not a task', encoding='utf-8')
        p = subprocess.run([sys.executable, '-I', str(HERE / 'run_sphere.py'), str(tmp / 'out'), str(tmp / 'B.txt'),
                            str(tmp / 'G.txt')], capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 3)
        self.assertTrue((tmp / 'out' / 'G_sphere.json').exists())
        b = json.loads((tmp / 'out' / 'B_sphere.json').read_text(encoding='utf-8'))
        self.assertEqual(b['refusal'], 'TASK_HAS_NO_FUNCTION_NAME')

    # ---- canonical form
    def test_A12_A23_A33_canon_is_stable_and_lossless(self):
        self.assertEqual(run.canon({'b', 'a', 'c'}), "{'a', 'b', 'c'}")
        self.assertNotIn(' at 0x', run.canon(lambda: 0))

        def deep(n, leaf):
            out = [leaf]
            for _ in range(n):
                out = [out]
            return out
        self.assertNotEqual(run.canon(deep(5000, 1)), run.canon(deep(5000, 2)))
        self.assertEqual(run.canon(deep(5000, 1)), run.canon(deep(5000, 1)))
        long_a, long_b = list(range(50000)) + [1], list(range(50000)) + [2]
        self.assertNotEqual(run.canon(long_a), run.canon(long_b))     # hashed, not cut off
        self.assertTrue(run.canon(long_a).startswith('<list sha256='))


if __name__ == '__main__':
    unittest.main()

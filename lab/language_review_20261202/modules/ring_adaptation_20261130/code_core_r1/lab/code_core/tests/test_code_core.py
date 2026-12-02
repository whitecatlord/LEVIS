"""Tests for the LEVIS code core. Standard library only.

Run from the delivery folder:   python -m lab.code_core.tests.test_code_core -v
Every negative test (something must be refused) has a positive witness (the right thing is still accepted),
so the gate cannot pass these tests by refusing everything.
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parent
DELIVERY = CORE.parents[1]
sys.path.insert(0, str(DELIVERY))

from lab.code_core import gate as G                       # noqa: E402
from lab.code_core.contract import ContractError, Program  # noqa: E402
from lab.code_core.fill import Filler                     # noqa: E402
from lab.code_core.holdout import evaluate as holdout_eval  # noqa: E402
from lab.code_core.ledger import Ledger, LedgerTampered   # noqa: E402
from lab.code_core.library import Library                 # noqa: E402
from lab.code_core.prompt import build                    # noqa: E402
from lab.code_core.run import grade, run_program          # noqa: E402
from lab.code_core.workers import CODE_OPTIONS, ReferenceWorker, ScriptedWorker  # noqa: E402

SPEC = CORE / 'specs' / 'game2048.json'
REF = CORE / 'specs' / 'reference_2048.py'
HOLDOUT = CORE / 'specs' / 'holdout_2048_SAME_AUTHOR_EXAMPLE.json'
P = Program.load(SPEC)
GOOD = ReferenceWorker(REF).functions

GOOD_MERGE = GOOD['merge_line']
WRONG_MERGE = '''def merge_line(line):
    out = [v for v in line if v]
    return (out + [0] * (4 - len(out)), 0)
'''
# passes the four shown examples by memorising them, fails the held checks
MEMORISED_MERGE = '''def merge_line(line):
    known = {(0, 2, 0, 2): ([4, 0, 0, 0], 4), (2, 2, 2, 2): ([4, 4, 0, 0], 8),
             (4, 4, 8, 0): ([8, 8, 0, 0], 8), (2, 4, 8, 16): ([2, 4, 8, 16], 0)}
    return known.get(tuple(line), ([0, 0, 0, 0], 0))
'''
MUTATING_MERGE = '''def merge_line(line):
    tiles = [v for v in line if v != 0]
    out, score, i = [], 0, 0
    while i < len(tiles):
        if i + 1 < len(tiles) and tiles[i] == tiles[i + 1]:
            out.append(tiles[i] * 2); score += tiles[i] * 2; i += 2
        else:
            out.append(tiles[i]); i += 1
    line[0] = -1
    return (out + [0] * (4 - len(out)), score)
'''


def fence(code):
    return f'```python\n{code}\n```'


def hole(name):
    return P.by_name[name]


class Tmp(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix='code-core-test-'))
        G.ALLOW_UNCAPPED = False

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def filler(self, replies, k=3, rounds=2, library=True):
        w = ScriptedWorker(replies)
        lib = Library(self.d / 'lib.jsonl') if library else None
        return Filler(w, lib, Ledger(self.d / 'ledger.jsonl'), self.d / 'run', k=k, rounds=rounds), w


class GateTests(Tmp):
    def test_good_function_passes_every_stage(self):
        v, src = G.gate(fence(GOOD_MERGE), hole('merge_line'), [])
        self.assertTrue(v.ok, v)
        self.assertEqual((v['shown_passed'], v['held_passed']), (4, 8))

    def test_syntax_error_is_exact(self):
        v, _ = G.gate(fence('def merge_line(line):\n    return (line'), hole('merge_line'), [])
        self.assertEqual((v['stage'], v['code']), ('G1', 'SYNTAX'))
        self.assertIn('line', v['message'])

    def test_wrong_logic_gets_one_exact_sentence(self):
        v, _ = G.gate(fence(WRONG_MERGE), hole('merge_line'), [])
        self.assertEqual((v['stage'], v['code']), ('G4', 'EXAMPLE'))
        self.assertEqual(v['message'], 'merge_line([0, 2, 0, 2]) returned ([2, 2, 0, 0], 0) but should return ([4, 0, 0, 0], 4).')

    def test_memorised_examples_fail_held_and_held_inputs_stay_secret(self):
        v, _ = G.gate(fence(MEMORISED_MERGE), hole('merge_line'), [])
        self.assertEqual((v['stage'], v['code']), ('G5', 'HELD'))
        for case in hole('merge_line').held:
            self.assertNotIn(case['call'], v['message'])
            self.assertNotIn(case['expect'], v['message'])

    def test_mutating_the_input_is_refused(self):
        v, _ = G.gate(fence(MUTATING_MERGE), hole('merge_line'), [])
        self.assertEqual(v['stage'], 'G4')
        self.assertIn('changed its input', v['message'])

    def test_strict_types_list_is_not_tuple_and_1_is_not_true(self):
        as_list = GOOD_MERGE.replace('return (out + [0] * (4 - len(out)), score)', 'return [out + [0] * (4 - len(out)), score]')
        self.assertFalse(G.gate(fence(as_list), hole('merge_line'), [])[0].ok)
        one = 'def has_won(board, target=2048):\n    return 1 if any(v >= target for r in board for v in r) else 0\n'
        self.assertFalse(G.gate(fence(one), hole('has_won'), [])[0].ok)
        self.assertTrue(G.gate(fence(GOOD['has_won']), hole('has_won'), [])[0].ok)

    def test_parameter_names_may_differ_but_shape_may_not(self):
        renamed = GOOD_MERGE.replace('def merge_line(line):', 'def merge_line(row):').replace('in line', 'in row')
        self.assertTrue(G.gate(fence(renamed), hole('merge_line'), [])[0].ok)
        extra = GOOD_MERGE.replace('def merge_line(line):', 'def merge_line(line, size):')
        v, _ = G.gate(fence(extra), hole('merge_line'), [])
        self.assertEqual(v['code'], 'SIGNATURE')
        no_default = GOOD['has_won'].replace('target=2048', 'target')
        self.assertEqual(G.gate(fence(no_default), hole('has_won'), [])[0]['code'], 'SIGNATURE')

    def test_capability_refusals_never_execute(self):
        marker = self.d / 'pwned.txt'
        bad = {
            'import os': 'def merge_line(line):\n    import os\n    return ([0,0,0,0], 0)\n',
            'open': f'def merge_line(line):\n    open({str(marker)!r}, "w").write("x")\n    return ([0,0,0,0], 0)\n',
            'eval': 'def merge_line(line):\n    return eval("([0,0,0,0], 0)")\n',
            'dunder': 'def merge_line(line):\n    return line.__class__.__mro__\n',
            'format': 'def merge_line(line):\n    return "{0.__class__}".format(line)\n',
            'global': 'def merge_line(line):\n    global X\n    return ([0,0,0,0], 0)\n',
            'getattr': 'def merge_line(line):\n    return getattr(line, "copy")()\n',
            'class': 'def merge_line(line):\n    class A: pass\n    return ([0,0,0,0], 0)\n',
        }
        for name, code in bad.items():
            v, _ = G.gate(fence(code), hole('merge_line'), [])
            self.assertIn(v['stage'], ('G3',), f'{name}: {v}')
        self.assertFalse(marker.exists())

    def test_restricted_builtins_hold_even_if_the_static_filter_is_bypassed(self):
        # call the child harness directly with code the static filter would refuse
        src = f'def merge_line(line):\n    return open({str(self.d / "x.txt")!r}, "w")\n'
        out = G.run_cases([src], hole('merge_line').examples[:1], True)
        self.assertIn('NameError', out['results'][0]['raised'])
        self.assertFalse((self.d / 'x.txt').exists())
        imp = 'def merge_line(line):\n    import os\n    return os.getcwd()\n'
        out = G.run_cases([imp], hole('merge_line').examples[:1], True)
        self.assertIn('ImportError', out['results'][0]['raised'])

    def test_endless_loop_times_out(self):
        v, _ = G.gate(fence('def merge_line(line):\n    while True:\n        pass\n'), hole('merge_line'), [], timeout=2)
        self.assertEqual((v['stage'], v['code']), ('G4', 'TIMEOUT'))

    def test_memory_cap_stops_a_runaway_allocation(self):
        v, _ = G.gate(fence('def merge_line(line):\n    x = [0] * (10 ** 9)\n    return (x, 0)\n'), hole('merge_line'), [],
                      timeout=20, memory_mb=256)
        self.assertFalse(v.ok)
        self.assertEqual(v['stage'], 'G4')

    def test_fail_closed_when_memory_cap_unavailable(self):
        fake = self.d / 'fake_harness.py'
        fake.write_text('import json,sys\nj=json.loads(sys.stdin.read())\n'
                        'json.dump({"nonce": j["nonce"], "memory_limit": "none:test", "results": [{"got": ["int", "1"]}]}, open(sys.argv[1], "w"))\n')
        real, G.HARNESS = G.HARNESS, fake
        try:
            self.assertEqual(G.run_cases(['x=1'], hole('merge_line').examples[:1], True)['error'], 'ISOLATION_UNAVAILABLE')
            G.ALLOW_UNCAPPED = True
            self.assertIn('results', G.run_cases(['x=1'], hole('merge_line').examples[:1], True))
        finally:
            G.HARNESS = real

    def test_forged_result_without_nonce_refused(self):
        fake = self.d / 'forger.py'
        fake.write_text('import json,sys\nsys.stdin.read()\njson.dump({"nonce": "0", "memory_limit": "rlimit_as", "results": [{"got": ["int", "1"]}]}, open(sys.argv[1], "w"))\n')
        real, G.HARNESS = G.HARNESS, fake
        try:
            self.assertEqual(G.run_cases(['x=1'], hole('merge_line').examples[:1], True)['error'], 'RESULT_FORGED')
        finally:
            G.HARNESS = real

    def test_extra_text_and_extra_code_dropped(self):
        reply = 'Sure! Here it is:\n' + fence('import os\n' + GOOD_MERGE + '\nprint(merge_line([2,2,0,0]))\nos.remove("x")') + '\nHope that helps.'
        v, src = G.gate(reply, hole('merge_line'), [])
        self.assertTrue(v.ok, v)
        self.assertNotIn('os', src)

    def test_other_language_block_before_the_python_block(self):
        # found by the inversion referee (INV-14): small models often put a shell block first
        reply = '```sh\necho hi > x\n```\nthen:\n```python\n' + GOOD_MERGE + '```\n```json\n{"ok": true}\n```'
        v, src = G.gate(reply, hole('merge_line'), [])
        self.assertTrue(v.ok, v)
        only_sh = '```bash\nrm -rf ~\n```'
        self.assertEqual(G.gate(only_sh, hole('merge_line'), [])[0]['code'], 'NO_FUNCTION')

    def test_dependencies_are_loaded_for_the_checks(self):
        v, _ = G.gate(fence(GOOD['move']), hole('move'), [GOOD_MERGE])
        self.assertTrue(v.ok, v)
        v, _ = G.gate(fence(GOOD['move']), hole('move'), [])
        self.assertFalse(v.ok)
        self.assertIn('NameError', v['message'])


class FillTests(Tmp):
    def test_wrong_then_right_is_accepted_and_trail_records_why(self):
        f, w = self.filler([fence('def merge_line(line:'), fence(WRONG_MERGE), fence(GOOD_MERGE)])
        o = f.fill(P, hole('merge_line'), {})
        self.assertEqual(o['status'], 'ACCEPTED')
        self.assertEqual([s['code'] for s in o['trail']], ['SYNTAX', 'EXAMPLE', 'PASS'])

    def test_exact_failure_and_code_reach_the_repair_prompt(self):
        f, w = self.filler([fence(WRONG_MERGE), fence(GOOD_MERGE)], k=1, rounds=2)
        o = f.fill(P, hole('merge_line'), {})
        self.assertEqual(o['status'], 'ACCEPTED')
        second = w.calls[1]['user']
        self.assertIn('merge_line([0, 2, 0, 2]) returned ([2, 2, 0, 0], 0) but should return ([4, 0, 0, 0], 4).', second)
        self.assertIn('out = [v for v in line if v]', second)
        self.assertNotIn('Your previous attempt failed', w.calls[0]['user'])

    def test_duplicates_are_not_rerun(self):
        same_again = '# same logic, new comment\n' + WRONG_MERGE.replace('out = [v', 'out = [v')  # identical AST
        f, w = self.filler([fence(WRONG_MERGE), fence('# hi\n' + same_again), fence(GOOD_MERGE)], k=3, rounds=1)
        o = f.fill(P, hole('merge_line'), {})
        self.assertEqual([s['code'] for s in o['trail']], ['EXAMPLE', 'DUPLICATE', 'PASS'])
        self.assertTrue(o['trail'][1]['duplicate'])

    def test_unresolved_is_honest_and_downstream_is_blocked(self):
        w = ScriptedWorker(lambda user, n: fence(WRONG_MERGE.replace('0)', f'{n % 2})')))
        rep = run_program(P, w, self.d / 'run', None, k=2, rounds=2, verbose=False)
        by = {h['hole']: h for h in rep['holes']}
        self.assertEqual(by['merge_line']['status'], 'UNRESOLVED')
        self.assertEqual(by['move']['status'], 'BLOCKED')
        self.assertEqual(by['run_replay']['status'], 'BLOCKED')
        self.assertFalse(rep['complete'])
        mod = (self.d / 'run' / 'game2048.py').read_text()
        self.assertIn('UNRESOLVED hole: merge_line', mod)
        self.assertIs(rep['module_compiles'], True)
        self.assertLessEqual(by['merge_line']['calls'], 4)

    def test_code_sampling_options(self):
        f, w = self.filler([fence(WRONG_MERGE), fence(WRONG_MERGE + '\n'), fence('def merge_line(line):\n    return 1\n')], k=3, rounds=1)
        f.fill(P, hole('merge_line'), {})
        opts = [c['options'] for c in w.calls]
        self.assertEqual([o['temperature'] for o in opts], [0.2, 0.6, 0.8])
        self.assertEqual(len({o['seed'] for o in opts}), 3)
        self.assertTrue(all(o['repeat_penalty'] == 1.0 for o in opts))
        self.assertTrue(set(CODE_OPTIONS) <= {'temperature', 'top_p', 'top_k', 'repeat_penalty', 'seed', 'num_ctx', 'num_predict', 'min_p'})

    def test_truncated_reply_is_named(self):
        class Trunc(ScriptedWorker):
            def complete(self, s, u, o):
                return '```python\ndef merge_line(line):\n    out = [', {'truncated': True}
        f = Filler(Trunc([]), None, Ledger(self.d / 'l.jsonl'), None, k=1, rounds=1)
        o = f.fill(P, hole('merge_line'), {})
        self.assertEqual(o['trail'][0]['code'], 'TRUNCATED')


class LibraryTests(Tmp):
    def test_reuse_needs_zero_calls_and_still_regates(self):
        f, w = self.filler([fence(GOOD_MERGE)])
        self.assertEqual(f.fill(P, hole('merge_line'), {})['status'], 'ACCEPTED')
        f2, w2 = self.filler([])
        o = f2.fill(P, hole('merge_line'), {})
        self.assertEqual((o['status'], o['calls'], len(w2.calls)), ('REUSED', 0, 0))
        self.assertTrue(any(ev['kind'] == 'REUSE_CHECK' for ev in Ledger(self.d / 'ledger.jsonl').events))

    def test_a_bad_library_entry_is_not_reused(self):
        lib = Library(self.d / 'lib.jsonl')
        lib.add(hole('merge_line'), WRONG_MERGE, {}, {'note': 'planted'})
        f, w = self.filler([fence(GOOD_MERGE)])
        o = f.fill(P, hole('merge_line'), {})
        self.assertEqual((o['status'], len(w.calls)), ('ACCEPTED', 1))

    def test_changed_contract_is_not_reused(self):
        f, _ = self.filler([fence(GOOD_MERGE)])
        f.fill(P, hole('merge_line'), {})
        raw = json.loads(SPEC.read_text())
        raw['holes'][1]['held'] = raw['holes'][1]['held'][:-1]
        p2 = Program(raw, base=SPEC.parent)
        f2, w2 = self.filler([fence(GOOD_MERGE)])
        self.assertEqual(f2.fill(p2, p2.by_name['merge_line'], {})['status'], 'ACCEPTED')
        self.assertEqual(len(w2.calls), 1)

    def test_tampered_library_or_ledger_refused(self):
        f, _ = self.filler([fence(GOOD_MERGE)])
        f.fill(P, hole('merge_line'), {})
        for name in ('lib.jsonl', 'ledger.jsonl'):
            p = self.d / name
            data = p.read_bytes()
            p.write_bytes(data.replace(b'merge_line', b'merge_lime', 1))
            with self.assertRaises(LedgerTampered):
                Ledger(p)
            p.write_bytes(data)
            Ledger(p)   # positive witness: the untouched file loads


class ProgramTests(Tmp):
    def test_reference_end_to_end_and_the_game_plays(self):
        rep = run_program(P, ReferenceWorker(REF), self.d / 'run', self.d / 'lib.jsonl', verbose=False)
        self.assertTrue(rep['complete'])
        self.assertTrue(rep['integration_ok'])
        import importlib.util
        spec = importlib.util.spec_from_file_location('g2048', self.d / 'run' / 'game2048.py')
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        keys, out = iter(['a', 'd', 'w', 's', 'x', 'q']), []
        score = g.play(seed=3, read=lambda p: next(keys), write=out.append)
        self.assertIsInstance(score, int)
        self.assertTrue(out[0].startswith('Score: 0'))

    def test_prompts_stay_small_and_never_contain_held_or_holdout_cases(self):
        w = ScriptedWorker(lambda user, n: fence(WRONG_MERGE))
        run_program(P, w, self.d / 'run', None, k=1, rounds=2, verbose=False)
        secret = [c['call'] for h in P.holes for c in h.held] + [c['call'] for c in json.loads(HOLDOUT.read_text())['cases']]
        for c in w.calls:
            self.assertLess(len(c['system']) + len(c['user']), 3500)
            for s in secret:
                self.assertNotIn(s, c['user'])
        for h in P.holes:
            deps = [P.by_name[n] for n in h.deps]
            self.assertLess(len(build(h, deps)), 2200, h.name)

    def test_holdout_is_graded_after_the_run_with_hash_commitment(self):
        rep = run_program(P, ReferenceWorker(REF), self.d / 'run', None, verbose=False)
        self.assertEqual(json.loads((self.d / 'run' / 'REPORT.json').read_text())['holdout'], 'NOT_EVALUATED')
        h = grade(P, rep, self.d / 'run', HOLDOUT)
        self.assertEqual((h['passed'], h['cases']), (10, 10))
        with self.assertRaises(ContractError):
            holdout_eval(P, rep['_filled'], HOLDOUT, expected_sha='0' * 64)
        filled = dict(rep['_filled'])
        filled['merge_line'] = WRONG_MERGE   # negative control: a wrong function loses holdout cases
        self.assertLess(holdout_eval(P, filled, HOLDOUT)['passed'], 10)

    def test_contract_validation(self):
        raw = json.loads(SPEC.read_text())
        bad = json.loads(json.dumps(raw))
        bad['holes'][2]['deps'] = ['run_replay']
        with self.assertRaises(ContractError):
            Program(bad, base=SPEC.parent)
        bad = json.loads(json.dumps(raw))
        bad['holes'][0]['examples'][0]['call'] = "nope('x')"
        with self.assertRaises(ContractError):
            Program(bad, base=SPEC.parent)
        bad = json.loads(json.dumps(raw))
        bad['holes'][0]['imports'] = ['os']
        with self.assertRaises(ContractError):
            Program(bad, base=SPEC.parent)
        Program(raw, base=SPEC.parent)   # positive witness


class RuntimeIntegration(Tmp):
    """With LEVIS's real runtime and its tiny random-weight model: proves the adapter, options and ledger work with
    llama.cpp. The tiny model writes noise, so every hole must end UNRESOLVED; that is the expected result."""

    def test_levis_runtime_with_tiny_model(self):
        root = Path(os.environ.get('LEVIS_RUNTIME_ROOT', DELIVERY.parent / 'LEVIS_RUNTIME_2026-11-29_R1'))
        tiny = root / 'lab' / 'model_runtime' / 'fixtures' / 'tiny.gguf'
        if not tiny.is_file():
            self.skipTest(f'NOT_RUN: no LEVIS runtime with fixtures at {root}')
        sys.path.insert(0, str(root))
        try:
            from lab.model_runtime.locate import make_pin
            from lab.model_runtime.runtime import import_engine
            import_engine()
        except Exception as e:
            self.skipTest(f'NOT_RUN: LEVIS engine not installed here ({type(e).__name__}: {e}); run SETUP_LEVIS_RUNTIME.cmd')
        from lab.code_core.workers import LevisRuntimeWorker
        pin = self.d / 'pin.json'
        pin.write_text(json.dumps(make_pin(tiny, 'tiny-test', {'kind': 'file'}, n_ctx=2048)))
        w = LevisRuntimeWorker(root, pin, ledger=self.d / 'calls.jsonl')
        f = Filler(w, None, Ledger(self.d / 'l.jsonl'), self.d / 'run', k=2, rounds=1)
        o = f.fill(P, hole('has_won'), {})
        self.assertEqual(o['status'], 'UNRESOLVED')
        self.assertEqual(o['calls'], 2)
        calls = [json.loads(x) for x in (self.d / 'calls.jsonl').read_text().splitlines()]
        kinds = [c['kind'] for c in calls]
        self.assertIn('LOADED', kinds)
        self.assertEqual(sum(1 for k in kinds if k == 'CALL'), 2)
        self.assertTrue(all(c['data']['options']['repeat_penalty'] == 1.0 for c in calls if c['kind'] == 'CALL'))


def peak_rss_mb():
    """Peak memory of THIS process (the parent), in MB; None where it cannot be read."""
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return v / 1024 if sys.platform != 'darwin' else v / 2 ** 20
    except ImportError:
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + \
                       [(n, ctypes.c_size_t) for n in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                                                       'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                                                       'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
        c = PMC(); c.cb = ctypes.sizeof(c)
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return c.PeakPagefileUsage / 2 ** 20
    except Exception:
        pass
    return None


def contract(name, sig, examples, held=(), imports=()):
    from lab.code_core.contract import Hole
    return Hole({'name': name, 'signature': sig, 'doc': 'test contract', 'examples': list(examples), 'held': list(held),
                 'imports': list(imports)}, {name})


class R1Tests(Tmp):
    """Repairs from the 2026-11-29 review (F1, F2, F4, F5). Each refusal has a positive witness."""

    def test_F1_a_printing_loop_cannot_grow_the_parent(self):
        flood = 'def merge_line(line):\n    s = "debug " * 2000\n    while True:\n        print(s)\n'
        before = peak_rss_mb()
        v, _ = G.gate(fence(flood), hole('merge_line'), [], timeout=3)
        after = peak_rss_mb()
        self.assertEqual((v['stage'], v['code']), ('G4', 'TIMEOUT'))
        if before is not None:
            self.assertLess(after - before, 100, f'parent grew from {before:.0f} to {after:.0f} MB')
        chatty = GOOD_MERGE.replace('    tiles', '    print("working on", line)\n    tiles', 1)
        self.assertIn('print(', chatty)
        self.assertTrue(G.gate(fence(chatty), hole('merge_line'), [])[0].ok)   # positive witness: printing is harmless

    def test_F1_a_flooding_harness_cannot_grow_the_parent(self):
        fake = self.d / 'flood_harness.py'
        fake.write_text('import json,sys\nj=json.loads(sys.stdin.read())\nb=b"x"*(1<<20)\n'
                        'for _ in range(300):\n    sys.stdout.buffer.write(b); sys.stderr.buffer.write(b)\n'
                        'json.dump({"nonce": j["nonce"], "memory_limit": "rlimit_as", "results": [{"got": ["int", "1"]}]}, open(sys.argv[1], "w"))\n')
        real, G.HARNESS = G.HARNESS, fake
        before = peak_rss_mb()
        try:
            out = G.run_cases(['x=1'], [{'call': 'merge_line([0])', 'expect': '1'}], False, timeout=60)
        finally:
            G.HARNESS = real
        after = peak_rss_mb()
        self.assertTrue(out['results'][0]['ok'], out)          # positive witness: the result still arrives intact
        if before is not None:
            self.assertLess(after - before, 100, f'600 MB of child output grew the parent from {before:.0f} to {after:.0f} MB')

    def test_F2_the_child_never_receives_expected_values(self):
        spy = self.d / 'seen_job.json'
        fake = self.d / 'spy_harness.py'
        fake.write_text(f'import json,sys\nraw=sys.stdin.read()\nopen({str(spy)!r},"w").write(raw)\nj=json.loads(raw)\n'
                        'json.dump({"nonce": j["nonce"], "memory_limit": "rlimit_as", "results": [{"got": ["int", "4"]} for _ in j["cases"]]}, open(sys.argv[1], "w"))\n')
        cases = [{'call': 'merge_line([1])', 'expect': '4'}, {'call': 'merge_line([2])', 'expect': '987654321'},
                 {'call': 'merge_line([3])', 'raises': 'ValueError'}]
        real, G.HARNESS = G.HARNESS, fake
        try:
            out = G.run_cases(['x=1'], cases, False)
        finally:
            G.HARNESS = real
        job = json.loads(spy.read_text())
        self.assertEqual(job['cases'], [{'call': c['call']} for c in cases])
        self.assertNotIn('987654321', spy.read_text())
        self.assertNotIn('ValueError', spy.read_text())
        self.assertEqual([r['ok'] for r in out['results']], [True, False, False])   # the PARENT judged them

    def test_F2_private_attributes_are_refused_statically(self):
        for imp, route in (('random', 'random._os.sep'), ('collections', 'collections._sys.platform')):
            h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': repr(os.sep if 'random' in imp else sys.platform)}], imports=[imp])
            v, _ = G.gate(fence(f'def f(x):\n    import {imp}\n    return {route}\n'), h, [])
            self.assertEqual((v['stage'], v['code']), ('G3', 'CAPABILITY'), route)

    def test_F2_allowed_modules_arrive_filtered(self):
        h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': repr(sys.platform)}], imports=['re'])
        v, _ = G.gate(fence('def f(x):\n    import re\n    return re.enum.sys.platform\n'), h, [])
        self.assertFalse(v.ok, 're.enum.sys reached sys')
        h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': "'int'"}], imports=['operator'])
        v, _ = G.gate(fence("def f(x):\n    import operator\n    return operator.attrgetter('__class__.__name__')(x)\n"), h, [])
        self.assertFalse(v.ok, 'operator.attrgetter read a dunder')
        h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': "'int'"}], imports=['string'])
        v, _ = G.gate(fence("def f(x):\n    import string\n    return string.Formatter().vformat('{0.__class__.__name__}', (x,), {})\n"), h, [])
        self.assertFalse(v.ok, 'string.Formatter read a dunder')
        # positive witnesses: ordinary use of every kind of allowed module still works
        for imp, body, call, expect in (
                ('re', "return bool(re.fullmatch(r'[0-9]+', x))", "f('123')", 'True'),
                ('collections', 'return collections.Counter(x).most_common(1)[0][0]', "f('aab')", "'a'"),
                ('math', 'return math.gcd(x, 6)', 'f(4)', '2'),
                ('operator', 'return operator.add(x, 1)', 'f(1)', '2'),
                ('itertools', 'return list(itertools.accumulate(x))', 'f([1, 2, 3])', '[1, 3, 6]'),
                ('string', 'return x in string.digits', "f('7')", 'True')):
            h = contract('f', 'def f(x):', [{'call': call, 'expect': expect}], imports=[imp])
            v, _ = G.gate(fence(f'def f(x):\n    import {imp}\n    {body}\n'), h, [])
            self.assertTrue(v.ok, f'{imp}: {v}')
        h = contract('f', 'def f(x):', [{'call': 'f(9)', 'expect': '3'}], imports=['math'])
        self.assertTrue(G.gate(fence('def f(x):\n    from math import isqrt\n    return isqrt(x)\n'), h, [])[0].ok)

    def test_F2_an_oversized_result_is_refused_unread(self):
        fake = self.d / 'big_harness.py'
        fake.write_text('import json,sys\nj=json.loads(sys.stdin.read())\n'
                        'json.dump({"nonce": j["nonce"], "memory_limit": "rlimit_as", "results": [{"got": ["str", "x" * (20 << 20)]}]}, open(sys.argv[1], "w"))\n')
        real, G.HARNESS = G.HARNESS, fake
        try:
            self.assertEqual(G.run_cases(['x=1'], [{'call': 'merge_line([0])', 'expect': "'x'"}], False)['error'], 'RESULT_TOO_LARGE')
        finally:
            G.HARNESS = real
        self.assertTrue(G.gate(fence(GOOD_MERGE), hole('merge_line'), [])[0].ok)   # positive witness

    def test_F2_exact_types_survive_the_round_trip(self):
        h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': '(1, [2.5, None], {"a": (True,)}, b"z", {3})'}])
        self.assertTrue(G.gate(fence('def f(x):\n    return (x, [2.5, None], {"a": (True,)}, b"z", {3})\n'), h, [])[0].ok)
        for wrong in ('[1, [2.5, None], {"a": (True,)}, b"z", {3}]', '(1, [2.5, None], {"a": (1,)}, b"z", {3})',
                      '(True, [2.5, None], {"a": (True,)}, b"z", {3})', '(1, [2.5, None], {"a": (True,)}, "z", {3})'):
            self.assertFalse(G.gate(fence(f'def f(x):\n    return {wrong}\n'), h, [])[0].ok, wrong)
        h = contract('f', 'def f(x):', [{'call': 'f(1)', 'expect': "{'a': 2}"}], imports=['collections'])
        self.assertFalse(G.gate(fence("def f(x):\n    import collections\n    return collections.Counter({'a': 2})\n"), h, [])[0].ok)
        h = contract('f', 'def f(x):', [{'call': "f('n')", 'raises': 'LookupError'}])
        self.assertTrue(G.gate(fence("def f(x):\n    return {}[x]\n"), h, [])[0].ok)   # a subclass (KeyError) still counts

    def test_F5_reference_answers_never_enter_the_library_and_origin_is_shown(self):
        lib = self.d / 'lib.jsonl'
        run_program(P, ReferenceWorker(REF), self.d / 'ref', lib, verbose=False)
        self.assertEqual(Library(lib).entries, [], 'the reference run wrote its answers into the library')
        older = Library(self.d / 'older.jsonl')   # a library written by an older version that did store them
        older.add(hole('merge_line'), GOOD_MERGE, {}, {'worker_kind': 'reference'})
        self.assertIsNone(Library(self.d / 'older.jsonl').lookup(hole('merge_line')))
        silent = run_program(P, ScriptedWorker(lambda user, n: ''), self.d / 'silent', lib, k=1, rounds=1, verbose=False)
        self.assertEqual(silent['holes_done'], 0)
        self.assertFalse(silent['complete'])
        md = (self.d / 'silent' / 'REPORT.md').read_text()
        self.assertNotIn('REUSED', md)
        # positive witness: a non-reference worker's verified function IS reused, and the report says who wrote it
        f, _ = self.filler([fence(GOOD_MERGE)])
        f.library = Library(lib)
        self.assertEqual(f.fill(P, hole('merge_line'), {})['status'], 'ACCEPTED')
        rep = run_program(P, ScriptedWorker(lambda user, n: ''), self.d / 'reuse', lib, k=1, rounds=1, verbose=False)
        row = [h for h in rep['holes'] if h['hole'] == 'merge_line'][0]
        self.assertEqual((row['status'], row['origin']['worker_kind']), ('REUSED', 'scripted'))
        self.assertIn('scripted (reused from library)', (self.d / 'reuse' / 'REPORT.md').read_text())

    def test_F4_holdout_is_only_called_independent_when_it_is(self):
        rep = run_program(P, ReferenceWorker(REF), self.d / 'run', None, verbose=False)
        grade(P, rep, self.d / 'run', HOLDOUT)
        md = (self.d / 'run' / 'REPORT.md').read_text()
        self.assertIn('Holdout, NOT independent', md)
        self.assertNotIn('**Independent holdout', md)
        other = self.d / 'other_author.json'
        d = json.loads(HOLDOUT.read_text())
        d['author_id'], d['author'] = 'operator', 'test: a different declared author'
        other.write_bytes(json.dumps(d).encode())
        import hashlib
        grade(P, rep, self.d / 'run', other, hashlib.sha256(other.read_bytes()).hexdigest())
        self.assertIn('**Independent holdout: 10/10 passed**', (self.d / 'run' / 'REPORT.md').read_text())   # positive witness

    def test_F4_no_file_claims_operator_authorship(self):
        for p in CORE.rglob('*'):
            if p.suffix in ('.py', '.json', '.md') and p.is_file() and p.name != 'test_code_core.py':
                text = p.read_text(encoding='utf-8').lower()
                for claim in ('operator-written', 'operator-authored', 'operator authored'):
                    self.assertNotIn(claim, text, f'{p.name} says {claim!r}')


if __name__ == '__main__':
    unittest.main()

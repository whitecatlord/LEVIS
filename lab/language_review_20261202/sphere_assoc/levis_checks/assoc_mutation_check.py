"""Do the association tests bite? Break one guard at a time in a temporary copy; test_assoc.py must fail.

    python -I levis_checks/assoc_mutation_check.py

Each mutant removes a protection the design depends on. A mutant the tests do not kill is a hole in
the tests, reported by name. Exit code 0 only if every mutant is killed.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent

MUTANTS = [
    ('twins pruned again', 'assoc/transfer.py',
     "            self.found.append((cost, len(self.found), expr, chain, key))\n            return True",
     "            if all(f[4] != key for f in self.found):\n                self.found.append((cost, len(self.found), expr, chain, key))\n            return True"),
    ('floats pass as ints', 'assoc/transfer.py', "                ok = (not _is_err(z)) and run.canon(run.loose(z)) == want",
     "                ok = (not _is_err(z)) and run.canon(run.loose(z)).replace('.0', '') == want.replace('.0', '')"),
    ('budget overrun not reported', 'assoc/transfer.py', "    if s.exhausted or (cinfo or {}).get('unclustered'):",
     "    if False:"),
    ('partial fits accepted', 'assoc/transfer.py', "        if m == self.ledger.full:", "        if m:"),
    ('chains never tried', 'assoc/transfer.py', "    for ky, (Y, members) in classes.items():", "    for ky, (Y, members) in []:"),
    ('map is not map', 'assoc/transfer.py',
     "        for e in unary:\n            core_list.append((f\"B_map({e['id']}, {inner_expr})\", f\"{a_name}>map {e['qual']}\", 2, e['id'],\n                              lambda v, f=e['fn']: apply(basis.hs_map, f, v)))",
     "        for e in unary:\n            core_list.append((f\"B_map({e['id']}, {inner_expr})\", f\"{a_name}>map {e['qual']}\", 2, e['id'],\n                              lambda v, f=e['fn']: apply(f, v)))"),
    ('association overrules the sphere', 'assoc/engine.py', "    if base['verdict'] != 'NONE':", "    if False:"),
    ('site stage skipped', 'assoc/engine.py',
     "    if res['verdict'] == 'NONE':           # sites do not care", "    if False:           # sites do not care"),
    ('custody not enforced', 'assoc/engine.py', "        if c['problems']:", "        if False:"),
    ('basis change not detected', 'assoc/custody.py', "    if basis.BASIS_NAMES != rec['basis']['names']:", "    if False:"),
    ('seed not compared', 'assoc/custody.py',
     "    if lib is not None and [e['qual'] for e in lib.seed] != frozen['kept']:", "    if False:"),
    ('unconfirmed learning has influence', 'assoc/library.py',
     "        usable = [e for e in self.learned if e['status'] == 'CONFIRMED' or self.allow_unconfirmed]",
     "        usable = list(self.learned)"),
    ('learning accepts unsafe source', 'assoc/library.py',
     "        probs = run.capability_problems(source)\n        if probs:\n            return {'refused': 'UNSAFE_SOURCE'",
     "        probs = []\n        if probs:\n            return {'refused': 'UNSAFE_SOURCE'"),
    ('learning ignores mutation', 'assoc/library.py', "            if a[2] or b[2]:", "            if False:"),
    ('self-confirmation allowed', 'assoc/library.py', "        if provenance.get('learned_from_library_only'):", "        if False:"),
    ('hash chain unchecked', 'assoc/library.py', "            if rec.get('prev') != prev or", "            if False and rec.get('prev') != prev or"),
    ('deny list off', 'assoc/library.py', "            if qual in DENY:", "            if False:"),
    ('growth rule off', 'assoc/library.py', "                    if not _growth_ok(args if arity == 2 else args[0], out):",
     "                    if False:"),
    ('output cap off', 'assoc/library.py', "        if len(v) > MAX_OUT:\n            raise TooBig()", "        if False:\n            raise TooBig()"),
    ('D4 inverse wrong', 'assoc/basis.py', "D4_INVERSE = {'e': 'e', 'r90': 'r270'", "D4_INVERSE = {'e': 'e', 'r90': 'r90'"),
    ('D4 accepts ragged grids', 'assoc/basis.py', "            and len({len(r) for r in g}) == 1 and len(g[0]) > 0)", "            and len(g[0]) > 0)"),
    ('ledger forgets counts', 'assoc/ledger.py', "        self.counts[reason] += 1", "        pass"),
    ('no two-part explanations', 'assoc/ledger.py', "                if a['mask'] | b['mask'] == self.full", "                if False"),
]


# Round 2: one mutant per guard added after the operator-style red team (assoc_redteam.py).
MUTANTS += [
    ('witness counts believed', 'assoc/library.py', '    agreed = sum(1 for t in tr if _check_against(fn, t))', '    agreed = len(tr)'),
    ('a note without a transcript is a witness', 'assoc/library.py', "        return {'state': 'NO_TRANSCRIPT', 'agreed': 0, 'disagreed': 0, 'fresh': 0}", "        return {'state': 'CONFIRMED', 'agreed': 1, 'disagreed': 0, 'fresh': 1}"),
    ('freshness ignored', 'assoc/library.py', "    return dict(out, state='CONFIRMED' if out['fresh'] else 'WITNESS_SAW_NOTHING_NEW')", "    return dict(out, state='CONFIRMED')"),
    ('unknown freshness accepted', 'assoc/library.py', "    if 'example_inputs' not in provenance:\n        return dict(out, state='FRESHNESS_UNKNOWN')", "    if False:\n        return dict(out, state='FRESHNESS_UNKNOWN')"),
    ('trust travels through calls', 'assoc/library.py', "            if n in unconfirmed:\n                return 'DEPENDS_ON_UNCONFIRMED', n", "            if False:\n                return 'DEPENDS_ON_UNCONFIRMED', n"),
    ('unconfirmed reachable by name', 'assoc/library.py', "        g.update({e['id']: e['fn'] for e in self.learned if e['status'] == 'CONFIRMED'})", "        g.update({e['id']: e['fn'] for e in self.learned})"),
    ('one room only', 'assoc/library.py', "        if rooms['state'] == 'DIFFERS':", '        if False:'),
    ('witness inputs not checked for damage', 'assoc/library.py', "            rows += [list(t['input']) for t in tr if isinstance(t, dict) and isinstance(t.get('input'), list)]", '            rows += []'),
    ('diary not re-witnessed on load', 'assoc/library.py', "                if w['state'] != 'CONFIRMED':\n                    raise LedgerTampered(", '                if False:\n                    raise LedgerTampered('),
    ('state forgets what was confirmed', 'assoc/library.py', "'confirmed': conf,", "'confirmed': [],"),
    ('tuples not copied', 'assoc/transfer.py', '    args = [v if isinstance(v, _SCALARS) else copy.deepcopy(v) for v in vals]', '    args = [copy.deepcopy(v) if isinstance(v, (list, dict, set)) else v for v in vals]'),
    ('patient is the first function', 'assoc/transfer.py', "        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == task['name']:", '        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):'),
    ('malformed task not refused', 'assoc/transfer.py', '    if not _defines_itself(task):', '    if False:'),
    ('recording run stops after phase A', 'assoc/transfer.py', '    if s.found and not s.record:          # a recording run always goes on: V must not depend on the answers\n        return\n    for ky,', '    if s.found:\n        return\n    for ky,'),
    ('scramble skipped', 'assoc/transfer.py', "    if verdict == 'SINGLE' and scramble:\n        _, rs, _ = search(", '    if False:\n        _, rs, _ = search('),
    ('unfinished recording treated as complete', 'assoc/transfer.py', '        coin = coincidence.permutation_test(task, rs.vectors, rs.exhausted)', '        coin = coincidence.permutation_test(task, rs.vectors, False)'),
    ('ordering touches the evidence', 'assoc/fingerprint.py', "            y = apply(fn, ex['args'][0])", "            y = fn(ex['args'][0])"),
    ('reserved names allowed', 'assoc/sites.py', '    if clash:', '    if False:'),
    ('site scramble skipped', 'assoc/sites.py', "    if verdict == 'SINGLE' and scramble:\n        vec = set()", '    if False:\n        vec = set()'),
    ('p ignores other fits', 'assoc/coincidence.py', '    fits = sum(1 for t in pairings if t != real and t in vectors) + 1', '    fits = 1'),
    ('True counts as 1 in the pairings', 'assoc/coincidence.py', "        return ('ok', run.canon(run.loose(val)))", "        return ('ok', run.canon(run.loose(val)).replace('True', '1'))"),
    ('alpha ignored', 'assoc/coincidence.py', '    if p > alpha:', '    if p > 1.0:'),
    ('line endings matter', 'assoc/custody.py', "    return hashlib.sha256(Path(path).read_bytes().replace(b'\\r\\n', b'\\n')).hexdigest()", '    return hashlib.sha256(Path(path).read_bytes()).hexdigest()'),
    ('code pin ignored', 'assoc/custody.py', "    return {'problems': probs + verify_pin(pin_path), 'notes': notes}",
     "    return {'problems': probs, 'notes': notes}"),
    ('code changes unseen', 'assoc/custody.py', '        elif _sha(now[rel]) != sha:', '        elif False:'),
    ('behaviour changes unseen', 'assoc/custody.py', '        elif here[q] != d:', '        elif False:'),
    ('answerer transcript dropped', 'assoc/engine.py', "    return {'by': 'ANSWERER', 'transcript': [x for x in lines if x['expected'] is not None]}", "    return {'by': 'ANSWERER', 'agreed': len(lines), 'disagreed': 0}"),
    ('provenance without the task inputs', 'assoc/engine.py', "            'example_inputs': [list(ex['args']) for ex in task['examples']],\n", ''),
    ('sphere results unlabelled', 'assoc/engine.py', "        base['library_state'] = lib.state()", '        pass'),
    ('floats compared to the last digit', 'assoc/custody.py', "                rows.append([st, run.canon(_round_floats(v)) if st == 'OK' else None])\n        for _, ps in sorted(library.PAIR_PROBES.items()):", "                rows.append([st, run.canon(v) if st == 'OK' else None])\n        for _, ps in sorted(library.PAIR_PROBES.items()):"),
]


# Round 3: one mutant per guard added after the stupid attacks (assoc_stupid.py).
MUTANTS += [
    ('many examples use lexicographic order', 'assoc/coincidence.py', '    if n <= EXACT_UP_TO:\n        perms = itertools.permutations(range(n))', '    if True:\n        perms = itertools.permutations(range(n))'),
    ('wrong reason for a crowded answer', 'assoc/coincidence.py', "               'one answer fills more than half the examples, so no re-pairing moves every answer'", "               'fewer than two different answers'"),
    ('a folder accepted as the diary', 'assoc/library.py', '            if not self.log_path.is_file():', '            if False:'),
    ('memory before disk', 'assoc/library.py', '        if write and self.log_path:\n            head = self._disk_head()', '        self.learned.append(entry)\n        if write and self.log_path:\n            head = self._disk_head()'),
    ('stale writers write', 'assoc/library.py', '            if head != self._prev:', '            if False:'),
    ('a torn lock crashes', 'assoc/custody.py', '    except (OSError, ValueError) as e:\n        return None, type(e).__name__', '    except () as e:\n        return None, type(e).__name__'),
    ('custody shape unchecked', 'assoc/custody.py', '    if not _shaped(rec, _A0_SHAPE):', '    if False:'),
    ('pin shape unchecked', 'assoc/custody.py', '    if not _shaped(rec, _PIN_SHAPE):', '    if False:'),
    ('an answerer may end the run', 'assoc/engine.py', "            raise RuntimeError(f'answerer raised {type(e).__name__}') from None", '            raise'),
    ("the operator's Ctrl-C is swallowed", 'assoc/engine.py', '        except (KeyboardInterrupt, Exception):', '        except Exception:'),
    ('front door open', 'assoc/engine.py', '    bad = plaindata.problems(task)', '    bad = []'),
    ('cycles allowed', 'assoc/plaindata.py', '        if id(x) in on_path:', '        if False:'),
    ('depth unlimited', 'assoc/plaindata.py', '        if depth > MAX_DEPTH:', '        if False:'),
    ('giant integers allowed', 'assoc/plaindata.py', 'x.bit_length() > MAX_INT_BITS', 'x.bit_length() > 10 ** 9'),
    ('any object is data', 'assoc/plaindata.py', "        return f'a {t.__name__}, which is not plain data'", '        return None'),
    ('builtin names allowed', 'assoc/engine.py', "    if not bad and name in _BUILTIN_NAMES:", "    if False:"),
    ('flagged examples left out of the scramble', 'assoc/coincidence.py', "        if 'value' in exp and 'error' not in exp:", "        if set(exp) == {'value'}:"),
    ('flags dropped when re-pairing', 'assoc/coincidence.py', "expected=dict(exs[idx[j]]['expected'], value=vals[p])", "expected={'value': vals[p]}"),
]


# Round 4 (V1_2): one mutant per guard added after Codex's Windows review (C1-C7, N10, harness output).
# Four round-3 patterns were rewritten to the V1_2 code (code pin ignored, cycles allowed, any object is data,
# builtin names allowed): same guard, new text.
MUTANTS += [
    ('any library passes as excluded-only', 'assoc/custody.py',
     "        if library.seed_digest(seed, frozen['excluded']) == frozen['digest']:", "        if True:"),
    ('excluded-only differences hidden', 'assoc/custody.py',
     "            notes += _excluded_notes(excluded, frozen['excluded'])", "            pass"),
    ('rooms back to -I', 'assoc/crossroom.py', "[sys.executable, '-s', '-P', '-W', 'ignore',",
     "[sys.executable, '-I', '-W', 'ignore',"),
    ('rooms not checked for their seeds', 'assoc/crossroom.py',
     "    if any(rooms[sd]['ignore_environment'] for sd in SEEDS) or len(set(probes.values())) < len(SEEDS):",
     "    if False:"),
    ('subclasses pass as plain data', 'assoc/plaindata.py', "    if t not in _SCALARS:\n",
     "    if not isinstance(x, _SCALARS):\n"),
    ('endless examples read', 'assoc/plaindata.py', "    if type(exs) not in (list, tuple):\n", "    if False:\n"),
    ('task keys looked up before checked', 'assoc/plaindata.py',
     "    odd = [type(k).__name__ for k in task if type(k) is not str]", "    odd = []"),
    ('name subclass trusted', 'assoc/engine.py', "    if not bad and type(name) is not str:", "    if False:"),
    ('top level not loaded at the door', 'assoc/engine.py', "    if not bad and not _loads(task):", "    if False:"),
    ('step limit escapes the engine', 'assoc/engine.py', "        except run.StepLimit:\n            out = _refused",
     "        except ZeroDivisionError:\n            out = _refused"),
    ('whole-function check loose again', 'assoc/transfer.py',
     "        if all(passes(fn, ex) for ex in task['examples']):", "        if all(run.passes_example(fn, ex) for ex in task['examples']):"),
    ('site check loose again', 'assoc/sites.py', "    if all(transfer.passes(fn, ex) for ex in tg['examples']):",
     "    if all(run.passes_example(fn, ex) for ex in tg['examples']):"),
    ('strict check is loose', 'assoc/transfer.py',
     "    if kind != 'ok' or run.canon(run.loose(val)) != run.canon(run.loose(exp['value'])):",
     "    if kind != 'ok' or run.loose(val) != run.loose(exp['value']):"),
    ('loose sphere answers not flagged', 'assoc/engine.py',
     "    state = ('EVERY_GROUP_PASSES_STRICTLY' if n == len(rows)", "    state = ('EVERY_GROUP_PASSES_STRICTLY' if True"),
    ('too few pairings still re-run', 'assoc/coincidence.py',
     "    if sc and Fraction(1, total) > Fraction(str(alpha)):", "    if False:"),
    ('pairings miscounted', 'assoc/coincidence.py', "        out //= math.factorial(c)", "        pass"),
]


def _one(mutant):
    name, rel, old, new = mutant
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / 'pkg'
        shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('__pycache__', 'EVIDENCE', 'OUT_*', '*.zip'))
        f = dst / rel
        text = f.read_text(encoding='utf-8')
        if text.count(old) != 1:
            return name, f'MUTANT_NOT_APPLICABLE (pattern found {text.count(old)} times)'
        f.write_text(text.replace(old, new), encoding='utf-8')
        try:
            r = subprocess.run([sys.executable, '-I', '-B', '-W', 'ignore::DeprecationWarning',
                                str(dst / 'test_assoc.py'), '-f'], capture_output=True, text=True, errors='replace', timeout=600)
            killed = r.returncode != 0
        except subprocess.TimeoutExpired:
            killed = True  # the suite could not finish green: a runaway is a failure, not a pass
        return name, 'KILLED' if killed else 'SURVIVED'



def console_safe():
    """A Windows console writes cp1252. A name like 'def \ufb01x' must come out as an escape, not end the
    harness (Codex: the stupid harness crashed on Windows stdout)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass

def main():
    """Two mutants at a time; -f stops the suite at the first failing test, so only survivors run it all."""
    console_safe()
    from concurrent.futures import ThreadPoolExecutor
    workers = int(os.environ.get('MUTATION_WORKERS', '2'))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_one, MUTANTS))
    survived = []
    for name, state in results:
        print(f'{state:<9}{name}' if state in ('KILLED', 'SURVIVED') else f'{state} {name}', flush=True)
        if state != 'KILLED':
            survived.append(name)
    print(f'{len(MUTANTS) - len(survived)}/{len(MUTANTS)} mutants killed')
    sys.exit(1 if survived else 0)


if __name__ == '__main__':
    main()

"""A0 custody: what was frozen, when, by whom, and what had been seen before freezing.

verify() runs before every association. If the basis, the seed library or a search constant differs from
the frozen record, association refuses to run. That is the ceiling rule made mechanical: after a kill,
a bigger basis is a new experiment with a new custody record, never a quiet continuation.
"""
import hashlib
import json
import math
import platform
import sys
from pathlib import Path

from sphere import run

HERE = Path(__file__).resolve().parent
A0_PATH = HERE.parent / 'A0_CUSTODY.json'


PIN_NAME = 'A0B_CODE_PIN.json'


def _sha(path):
    """Line endings are not content: a file saved by a Windows editor is the same file (H17)."""
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def constants():
    from . import library, sites, transfer
    return {'BUDGET': transfer.BUDGET, 'DEADLINE_S': transfer.DEADLINE_S, 'MAX_CONSTS': transfer.MAX_CONSTS,
            'EXTRAS_CAP': sites.EXTRAS_CAP, 'INT_ARG_CAP': library.INT_ARG_CAP,
            'LEN_ARG_CAP': library.LEN_ARG_CAP, 'MAX_OUT': library.MAX_OUT}


def record(frozen_utc, seen_before, not_seen, forecasts, stop_rules):
    from . import basis, library
    seed, excluded = library.build_seed()
    probes = json.dumps({'unary': library.PROBES,
                         'binary': {'+'.join(k): v for k, v in library.PAIR_PROBES.items()}}, sort_keys=True)
    return {
        'what': 'A0 custody for the LEVIS associative layer (LAB, authority NONE).',
        'frozen_utc': frozen_utc, 'frozen_by': 'Claude (builder lane). Seal: operator only.',
        'python': sys.version.split()[0], 'implementation': platform.python_implementation(),
        'basis': {'names': basis.BASIS_NAMES, 'rule': basis.__doc__, 'source_sha256': _sha(HERE / 'basis.py')},
        'seed_library': {'rule': library.__doc__, 'digest': library.seed_digest(seed, excluded),
                         'kept': [e['qual'] for e in seed], 'excluded': dict(sorted(excluded.items())),
                         'probes_sha256': hashlib.sha256(probes.encode()).hexdigest()},
        'constants': constants(),
        'forecasts_JUDGMENT': forecasts, 'stop_rules': stop_rules,
        'seen_before_freeze': seen_before, 'not_seen_before_freeze': not_seen,
    }


_BEHAVIOUR = {}
FLOAT_DIGITS = 12        # significant digits kept in the behaviour digest (JUDGMENT, pinned in A0B)


def _round_floats(v):
    """The last digits of a float can differ between platform maths libraries (glibc, MSVC). That is not a
    different library. A difference in the first FLOAT_DIGITS digits is."""
    if isinstance(v, float):
        return float(f'{v:.{FLOAT_DIGITS}g}') if math.isfinite(v) else v
    if isinstance(v, list):
        return [_round_floats(x) for x in v]
    if isinstance(v, tuple):
        return tuple(_round_floats(x) for x in v)
    if isinstance(v, dict):
        return {k: _round_floats(x) for k, x in v.items()}
    if isinstance(v, (set, frozenset)):
        return type(v)(_round_floats(x) for x in v)
    return v


def behaviour(quals=None):
    """How each seed function answers every probe, one digest per function. Names alone are not the library:
    statistics.quantiles has the same name on Python 3.12 and answers a one-item list differently (H18).
    quals: the functions to digest (default: the seed rule's output here). Missing functions are left out."""
    from . import library
    mods = dict(library.MODULES)
    if quals is None:
        quals = [e['qual'] for e in library.build_seed()[0]]
    out = {}
    for q in quals:
        if q in _BEHAVIOUR:
            out[q] = _BEHAVIOUR[q]
            continue
        m, n = q.split('.', 1)
        f = getattr(mods.get(m), n, None)
        if f is None:
            continue
        rows = []
        for _, ps in sorted(library.PROBES.items()):
            for p in ps:
                st, v = library._try(library.guarded(f), (p,))
                rows.append([st, run.canon(_round_floats(v)) if st == 'OK' else None])
        for _, ps in sorted(library.PAIR_PROBES.items()):
            for p in ps:
                st, v = library._try(library.guarded(f), tuple(p))
                rows.append([st, run.canon(_round_floats(v)) if st == 'OK' else None])
        _BEHAVIOUR[q] = out[q] = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    return out


def _code_files():
    root = HERE.parent
    files = sorted(list((root / 'assoc').glob('*.py')) + list((root / 'sphere').glob('*.py')) +
                   [root / 'run_assoc.py'])
    return {f.relative_to(root).as_posix(): f for f in files if f.exists()}


def code_pin_record(pinned_utc, changes_since_a0, seen_before_pin, forecasts=()):
    """A0B: written once at packaging, before any blind pair or task exists. A0 froze the dictionary (basis,
    seed, constants); this pins the reader too: the code that orders, judges and scrambles (H16)."""
    return {'what': 'A0B code pin for the LEVIS associative layer (LAB, authority NONE).',
            'pinned_utc': pinned_utc, 'pinned_by': 'Claude (builder lane). Seal: operator only.',
            'python': sys.version.split()[0], 'implementation': platform.python_implementation(),
            'code': {k: _sha(v) for k, v in _code_files().items()},
            'behaviour': behaviour(),
            'changes_since_A0': changes_since_a0, 'seen_before_pin': seen_before_pin,
            'forecasts_JUDGMENT': list(forecasts), 'float_digits_in_behaviour': FLOAT_DIGITS}


def _read_record(path):
    """A torn, emptied or nonsense custody file is a refusal, never a crash (stupid attack Z20)."""
    try:
        return json.loads(Path(path).read_text(encoding='utf-8')), None
    except (OSError, ValueError) as e:
        return None, type(e).__name__


def _shaped(rec, spec):
    if not isinstance(rec, dict):
        return False
    for key, kind in spec.items():
        if isinstance(kind, dict):
            if not _shaped(rec.get(key), kind):
                return False
        elif not isinstance(rec.get(key), kind):
            return False
    return True


_A0_SHAPE = {'basis': {'names': list, 'source_sha256': str},
             'seed_library': {'digest': str, 'kept': list, 'excluded': dict}, 'constants': dict, 'python': str}
_PIN_SHAPE = {'code': dict, 'behaviour': dict}


def verify_pin(pin_path=None):
    pin_path = Path(pin_path) if pin_path else HERE.parent / PIN_NAME
    if not pin_path.exists():
        return ['NO_CODE_PIN']
    rec, err = _read_record(pin_path)
    if err:
        return [f'CODE_PIN_UNREADABLE:{err}']
    if not _shaped(rec, _PIN_SHAPE):
        return ['CODE_PIN_MALFORMED']
    probs = []
    now = _code_files()
    for rel, sha in sorted(rec['code'].items()):
        if rel not in now:
            probs.append(f'CODE_FILE_MISSING:{rel}')
        elif _sha(now[rel]) != sha:
            probs.append(f'CODE_CHANGED_SINCE_PIN:{rel}')
    probs += [f'CODE_FILE_NOT_PINNED:{rel}' for rel in sorted(set(now) - set(rec['code']))]
    here = behaviour(sorted(rec['behaviour']))
    for q, d in sorted(rec['behaviour'].items()):
        if q not in here:
            probs.append(f'FROZEN_FUNCTION_MISSING_HERE:{q}')
        elif here[q] != d:
            probs.append(f'FROZEN_FUNCTION_BEHAVES_DIFFERENTLY_HERE:{q}')
    return probs


def _excluded_notes(here, frozen):
    """What differs only among the names the seed rule throws away. Those names are never in the library, so
    a difference here changes nothing association can use; it is reported, never hidden (Codex C7: Windows has
    builtins.WindowsError, an exception class, and V1_1 refused the whole library over it)."""
    notes = []
    for q in sorted(set(here) - set(frozen)):
        notes.append(f'EXCLUDED_NAME_ONLY_HERE:{q}:{here[q]}')
    for q in sorted(set(frozen) - set(here)):
        notes.append(f'EXCLUDED_NAME_ONLY_WHERE_FROZEN:{q}:{frozen[q]}')
    for q in sorted(set(here) & set(frozen)):
        if here[q] != frozen[q]:
            notes.append(f'EXCLUDED_FOR_ANOTHER_REASON_HERE:{q}:{frozen[q]}->{here[q]}')
    return notes


def check(lib=None, path=None, pin_path=None):
    """{'problems': refusal codes, 'notes': differences that leave the library as frozen}.

    The seed is the frozen one when the functions the rule KEEPS (name, arity, accepted probes) give the frozen
    digest. Recomputing the digest with the frozen excluded list and this machine's kept list tells the two
    halves apart without changing A0: if that matches, only thrown-away names differ (a note); if not, the
    kept library differs (a refusal). How each kept function behaves is checked separately, by the pin."""
    from . import basis, library
    path = Path(path) if path else A0_PATH
    pin_path = Path(pin_path) if pin_path else path.parent / PIN_NAME
    if not path.exists():
        return {'problems': ['NO_CUSTODY_RECORD'] + verify_pin(pin_path), 'notes': []}
    rec, err = _read_record(path)
    if err:
        return {'problems': [f'CUSTODY_RECORD_UNREADABLE:{err}'] + verify_pin(pin_path), 'notes': []}
    if not _shaped(rec, _A0_SHAPE):
        return {'problems': ['CUSTODY_RECORD_MALFORMED'] + verify_pin(pin_path), 'notes': []}
    probs, notes = [], []
    here_py = sys.version.split()[0]
    if here_py != rec['python']:
        notes.append(f"PYTHON_HERE_{here_py}_FROZEN_ON_{rec['python']}")
    if basis.BASIS_NAMES != rec['basis']['names']:
        probs.append('BASIS_CHANGED')
    if _sha(HERE / 'basis.py') != rec['basis']['source_sha256']:
        probs.append('BASIS_SOURCE_CHANGED')
    seed, excluded = library.build_seed()
    frozen = rec['seed_library']
    if library.seed_digest(seed, excluded) != frozen['digest']:
        if library.seed_digest(seed, frozen['excluded']) == frozen['digest']:
            notes += _excluded_notes(excluded, frozen['excluded'])
        else:
            probs.append(f"SEED_RULE_GIVES_A_DIFFERENT_LIBRARY_HERE_PYTHON_{here_py}_FROZEN_ON_{rec['python']}")
    if lib is not None and [e['qual'] for e in lib.seed] != frozen['kept']:
        probs.append('LIBRARY_SEED_IS_NOT_THE_FROZEN_SEED')
    if constants() != rec['constants']:
        probs.append('SEARCH_CONSTANT_CHANGED')
    return {'problems': probs + verify_pin(pin_path), 'notes': notes}


def verify(lib=None, path=None, pin_path=None):
    """Problems as refusal codes; empty means the library, basis and code are the frozen ones."""
    return check(lib, path, pin_path)['problems']

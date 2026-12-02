"""Same answer in every room. Runs a candidate for the library in fresh interpreters with different string-hash
seeds and compares with what it gave here. Re-running inside one process cannot see this: a set of strings
iterates in the same order every time within a process and in a different order in the next one (H06).

V1_2 (Codex C1): V1_1 launched each room with -I, which also means -E: the room ignored PYTHONHASHSEED and drew
a random seed, so the three rooms were random rooms, not the named ones. Now each room gets -s -P (no user
site-packages, no script folder on the path: the isolation -I gave, minus -E) and an environment built from
nothing but PYTHONHASHSEED and the few variables the operating system needs to start Python. Every room reports
whether it read its environment and a probe of its string hash, so a room that ignored its seed is caught:
same seed, same probe; different seeds, different probes.

    Library.learn calls check(). As a script (internal):  python -s -P crossroom.py PACKAGE_DIR < job.json
"""
import json
import os
import subprocess
import sys
from pathlib import Path

SEEDS = ('1', '2', '3')
TIMEOUT_S = 60
PROBE = 'levis-room-probe'
_OS_ENV = ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH', 'HOME', 'USERPROFILE', 'LANG', 'LC_ALL', 'LC_CTYPE')


def _env(seed):
    env = {k: v for k, v in os.environ.items() if k.upper() in _OS_ENV}
    env['PYTHONHASHSEED'] = seed
    return env


def _launch(seed, job):
    """One fresh interpreter with this hash seed. Returns the room's report, or raises RuntimeError."""
    pkg = str(Path(__file__).resolve().parent.parent)
    try:
        p = subprocess.run([sys.executable, '-s', '-P', '-W', 'ignore', str(Path(__file__).resolve()), pkg],
                           input=job, capture_output=True, text=True, errors='replace', timeout=TIMEOUT_S,
                           env=_env(seed))
    except subprocess.TimeoutExpired:
        raise RuntimeError(f'room {seed} timed out')
    line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else None
    if p.returncode != 0 or not line:
        raise RuntimeError(f'room {seed}: ' + p.stderr.strip()[-200:])
    return json.loads(line)


def room_identity(seed):
    """What a room says about itself, with no candidate to run (used by the tests)."""
    job = json.dumps({'source': None, 'name': None, 'inputs': [], 'deps': []})
    rep = _launch(seed, job)
    return {k: rep[k] for k in ('hash_probe', 'ignore_environment', 'hash_randomization')}


def check(lib, source, name, inputs, here):
    """here: [[kind, canon], ...] computed in this process for inputs. Returns {'state': SAME|DIFFERS|FAILED}."""
    deps = [r for r in lib.records if r['status'] == 'CONFIRMED']
    job = json.dumps({'source': source, 'name': name, 'inputs': inputs,
                      'deps': [{k: r[k] for k in ('id', 'name', 'source', 'arity', 'status')} for r in deps]},
                     default=repr)
    rooms = {}
    for seed in SEEDS:
        try:
            rooms[seed] = _launch(seed, job)
        except RuntimeError as e:
            return {'state': 'FAILED', 'why': str(e)}
    probes = {sd: rooms[sd]['hash_probe'] for sd in SEEDS}
    if any(rooms[sd]['ignore_environment'] for sd in SEEDS) or len(set(probes.values())) < len(SEEDS):
        return {'state': 'FAILED', 'why': 'ROOMS_DID_NOT_USE_THEIR_SEEDS', 'hash_probes': probes}
    differ = [i for i in range(len(inputs)) if any(rooms[sd]['out'][i] != here[i] for sd in SEEDS)]
    if differ:
        return {'state': 'DIFFERS', 'inputs_that_differ': [inputs[i] for i in differ[:3]], 'hash_probes': probes}
    return {'state': 'SAME', 'rooms': len(SEEDS) + 1, 'inputs': len(inputs), 'hash_probes': probes}


def _room(pkg):
    sys.path.insert(0, pkg)
    job = json.loads(sys.stdin.read())
    report = {'hash_probe': hash(PROBE), 'ignore_environment': sys.flags.ignore_environment,
              'hash_randomization': sys.flags.hash_randomization, 'out': []}
    if job['source'] is not None:
        from assoc import library
        from sphere import run
        seed, _ = library.build_seed()
        lib = library.Library(seed)
        for d in job['deps']:
            lib._admit(dict(d, hash='0' * 64), write=False)
        fn = run.define(job['source'], job['name'], lib._visible())
        for args in job['inputs']:
            a = run.outcome(fn, args)
            report['out'].append([a[0], run.canon(a[1])])
    print(json.dumps(report))


if __name__ == '__main__':
    _room(sys.argv[1])

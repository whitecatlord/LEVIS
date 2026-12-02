"""Fill one hole: reuse if verified, otherwise a few cheap samples, one exact repair, or an honest UNRESOLVED.

    library hit -> re-gate -> REUSED                                     (0 model calls)
    round 0: k samples at mixed temperatures -> gate each, skip exact duplicates
    round 1..: the best failed attempt + its exact failure -> k more samples
    nothing passes -> UNRESOLVED with the best attempt and the reason     (UNRESOLVED is a successful state)

A small model that is right one time in four is still useful when a deterministic gate picks the right answer:
the gate, not the model, decides what is kept.
"""
import time
from .contract import sha
from .gate import extract, fail, gate, normalized_sha
from .prompt import SYSTEM, build
from .workers import CODE_OPTIONS, identity_sha

TEMPERATURES = (0.2, 0.6, 0.8)


class Outcome(dict):
    @property
    def ok(self):
        return self['status'] in ('ACCEPTED', 'REUSED')


def rank(v):
    """How close a failed attempt got: later gate stage first, then more shown examples passing."""
    order = {'G0': -1, 'G1': 0, 'G2': 1, 'G3': 2, 'G4': 3, 'G5': 4}
    return (order.get(v.get('stage'), -1), v.get('shown_passed', 0))


class Filler:
    def __init__(self, worker, library, ledger, run_dir=None, k=3, rounds=2, max_seconds=1800, timeout=10,
                 memory_mb=512, seed=7, style_examples=True):
        self.worker, self.library, self.ledger, self.run_dir = worker, library, ledger, run_dir
        self.k, self.rounds, self.max_seconds, self.timeout, self.memory_mb = k, rounds, max_seconds, timeout, memory_mb
        self.seed, self.style_examples = seed, style_examples

    def _save(self, hole, tag, text):
        if self.run_dir is not None:
            p = self.run_dir / 'holes' / hole.name / tag
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding='utf-8')

    def fill(self, program, hole, accepted):
        """accepted: {name: source} of holes already filled. Returns an Outcome."""
        deps = program.closure(hole)
        dep_sources = [accepted[d.name] for d in deps]
        t0, calls, tokens, trail = time.time(), 0, 0, []
        self.ledger.add('HOLE_START', {'hole': hole.name, 'contract_sha': hole.contract_sha, 'deps': [d.name for d in deps]})

        hit = self.library.lookup(hole) if self.library else None
        if hit:
            v, src = gate(f'```python\n{hit["source"]}```', hole, dep_sources, self.timeout, self.memory_mb)
            self.ledger.add('REUSE_CHECK', {'hole': hole.name, 'source_sha': hit['source_sha'], 'verdict': dict(v)})
            if v.ok:
                origin = hit.get('origin') or {}
                return Outcome(status='REUSED', hole=hole.name, source=src, calls=0, seconds=round(time.time() - t0, 2),
                               tokens=0, trail=[{'reused': hit['source_sha']}], verdict=dict(v),
                               origin={'worker_kind': origin.get('worker_kind') or 'UNKNOWN',
                                       'worker_sha': origin.get('worker_sha'), 'source_sha': hit['source_sha']})

        style = None
        if self.style_examples and self.library:
            e = self.library.similar(hole, exclude={d.name for d in deps})
            style = e['source'] if e else None

        direct = [program.by_name[n] for n in hole.deps]   # the prompt shows direct deps; the checks load the closure
        seen, best, best_v, feedback = set(), None, None, None
        for r in range(self.rounds):
            prompt = build(hole, direct, feedback, style)
            for i in range(self.k):
                if time.time() - t0 > self.max_seconds:
                    return self._unresolved(hole, best, best_v, calls, tokens, trail, t0, 'TIME_BUDGET')
                opts = {**CODE_OPTIONS, 'temperature': TEMPERATURES[i % len(TEMPERATURES)],
                        'seed': self.seed + 101 * r + i}
                tag = f'r{r}_s{i}'
                self._save(hole, tag + '_prompt.txt', SYSTEM + '\n\n' + prompt)
                reply, meta = self.worker.complete(SYSTEM, prompt, opts)
                calls += 1
                tokens += int(meta.get('eval_count') or 0)
                self._save(hole, tag + '_reply.txt', reply or '')
                src, v = extract(reply, hole.name)
                dup = False
                if meta.get('truncated') and src is None:
                    v = fail('G1', 'TRUNCATED', 'The reply was cut off before the function ended. Write a shorter function.')
                elif src is not None:
                    n = normalized_sha(src)
                    dup = n in seen
                    seen.add(n)
                    if dup:   # the same logic again: it already failed, so do not spend a test run on it
                        v = fail('G0', 'DUPLICATE', 'That is the same code as an earlier attempt.')
                    else:
                        v, src = gate(reply, hole, dep_sources, self.timeout, self.memory_mb)
                step = {'round': r, 'sample': i, 'temperature': opts['temperature'], 'stage': v.get('stage'),
                        'code': v.get('code'), 'duplicate': dup, 'seconds': meta.get('seconds'),
                        'reply_sha': sha(reply or '')}
                trail.append(step)
                self.ledger.add('CANDIDATE', {'hole': hole.name, **step, 'message': v.get('message'),
                                              'prompt_sha': sha(prompt), 'options': opts,
                                              'meta': {k: meta.get(k) for k in ('eval_count', 'prompt_eval_count', 'seconds', 'reply_refused')}})
                if v.get('ok'):
                    ident = getattr(self.worker, 'identity', None) or {}
                    origin = {'worker_sha': identity_sha(self.worker), 'worker_kind': ident.get('kind'),
                              'worker_name': ident.get('name'), 'round': r, 'sample': i}
                    if self.library and ident.get('kind') == 'reference':
                        # an answer key is not learning: it must never come back later as a "verified" reuse (F5)
                        self.ledger.add('LIBRARY_NOT_WRITTEN', {'hole': hole.name, 'why': 'REFERENCE_WORKER_ORIGIN'})
                    elif self.library:
                        self.library.add(hole, src, v, origin)
                    self.ledger.add('ACCEPTED', {'hole': hole.name, 'source_sha': sha(src), 'calls': calls})
                    return Outcome(status='ACCEPTED', hole=hole.name, source=src, calls=calls, tokens=tokens,
                                   seconds=round(time.time() - t0, 2), trail=trail, verdict=dict(v),
                                   origin={'worker_kind': origin['worker_kind'] or 'UNKNOWN', 'worker_sha': origin['worker_sha']})
                if not dup and (best_v is None or rank(v) > rank(best_v)):
                    best, best_v = src, v
            # one exact repair: the closest attempt and the sentence that explains its first failure
            feedback = {'code': best if best_v and best_v.get('stage') != 'G1' else None,
                        'message': best_v.get('message', '') if best_v else ''}
        return self._unresolved(hole, best, best_v, calls, tokens, trail, t0, 'NO_CANDIDATE_PASSED')

    def _unresolved(self, hole, best, best_v, calls, tokens, trail, t0, why):
        self.ledger.add('UNRESOLVED', {'hole': hole.name, 'why': why, 'calls': calls,
                                       'closest': dict(best_v) if best_v else None})
        if best:
            self._save(hole, 'CLOSEST_ATTEMPT.py', best)
        return Outcome(status='UNRESOLVED', hole=hole.name, source=None, closest=best, why=why,
                       last_failure=dict(best_v) if best_v else None, calls=calls, tokens=tokens,
                       seconds=round(time.time() - t0, 2), trail=trail)

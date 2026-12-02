"""Verified-function library: how LEVIS keeps what he has learned without changing model weights.

Every accepted function is appended (hash-chained) with the exact contract it satisfied. Next time:
  * the same contract is REUSED: no model call, but the function is re-run through the gate first (verify by
    running, not by remembering);
  * a similar contract can be shown one verified function as a reference.
A library entry is evidence that a function passed a named contract once. It is not authority: nothing is reused
without passing the gate again, and nothing here is promoted anywhere.
"""
import re
from .contract import sha
from .gate import normalized_sha
from .ledger import Ledger

WORD = re.compile(r'[a-z]+')


def words(hole):
    text = (hole.name.replace('_', ' ') + ' ' + hole.doc).lower()
    return set(WORD.findall(text)) - {'the', 'a', 'an', 'of', 'to', 'and', 'or', 'is', 'in', 'it', 'if', 'for', 'return', 'returns'}


class Library:
    def __init__(self, path):
        self.ledger = Ledger(path)
        self.by_contract = {}
        self.entries = []
        for ev in self.ledger.events:
            if ev['kind'] == 'VERIFIED':
                self.by_contract[ev['data']['contract_sha']] = ev['data']
                self.entries.append(ev['data'])

    def lookup(self, hole):
        hit = self.by_contract.get(hole.contract_sha)
        if hit and (hit.get('origin') or {}).get('worker_kind') == 'reference':
            return None   # written by an older version: an answer key is never reused as if it were learned (F5)
        return hit

    def add(self, hole, source, verdict, origin):
        entry = {'name': hole.name, 'contract_sha': hole.contract_sha, 'source': source, 'source_sha': sha(source),
                 'norm_sha': normalized_sha(source), 'doc_words': sorted(words(hole)),
                 'checks': {k: verdict.get(k) for k in ('shown_passed', 'shown_total', 'held_passed', 'held_total')},
                 'origin': origin}
        self.ledger.add('VERIFIED', entry)
        self.by_contract[hole.contract_sha] = entry
        self.entries.append(entry)
        return entry

    def similar(self, hole, exclude=(), threshold=0.3):
        """The closest verified function by docstring words (Jaccard), or None. Never one of the hole's own deps,
        which the prompt already shows."""
        mine, best, score = words(hole), None, threshold
        for e in self.entries:
            if e['name'] in exclude or e['contract_sha'] == hole.contract_sha:
                continue
            theirs = set(e['doc_words'])
            j = len(mine & theirs) / max(1, len(mine | theirs))
            if j > score:
                best, score = e, j
        return best

"""The obstruction ledger: how each association failed. Nothing is dropped; repeats are counted.

One record per (target shape, library sphere, adapter chain, reason). A partial fit keeps the set of
examples it got right as a bitmask. That makes the autopsy able to say "these two half-explanations
together cover every example": a pump that fails intermittently AND a hose that ruptured.
Failures are FLOATING evidence. Nothing in this module can mark anything WRONG_REJECTED.
"""
from collections import Counter

MAX_DETAIL = 400      # records kept in full; beyond this only the counts grow (and the overflow is counted)


class Ledger:
    def __init__(self, target_hash, n_examples):
        self.target = target_hash
        self.n = n_examples
        self.full = (1 << n_examples) - 1
        self.records = {}
        self.counts = Counter()
        self.overflow = 0

    def note(self, lib_id, chain, reason, mask=0):
        self.counts[reason] += 1
        key = (self.target, lib_id, chain, reason)
        if key in self.records:
            self.records[key]['count'] += 1
            return
        if reason != 'PARTIAL_FIT':
            return            # type errors and total misses: counted, not itemised
        if len(self.records) >= MAX_DETAIL:
            self.overflow += 1
            return
        self.records[key] = {'library': lib_id, 'chain': chain, 'reason': reason, 'mask': mask,
                             'right': bin(mask).count('1'), 'count': 1}

    def partial(self):
        return sorted(self.records.values(), key=lambda r: (-r['right'], r['chain'], r['library']))

    def complementary(self, limit=5):
        """Pairs of partial fits that together get every example right, and disagree on none."""
        parts = self.partial()
        out = []
        for i, a in enumerate(parts):
            for b in parts[i + 1:]:
                if a['mask'] | b['mask'] == self.full and a['mask'] != self.full and b['mask'] != self.full:
                    out.append({'first': f"{a['chain']}", 'second': f"{b['chain']}",
                                'first_right': a['right'], 'second_right': b['right']})
                    if len(out) >= limit:
                        return out
        return out

    def autopsy(self):
        parts = self.partial()
        best = parts[0]['right'] if parts else 0
        return {'target': self.target, 'examples': self.n, 'reasons': dict(self.counts),
                'partial_fits_kept': len(parts), 'detail_overflow': self.overflow,
                'best_partial_right': best,
                'closest': [{k: r[k] for k in ('library', 'chain', 'right', 'count')} for r in parts[:5]],
                'two_part_explanations': self.complementary(),
                'note': 'FLOATING evidence of how matches failed; never a WRONG_REJECTED verdict.'}

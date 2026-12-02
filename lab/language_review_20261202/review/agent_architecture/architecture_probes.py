"""Reviewer probes. Run with --modules DIRECTORY containing the three reviewed folders.

No model calls, private task files, installation or authority changes.
"""
import argparse
import ast
import json
from pathlib import Path
import sys
import tempfile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--modules', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    for name in ('mirror_exchange_20261129', 'ring_adaptation_20261130', 'levis_discussion_20261130'):
        sys.path.insert(0, str(args.modules / name))
    import mirror as M
    from failure_memory import FailureMemory, Deferred
    from levis_adapter import propose
    from controller import make_hole
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'anchor').write_text('reference')
        def packet(side, expected, parent=None):
            return M.snapshot(root, side, {'a': 'anchor'}, 'Check bytes',
                {'a': {'expected': expected, 'confidence': .8, 'reason': 'forecast'}},
                ['Byte agreement does not establish behavior.'], parent)
        left, right = packet('Codex', 'MATCH'), packet('LEVIS', 'MISSING')
        comparison = M.compare(left, right)
        M.write(root / 'residue.json', comparison)
        reloaded = M.read(root / 'residue.json', 'COMPARISON')
        assert reloaded['residue'] == comparison['residue']
        assert any(r['kind'] == 'PREDICTION_DIFFERENCE' for r in reloaded['residue'])
        assert reloaded['authority_effect'] == 'NONE'
        results['durable_disagreement'] = 'PASS'
        (root / 'anchor').write_text('new bytes')
        assert M.compare(left, right)['context'] == 'DIFFERS'
        assert M.observe(root, left)['rows'][0]['state'] == 'MISMATCH'
        results['repetition_cannot_replace_current_observation'] = 'PASS'

        memory = root / 'attempts.json'
        for _ in range(3):
            FailureMemory(memory).reserve('same-contract', 'def f(x): return x+1')
        try:
            FailureMemory(memory).reserve('same-contract', 'def f(x): return x+1')
        except Deferred:
            results['same_epoch_restart_budget'] = 'PASS'
        else:
            raise AssertionError('same epoch was refunded')
        sources = ['def f(x): return x+1' + '\n' * n for n in range(1, 11)]
        assert len({ast.dump(ast.parse(s)) for s in sources}) == 1
        for source in sources:
            FailureMemory(memory).reserve('same-contract', source)
        results['reconstitution_global_bound'] = {
            'status': 'GAP', 'reserved': 13,
            'distinct_behavioral_programs': 1,
            'finding': 'Budget is per literal contract/source key. Source whitespace opens a new epoch without evidence validation; no global or evidence-triggered restart bound.'}

        class NoCalls:
            def complete(self, *unused):
                raise AssertionError('unexpected model call')
        hole = make_hole('f', 'def f(x):\n return x-1\n',
                         [{'input': {'x': 1}, 'expected': {'value': 2}}], 'Add one')
        result = propose(hole, 'Add one', {'verdict': 'SINGLE', 'candidates': [
            {'rank': 1, 'source': 'def f(x):\n return {1:2}.get(x,0)\n'}]}, NoCalls())
        assert result['status'] == 'PROPOSED'
        assert result['authority_effect'] == 'NONE'
        assert result['private_validation'] == 'NOT_EVALUATED'
        results['public_support_does_not_authorize_or_certify'] = 'PASS'
    args.out.write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()

"""Write A0_CUSTODY.json once. Refuses to overwrite: a new freeze is a new experiment.

    python -I freeze_a0.py
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assoc import custody  # noqa: E402

SEEN = [
    "Claude, before this freeze: the public parts of Codex's N01-N12 and R01-R04 tasks, and Claude's own reading "
    "of the N requirements (EVIDENCE/my_reading in the sphere packages). Those tasks are PRACTICE for this layer.",
    "The plan's own illustrations: 2048 move-up as move-left through a transpose; rotate as transpose then "
    "reverse rows; median on sorted. They sit in the contamination set and may never be used as tests.",
    "The seed rule's own output on the fixed probes, which led to rule revision 1 (see seed_library.rule). "
    "No target was opened before or during that revision.",
    "Mechanism tests in test_assoc.py, written by Claude from library parts: they test mechanics only.",
]
NOT_SEEN = [
    "A1 target pairs and A2 repair tasks. Neither exists yet. Codex writes both blind, without access to the "
    "library or the basis, after this freeze.",
]
FORECASTS = [
    "A1: fingerprint ordering puts the true cross-discipline equivalent in the top 5 at least twice as often as "
    "BM25 over names and docs (JUDGMENT).",
    "A2: at least one blind task where the sphere says NONE becomes a candidate that passes Codex's private "
    "checks, and zero wrong candidates pass them (JUDGMENT).",
]
STOP_RULES = [
    "A1: one-sided exact McNemar at alpha 0.05 on >= 30 Codex pairs. Not significant: no large effect shown; "
    "run the autopsy and redesign the fingerprint. (30 pairs give power 0.81 for a doubling, 0.11 for +25%.)",
    "A2: >= 20 blind tasks where the sphere says NONE. Nothing converts: delete the layer, with autopsy. A wrong "
    "candidate passes Codex's checks: back to design. Zero wrong in 20 still allows up to 13.9% wrong (95%), so a "
    "SINGLE is ELIGIBLE_FOR_EXTERNAL_CHECK, never adopted alone.",
    "Ceiling: enlarging the basis or the seed rule after a kill is a new experiment with a new A0, not a "
    "continuation. custody.verify() refuses a changed basis, seed or search constant.",
    "A3 (residue reuse) needs CR-26 first; A4 (recombination) only after A2 converts.",
]


def main():
    out = HERE / 'A0_CUSTODY.json'
    if out.exists():
        print('A0_CUSTODY.json exists: a new freeze is a new experiment. Refusing.')
        return 1
    rec = custody.record(datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), SEEN, NOT_SEEN, FORECASTS,
                         STOP_RULES)
    out.write_text(json.dumps(rec, indent=1) + '\n', encoding='utf-8')
    print('frozen', rec['frozen_utc'], 'seed digest', rec['seed_library']['digest'][:16], 'basis',
          rec['basis']['source_sha256'][:16], 'kept', len(rec['seed_library']['kept']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

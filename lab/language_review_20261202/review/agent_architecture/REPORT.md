# Existing architecture review, 2026-12-02

The vocabulary makes an important gap testable: restarting the same source is bounded, but restarting a behaviorally identical source under a new byte string does not require new evidence and has no global budget. The current modules are proposal and evidence tools, not the proposed continuous owner-governed runtime.

## Windows execution

Reviewed copies of the November 29 mirror, November 30 ring adapter/controller, and November 30 compact process/failure memory were exercised on Windows with Python 3.13.17. No local model calls, original service changes, weight updates or installations were made.

| Existing suite | Result | Scope |
|---|---|---|
| Mirror exchange | 11 passed, 1 skipped | Windows symlink creation requires unavailable privilege; that check is not a pass. |
| Controller, adapter and scripted integration | 16 passed | Public gate and private grading remain separate; model calls are mocked. |
| Compact loop, failure memory and structured format | 13 passed | Copy relocation initially caused 3 missing-public-fixture errors. A harness redirected only the fixture root; all 13 then passed. Initial log retained. |

Total: 40 passed, 1 skipped. These are existing regression tests, not independent blind validation. Five additional reviewer probes returned four holds and one architectural gap. The probes use synthetic public examples, not held-out task gold.

## Vocabulary tested against mechanisms

| Term | Existing mechanism and evidence | Remaining boundary |
|---|---|---|
| Bubbles: bounded jobs | Compact loop limits attempts to 3; same contract/source reservations survive constructing a fresh memory object. | Limits are per literal key. No total runtime budget, scheduling, memory-pressure policy or evidence-gated epoch creation was established. |
| Lightning: executable search traces | Controller returns rejection trails; compact retries include one public refusal and reject repeated AST bodies. | Returned traces are not automatically a durable evidence archive. |
| Residue: retained unresolved relations | Mirror disagreement survives writing and reloading a comparison. Failure memory persists dispatch reservations before calls. | The memory stores reservation keys and counts, not a full learned causal lesson or counterexample/revocation graph. |
| Reconstitution: restart when new evidence arrives | Same-key restarts do not refund attempts. | **Gap:** whitespace changes create fresh source keys, admitting additional reservations without evidence checks. |
| Phi: reconciliation | Mirror preserves forecast differences; fresh byte observation distinguishes stale agreement from current bytes. Canonical reasoner distinguishes support from assertions. | Hashes and receipt graphs do not authenticate authors, execute experiments, prove correctness, or establish independent ancestry. |
| Omega: owner authority | Proposals and mirror records retain `authority_effect: NONE`. A public overfit can be proposed while private validation remains unevaluated. | No owner approval/promotion integration was demonstrated by these modules. |
| F: immutable floor | Adapter uses the canonical source inventory check before its native reasoning probe. | Inventory custody is not a complete runtime policy enforcement proof or authorization test. |
| E: independent evidence | Native reasoner leaves independent-validation claim UNKNOWN when given only the reviewer support record. | Separate worker execution is not independent authorship or a new blind test set. |
| Rotation and collisions | Outside this sub-review: these belong to the separately reviewed association/collision experiments. | Mirror coordinate language alone does not implement a transformation-invariant search space. |

## New adversarial probes

1. **Durable disagreement holds.** A differing forecast remains in the reloaded mirror comparison; authority stays NONE.
2. **Current observation holds.** Re-reading changed anchor bytes reports MISMATCH rather than treating agreement/repetition as a successful observation.
3. **Same-epoch budget holds.** Three persisted reservations exhaust the same contract/source; recreating the memory object does not refund a dispatch.
4. **Global reconstitution bound is absent.** After those three reservations, ten whitespace variants with identical parsed AST each admitted another reservation: 13 total reservations for one behavioral program. This does not contradict the documented per-key limit. It disproves a stronger claim that the existing mechanism enforces evidence-triggered or globally bounded restart.
5. **Public support does not confer authority or validation.** A synthetic lookup-table overfit passes one public case and is returned as PROPOSED, with authority NONE and private validation NOT_EVALUATED.

The fifth probe deliberately stops at the public gate. It does not feed a hidden counterexample back into a model or adapt selection using private grades.

## Native evidence/authority check

The exact RC2b.4 archive and checked source were used through the existing read-only adapter under Python 3.12 and already-installed dependency files. A synthetic support graph yielded:

| Claim | Disposition |
|---|---|
| supported_change | SUPPORTED |
| promotion_authorized | UNKNOWN |
| independently_validated | UNKNOWN |
| model_ready, backed only by an assertion | UNKNOWN |

This establishes typed graph behavior for this fixture, not a full canonical regression run, owner-authentication proof, or independent validation of the current package.

## What the language changed

It narrowed the specification: "memory" now distinguishes retained reservation counts from retained lessons; "reconstitution" asks who may open a new epoch and why; "support" is separate from authority. The review produced a concrete counterexample and preserves it in `architecture_probes.py` and `probes.json`. It did not change governance code or establish an improvement in task-solving performance.

Before connecting these tools to a continuous loop, an explicit caller-owned experiment/lineage budget and evidence-admission policy need separate implementation and adversarial verification. Normalizing whitespace alone would not solve semantic variants or arbitrary contract changes. Authenticated owner authority must remain independent of evidence support, and independent test ancestry must remain independent of worker count.

## Evidence and publication

`architecture_probes.py`, `probes.json`, `REPORT.md`, and `SOURCE_COMPARISON.json` form the public-safe review subset. Raw test logs and `native_authority.json` retain private machine paths and should remain local unless sanitized. The repro script accepts its module root and output path as arguments. Source comparison hashes refer only to relative paths. No original reviewed Python source was changed.

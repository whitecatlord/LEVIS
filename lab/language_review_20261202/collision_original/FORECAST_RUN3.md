# Collision rotation, run 3: forecast, written before run 3 ran

Runs 1 and 2 are kept as they ran. Run 2 failed R2-F1 (precision 0.62 against 0.8) and R2-F3 (cross-predicted
proposals wrong for 6 of 12 tasks against at most 10%). Its kill rule allows another attempt only for a reason
found in the data, written down before it runs, and not by loosening a threshold.

## The reason found in the data

- **The two chance crossings, family 1 with family 6, appeared on one probe sky and one draw of examples.** Nothing
  showed they would form again.
- **The worst wrong survivors share a blind corner.** `abs(max(xs))`, `gcd(max(xs))` and `lcm(max(xs))` equal
  `max` whenever the largest number is positive. Both witnesses drew inputs the same way, and neither ever saw an
  all-negative list.

The operator's rule (2026-12-02): a relationship is a candidate invariant only if it keeps forming when the
surroundings change. Individual spheres and arcs may change; the relationship must survive.

## What changes (fixed now)

- **Worlds.** Run 2's whole procedure is repeated in 8 worlds: 2 probe skies × 4 input regions. Nothing else
  changes: the same search, closeness rule, scramble control (K = 199, p ≤ 0.01), cross-prediction and
  vocabulary.
  - Skies: seeds `sky3:A` and `sky3:B`. Each has 24 lists of 1 to 7 integers in -5..9.
  - Regions: each task gets a fresh draw of 8 examples from its own generating rule (new measurements). The
    regions are:
    1. SHORT: 1 to 2 numbers in -5..9.
    2. LONG: 6 to 12 numbers in -5..9.
    3. NEGATIVE: 1 to 7 numbers in -9..-1. This region exists to hit the blind corner.
    4. MIXED: 1 to 7 numbers in -9..9.

    Noise tasks draw new random answers. Fresh checking inputs, 20 per task, come from all four regions,
    5 from each. The search depends only on a task's examples, so it runs once per task and region (108
    searches), and both skies reuse it.
- **Stability.** For each pair of tasks: the share of the 8 worlds in which they collide meaningfully. A
  **candidate invariant** is a pair with stability of 0.8 or more.
- **Structure labels, decided now.** Families 3 (`len`) and 4 (`operator.length_hint`) share one structure,
  because those two functions are identical on lists. Run 1's F5 and run 2's R2-F5 already said so. All
  other families are distinct structures.
- **A stable proposal.**
  - Any proposal (chain plus integer affine residual) that cross-predicted a partner in at least one world is
    re-evaluated in every world.
  - It is stable if it reproduces all the examples of both the task and that partner in at least 80% of the
    worlds (7 of 8).
  - A proposal that never forms in a world, because the region changed the picture, counts as not reproducing
    there. A relation that exists only where nothing tests it is not an invariant.
  - It is correct if it is right on all 20 fresh inputs (5 per region) of both tasks.

## Forecasts (JUDGMENT)

- **R3-F1.** Candidate invariants have precision of 0.9 or more for same-structure pairs. Recall is 0.7 or more
  over the same-structure pairs: 18 same-family pairs plus 9 family-3 × family-4 pairs, 27 in all.
- **R3-F2.** The family 1 × family 6 pairs that crossed in run 2 have stability of 0.5 or less.
- **R3-F3.** No decoy is in a candidate invariant.
- **R3-F4.** `abs(max(xs))`, `gcd(max(xs))` and `lcm(max(xs))` do not survive as stable proposals for family 5.
  They do not cross-predict in the NEGATIVE region.
- **R3-F5.** Stable proposals are wrong for at most 10% of the tasks that have any.
- **R3-F6.** Families 4 and 6 still have no correct proposal (no word for their twist), but can still be
  candidate invariants.

## Limits stated now

- **The worlds were chosen by Claude, and they include one region built to break the known blind corner.** A
  stable relation here is stable against these eight changes, not against changes nobody tried.
- **The pool is still Claude's.** This remains a mechanics test until a blind pool exists.
- **Eight worlds are more looks.** The scramble control is per world, and stability needs a crossing in 7 of 8,
  so a pair that crosses by chance in a single world with probability q passes with probability about
  8·q⁷. That is negligible for q ≤ 0.2. The count of looks is recorded in RESULTS.json.

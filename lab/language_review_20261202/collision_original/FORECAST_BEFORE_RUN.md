# Collision rotation: forecast, written before anything ran

Date: 2026-12-02. Builder: Claude. Lane: LAB, authority NONE. LEVIS code is imported read-only, and nothing in
`LEVIS_ASSOC_2026-12-02_V1_2` changes because of this rotation. Its SHA-256 is recorded in RUN_RECORD.json
once the run starts. This file must not be edited after that.

## The operator's picture, made exact

Every search walks a loop through the library. Two loops from different problems may cross. Repeated
crossings may mark a reusable structure. Independent checking decides whether a crossing means anything.

## Definitions (fixed now)

- **Trail.** The whole-function search runs with `record=True`, so the set of candidates it tries does not depend
  on the answers. For every candidate it evaluates on a task's examples, keep its output vector `y` and the
  library entries (`L_...` names) in its expression.
- **Closeness.** Only scalar numeric outputs count (int or float, not bool). A candidate's output `y` is
  *monotone-close* to the answers `e` when `e` is a monotone function of `y` on the examples, in either
  direction:
  - equal `y` always gives equal `e`;
  - when `y` differs, `e` either stays equal or moves the same way each time (or the opposite way each time).

  No formula for that function is named. A task's trail is the set of library entries with at least one
  monotone-close candidate.
- **Raw collision.** Two tasks whose trails share a library entry L.
- **Scramble control.** Shuffle the answers K = 199 times (seeded random permutations). The inputs stay fixed,
  and the stored output vectors are re-scored. Then `p(T, L) = (1 + shuffles where L is still on the trail) / 200`.
- **Meaningful near-fit.** L is on the trail and `p(T, L) <= 0.01`.
- **Meaningful collision.** Both tasks have a meaningful near-fit at the same L.
- **Proposal vocabulary.** Fixed now: OFFSET `e = y + b` and AFFINE `e = a*y + b`, with integers a ≠ 0 and b,
  fitted exactly on every example.
  - **Lone proposal:** one task, one monotone-close candidate, a vocabulary fit.
  - **Corroborated proposal:** both tasks of a meaningful collision at L have a proposal on L with the same form
    and the same a and b.
- **Truth.** Each proposal is checked on 20 fresh inputs per task against the generating rule. It is correct
  only if all 20 match.

## Pool (fixed rule, seeded; the code is pool.py)

- **Cores.** The integer-valued library cores on lists: `len`, `max`, `min`, `sum`, `math.prod`,
  `operator.length_hint`, `statistics.median_high`, `statistics.median_low`, `statistics.mode`.
  - Six families. Each takes a core, drawn without replacement (seed 20261202), and the twist at its position in
    the list below.
  - Three members per family, each with its own inputs.
  - Twists:
    1. `y + 5`
    2. `2*y + 3`
    3. `y - 4`
    4. `y*y + 1`, monotone only where y ≥ 0. Outside the proposal vocabulary.
    5. `-2*y + 1`, decreasing.
    6. `y // 2`, monotone but not one-to-one. Outside the proposal vocabulary.

  Each twist sits outside the lone search's reach. Its constants are not among the search's default constants
  (0, 1, 2, -1), and no unary library function adds them.
- **Decoys.**
  - Six noise tasks: answers are seeded random integers 0..20.
  - Three low-information tasks: the answer is 1 if `max(x) > 0`, else 0.
- **Inputs.** Each task has 8 examples. An input is a list of 1 to 7 integers in -5..9, seeded per task. Each
  task also has 20 fresh inputs from the same generator.

## Forecasts (JUDGMENT)

- **F1, hubs.** Raw trails are crowded. Every family task, and many decoys, will have ten or more library
  entries on its raw trail. Raw collisions will join most pairs of tasks, and raw-collision precision for
  same-family pairs will be below 0.5.
- **F2, the control.** Meaningful collisions will have precision of 0.8 or more for same-family pairs. Recall
  will be lower than for raw collisions. Noise and low-information decoys will have no meaningful near-fit at
  all (zero in at least 8 of the 9).
- **F3, two witnesses.** Some lone proposals will be wrong on fresh inputs: at least 30% of the decoys' lone
  proposals, if they have any. Corroborated proposals will be wrong at most 10% of the time.
- **F4, words for holes.** Families 4 (`y*y + 1`) and 6 (`y // 2`) can still collide meaningfully, because
  closeness names no formula. But they will get no correct proposal, because the vocabulary has no word for
  their twist. The geometry can find a shared hole that it cannot fill.
- **F5, twins.** `len` and `operator.length_hint` behave alike on lists. Wherever one is a meaningful
  collision point, the other will be too. Twin collisions are one structure seen twice, not two findings.
- **F6, cost.** All 199 shuffles re-score the stored vectors, so the scramble control costs seconds, not
  another 199 searches. The search runs once per task.

## Kill and limit, stated now

- **If F2 fails** (meaningful-collision precision below 0.8, or decoys collide meaningfully), the scramble control
  does not separate crossings that mean something from crossings by chance. Then crossings must not be used, not
  even to reorder a search, until a better control exists.
- **This is a mechanics test.** Claude wrote the pool and the vocabulary, and the families were built to share
  holes. It can show that the geometry and the control work as designed. It cannot show that real tasks come in
  families. That needs targets written blind by someone else.

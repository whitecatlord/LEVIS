# Collision rotation, run 2: forecast, written after run 1 failed and before run 2 ran

Run 1 is kept as it ran: `OUT_RUN1/`, under the definitions and forecasts in `FORECAST_BEFORE_RUN.md`.

## Why run 1 failed

F2 failed. Meaningful collisions had precision 0.129 (18 of 139), against a forecast of 0.8 or more.
The kill rule applies: **crossings defined as in run 1 must not be used, not even to reorder a search.**

The cause, seen in the chains themselves (`OUT_RUN1/PER_TASK.json` and the inspection in `REPORT.md`): run 1
placed a crossing at every library *name* in a candidate's expression.
- `min(map(neg, xs))` is `-max(xs)`, so a max family "met" a min family at the name `min`.
- `min(sorted(xs))` put the passenger `sorted` on the trail of every min task.

The control tested each task against chance, which was the right test. But the coordinates were wrong: names
are not where the structure is.

## What changes (fixed now, before running)

- **A point is a behaviour, not a name.** A fixed common sky of 24 probe lists is built by a seeded rule
  (seed `sky:20261202`, lists of 1 to 7 integers in -5..9), separate from every task. A candidate's point is
  the rank pattern of its outputs on the sky. Ties are kept and errors are marked. The pattern is read upward
  or downward, whichever is smaller, so that `max`, `-max`, `cbrt(max)` and `min(map(neg, xs))` are one point.
  Monotone closeness cannot tell those apart anyway.
- **Everything else in run 1 is unchanged:**
  - the trail, now a set of points;
  - the scramble control, with K = 199 and p ≤ 0.01 per point;
  - the pool and the closeness rule.
- **Corroboration becomes cross-prediction.**
  - A proposal fitted on task A alone (chain plus integer affine residual, as in run 1) is corroborated by task
    B only if A and B collide meaningfully at the proposal's point, and the proposal reproduces all 8 of B's
    examples exactly. B's examples were never used to fit it.
  - Both A's and B's fresh inputs then check it. It counts as correct only if it is right on all 40.

## Forecasts (JUDGMENT)

- **R2-F1.** Meaningful-collision precision for same-family pairs is 0.8 or more, with recall of 0.8 or more.
- **R2-F2.** No noise or low-information decoy has a meaningful collision with any other task.
- **R2-F3.** Cross-predicted proposals are wrong on fresh inputs for at most 10% of the tasks that have any.
  Lone proposals, as in run 1, are wrong for more than that.
- **R2-F4.** Families 4 and 6 collide meaningfully inside the family but get no cross-predicted proposal.
  Their holes have no word in the vocabulary.
- **R2-F5.** `len` and `operator.length_hint` land on the same point, so the twin problem of run 1
  disappears by construction.

## Kill rule

If R2-F1 or R2-F2 fails, crossings stay unusable, and the next attempt needs a reason found in the data,
written down before it runs. A third attempt that only loosens the thresholds is not allowed.

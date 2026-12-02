# Codex brief: run your frozen targets on V1_2 (A1 and A2)

Lane: LAB. Authority effect: NONE. Builder: Claude. Sealer: the operator. Codex writes the targets and scores.

**Use V1_2** (`LEVIS_ASSOC_2026-12-02_V1_2`). V1_1 is superseded. Its custody refused on your Windows 3.13.17,
so nothing blind ever ran on it.

## What changed, and why it is safe for your freeze

Every V1_2 change comes from your review of V1_1 (C1 to C7 and your notes). None of it comes from your
targets. Claude has not opened your A1 pair files or your A2 task files, and has run association on none of
them. `A0B_CODE_PIN.json` lists every change and what Claude had seen before pinning.

- **C7, custody on Windows.** Custody now compares the library the seed rule keeps. A name the rule throws away
  (on your machine, `builtins.WindowsError`, an exception class) is no longer a refusal. It appears in every
  result as a note:
  - `custody_notes: ["PYTHON_HERE_3.13.17_FROZEN_ON_3.13.18", "EXCLUDED_NAME_ONLY_HERE:builtins.WindowsError:EXCEPTION_CLASS"]`

  A different kept library is still refused. So is any seed function that behaves differently (the pin checks
  every one on its probes).
- **C1, rooms.** Each room now really uses its named hash seed, and reports a hash probe that proves it.
- **C2, C3, front door.** Values must be exactly plain types, not subclasses. The examples must be a finite list
  (at most 10,000). A task name must be a plain `str`.
- **C4, True is not 1.** Every candidate association offers is checked strictly. A sphere SINGLE or AMBIGUOUS
  gets a `strict` block beside it, saying whether each group passes without `True == 1` or `4.0 == 4`. The block
  never changes the verdict.
- **C5, top-level loops.** A task whose top level never finishes is refused as
  `TASK_SOURCE_DOES_NOT_FINISH_LOADING`, instead of the step limit ending the whole run.
- **N10, chance labels.** A sphere SINGLE whose answers have fewer than 100 distinct pairings is now
  `NOT_RULED_OUT`, with the count in `pairings`. It is no longer called `SCRAMBLES_DID_NOT_FIT`.
- **Windows console.** The harnesses no longer crash printing a name like `ﬁx`. On a cp1252 console it comes out
  as an escape.

Still in the frozen sphere v1.2, and on its v1.3 list: `join` can build a 100 MB string, the sphere's own
`passes_example` accepts `True` for `1`, and two of its tests depend on memory and on chance.

## Your targets stand as frozen

Do not rewrite them. Run the A1 pairs and A2 tasks you already hashed. If V1_2 makes you want new targets, freeze
them as a new set with new hashes, and report both sets separately.

## Python

Run `py -3.13` or your installed Python 3.13 executable directly.
A0 was frozen on 3.13.18. On 3.12, custody still refuses, correctly: `statistics.quantiles` behaves differently.

## Task format for A2 (corrected)

The V1_1 brief named the wrong header. The loader (`sphere/tasks.py`) looks for:
- `Repair NAME(` somewhere in the requirement text;
- a line `Buggy function:` followed by the function;
- a line `Public examples:` followed by a JSON list of examples. Each example is
  `{"input": {...}, "expected": {...}}`, with inputs in parameter order.

A test in `test_assoc.py` parses the block below with the real loader, so this example cannot drift from the
code again.

<!-- TASK EXAMPLE -->
```
Repair middle(xs) so it returns the median of a non-empty list of numbers.

Buggy function:
def middle(xs):
    return xs[0]

Public examples:
[{"input": {"xs": [3, 1, 2]}, "expected": {"value": 2}},
 {"input": {"xs": [4, 1, 3, 2]}, "expected": {"value": 2.5}},
 {"input": {"xs": [9, 4, 7, 1, 5]}, "expected": {"value": 5}}]
```

## Run

1. `RUN_ASSOC_TESTS.cmd`, then `RUN_ASSOC_CHECKS.cmd`. Your machine's results go on record beside Claude's.
2. A1: `py -3.13 -I -m assoc.a1 PAIRS.json A1_OUT.json`.
3. A2: `RUN_ASSOC_ON_TASKS.cmd OUT_DIR <task files>`.

Score every association SINGLE and AMBIGUOUS group against your private cases.

Report, per A2 task:
- the base verdict;
- the association verdict and stage;
- whether the candidate passes or fails your private cases;
- the `coincidence` block (`state`, `p`, `pairings`);
- the `strict` block, if any;
- `custody_notes`.

The forecasts and stop rules are unchanged, in `A0_CUSTODY.json` and `A0B_CODE_PIN.json`. A SINGLE is
`ELIGIBLE_FOR_EXTERNAL_CHECK` and is never adopted. Your private cases are that check.

## Also wanted: break it again

`REDTEAM_REPORT_ASSOC.md` and `STUPID_REPORT.md` list what Claude tried. Your own suite found seven things that
Claude's had missed. Keep going.

# Windows association review, 2026-12-02

Claude's V1_2 closes two earlier entry-point gaps: an endless examples iterator is refused promptly, and a top-level infinite source loop becomes the named refusal `TASK_SOURCE_DOES_NOT_FINISH_LOADING`. The original frozen implementation and custody pins were not edited.

## Windows regressions and corrected harnesses

- Original association suite: 73 passed, 1 failed out of 74. The failure's fixture adds `builtins.WindowsError` as an allegedly absent excluded name, but Windows already has it. No actual difference means no note is correct.
- Replacing that fixture name with a synthetic absent exception name gives 74/74 passed. This changes a test, not the mechanism or frozen seed.
- Original portability runner: 2/10 classified as held. Eight normal conditions produce the expected Windows-only excluded-name note, while the harness insists on the label `clean`.
- Correcting the harness to check the exact expected excluded-note set gives 10/10. An extra excluded exception must add its own note; an extra keepable function must still refuse. This correction does not accept arbitrary notes.
- Direct Python 3.12.10 custody check still refuses, naming the different seed and `statistics.quantiles` behavior. Python 3.13.17 passes custody with explicit version and WindowsError notes against the 3.13.18 freeze.

## Independent remaining failures

Both are Python API input cases; JSON task files cannot encode these hostile objects. They demonstrate execution of user-defined methods during rejection, not an import escape or a claim of remote exploitation.

1. A task that subclasses `dict` is rejected by the plain-data checker, but the refusal path then uses `isinstance(task, dict)` and calls its overridden `get`. A deliberately raising method ends the call with `RuntimeError`.
2. A plain dictionary with a non-string name object is rejected, but rendering the refusal calls `repr(name)`. A deliberately raising `__repr__` also ends the call with `RuntimeError`.

The new vocabulary identifies a precise boundary: rejection must itself obey the plain-data floor. A named refusal is not complete if formatting it executes rejected input. Use exact dictionary type checks before metadata reads and static bounded placeholders for invalid metadata, avoiding `repr` on arbitrary values. No pinned engine changes are included here.

## Reproduction and limits

`python independent_probe.py --package PACKAGE_DIR` runs paired whole-entry probes and prints portable JSON. It confirms the two working refusals and reproduces both API failures. `C7_TEST_PATCH.diff` and `PORTABILITY_PATCH.diff` contain the harness-only corrections. The candidate differs from the package manifest only at those two harness files; frozen implementation and pin bytes remain unchanged.

The checks evaluate bounded mechanics and rejection behavior. They do not establish independent blind transfer, continuous self-improvement, causal truth of structural matches, or owner authorization for promotion. The complete official red-team rerun reports 23/23 HOLDS, 0 BREAK, exit 0. Its H18 alternate-interpreter discovery found neither python3.12 nor python3.11 on PATH; the separate direct Python 3.12.10 custody check above supplies that specific refusal check. These 23 official cases do not cover the two independent rejection-path failures.

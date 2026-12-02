"""Write A0B_CODE_PIN.json once. Refuses to overwrite: a new pin is a new experiment.

    python -I pin_a0b.py

A0 (A0_CUSTODY.json) froze the dictionary: basis, seed library, search constants. It did not pin the code
that reads the dictionary, so the ordering and judging code could have been retuned after seeing blind data
without custody noticing (red team H16). A0B pins that code and how every frozen seed function answers the
probes. It is written after the red team and before any blind pair or task exists. A0 is unchanged and still
verifies clean; everything that changed between A0 and A0B is listed below, with the finding that caused it.
V1_2 is a new pin in a new package: the V1_1 pin is kept in EVIDENCE_V1_1/.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assoc import custody  # noqa: E402

CHANGES_SINCE_A0 = [
    "engine.py: the site stage runs for any number of arguments (it was skipped for three); the record lists "
    "every stage that ran. Found in the practice run on N12.",
    "fingerprint.py: order_score and library_laws call library functions through transfer.apply (copy in, "
    "ticks reset, errors as values). The ordering code had been calling them on the task's own examples and "
    "the shared probes directly: a learned function that mutates its input changed the evidence (H19).",
    "transfer.py: apply deep-copies every non-scalar, tuples included (a tuple can hold a list).",
    "transfer.py, sites.py: the function under repair is found by its name, not taken as the first function in "
    "the file; a task that does not define its function is REFUSED, not a crash (H01 harness, H07).",
    "sites.py: a task that binds a library or basis name (L_..., B_...) is REFUSED at the site stage (H07).",
    "library.py: learn() re-runs the witness transcript and ignores claimed counts (H04); needs at least one "
    "input the task did not show (H03); refuses entries that call UNCONFIRMED entries, which are no longer "
    "reachable by name (H05); checks mutation on witness and example inputs (H19); runs the entry in three "
    "fresh interpreters with different hash seeds (crossroom.py, H06); on load, every CONFIRMED page must pass "
    "its own witness again (H24); state() names the library a result used (H02).",
    "coincidence.py (new): exact permutation test for association SINGLEs, a re-run scramble for sphere "
    "SINGLEs (H01, H23). Adds JUDGMENT constants ALPHA=0.01, EXACT_UP_TO=8, SAMPLE=5000, SCRAMBLES=6, "
    "SCRAMBLE_SECONDS=60. The state never changes a verdict or an eligibility.",
    "custody.py: line endings are not content (H17); verify() also checks this pin (H16, H18). The behaviour "
    "digest rounds floats to 12 significant digits, so the last digit of a platform's libm is not a library "
    "change; anything bigger is.",
    "Unchanged: basis, seed rule, seed library, every A0 search constant. custody.verify() against A0 alone is "
    "still clean.",
    "V1_1 (this pin; supersedes the V1_0 pin of 2026-12-01T19:08:31Z, sha256 a6c5ec1aa9d3fac95c6c16dbacdc15c6292a1dd364c1d26aa9eb556e0102c8a9, kept in "
    "EVIDENCE_V1_0/): changes driven by the stupid attacks (STUPID_REPORT.md), none by blind data.",
    "engine.py, plaindata.py (new): a front door. Examples must be plain data (no cycles, depth <= 100, integers "
    "under about 3,900 digits, at most a million values; JUDGMENT) and a task may not be named after a Python "
    "builtin; otherwise REFUSED with the reason. Fences off sphere v1.2 crashes and memory blow-ups (Z07, Z08, Z10, "
    "Z13, Z30) without changing the sphere.",
    "engine.py: an answerer that raises SystemExit or similar is an answerer failure, not the end of the run; the "
    "operator's Ctrl-C still stops it (Z22).",
    "library.py: a log path that is not a file is refused (LedgerUnavailable); disk before memory (Z18); a writer "
    "with a stale view of the log is refused before writing (Z19); a broken chain names its possible causes.",
    "custody.py: torn, empty or nonsense custody files give refusal codes, never a crash (Z20).",
    "coincidence.py: above 8 examples, derangements from seeded shuffles; a true reason when none exists (Z15).",
    "coincidence.py: examples flagged \"unchanged\": true are re-paired too, and keep their flag. The task-file "
    "format flags every example, so before this the scramble never ran on N/R-format tasks (15 of the 16 "
    "practice tasks) and the A0B coincidence forecast could not have been tested.",
    "A first V1_1 pin (2026-12-01T23:34:23Z, sha256 be236bc481433b87e80989472493ba5e57acb10f751a01692a2553d12ddf4490) was withdrawn before delivery because of the "
    "previous line, found in its own practice run. It is kept in EVIDENCE_V1_1/. Nothing blind was run on it, and no "
    "evidence produced under it is reported.",
    "V1_2 (this pin; supersedes the V1_1 pin of 2026-12-02T00:16:58Z, sha256 "
    "0021d464a0ade87aae42b05d8561238852db18e330a8147d51ff366f29ac52b2, kept in EVIDENCE_V1_1/). Every change "
    "below comes from Codex's Windows review of V1_1 (CODEX_REPORT_ASSOC_V1_1_2026-12-01.md, findings C1-C7 and "
    "his notes). None comes from his A1 pairs or A2 tasks, which Claude has not opened.",
    "custody.py (C7): check() returns refusals and notes. If only names the seed rule throws away differ (Windows "
    "has builtins.WindowsError, an exception class), association runs and every result carries a note naming "
    "them; recomputing the A0 digest with the frozen excluded list tells that apart from a changed kept library, "
    "which is still refused. A0 is unchanged. A Python version other than A0's is also noted.",
    "crossroom.py (C1): rooms ran with -I, which ignores PYTHONHASHSEED, so the named seeds were never used. Now "
    "-s -P and an environment built from the seed and the variables the OS needs; every room reports a hash "
    "probe, and rooms that ignored their seeds make the check FAILED (the entry stays UNCONFIRMED).",
    "plaindata.py (C2, C3): exact types only (a subclass of int carried its own bit_length, and the check ran it); "
    "the examples must be a list or tuple of at most 10,000 (JUDGMENT; an endless iterator was read forever); "
    "every example a dict with 'args' and an 'expected' dict; dict keys checked before any lookup; one size budget "
    "for the whole task.",
    "engine.py (C2, C5): a task name must be a plain str; the task's top level is loaded once at the door under "
    "the sphere's own floor limit, and one that never finishes is REFUSED (TASK_SOURCE_DOES_NOT_FINISH_LOADING) "
    "instead of the sphere's StepLimit ending the run; any other StepLimit from the frozen sphere becomes "
    "REFUSED (STEP_LIMIT_OUTSIDE_A_CANDIDATE). Refusals no longer run any task code.",
    "transfer.py, sites.py, engine.py (C4): passes() checks candidates as strictly as the search (True is not 1, "
    "4.0 is not 4); the site stage used the sphere's loose check on its main run and let L_builtins_bool(x) "
    "through where ints were expected. A sphere SINGLE or AMBIGUOUS gets a 'strict' block beside it (up to 25 "
    "groups); it never changes the verdict.",
    "coincidence.py (Codex N10): a sphere SINGLE whose answers have so few distinct pairings that 1/pairings is "
    "above ALPHA is NOT_RULED_OUT without re-running (V1_1 said SCRAMBLES_DID_NOT_FIT after one swap); the count "
    "is reported as 'pairings'.",
    "Harnesses (not pinned code; in SHA256SUMS): output survives a cp1252 console; H21 now re-checks every answer "
    "strictly; new levis_checks/assoc_portability.py turns the machine (flags, seeds, locale, paths, a thrown-away "
    "builtin, a keepable builtin) and says whether custody answers as it should.",
    "Unchanged in V1_2: A0 (basis, seed rule, seed library, search constants), sphere v1.2, the search, the "
    "fingerprint ordering, learning's witness rules.",
]
SEEN_BEFORE_PIN = [
    "Everything listed in A0_CUSTODY.json seen_before_freeze.",
    "Practice runs of this layer on N01-N12 and R01-R04 (contaminated; EVIDENCE/practice). Association ran on "
    "N06, N11, N12 and found nothing on each.",
    "Red-team inputs written by Claude: random noise tables (seeded), the mirror, impostor, sleeper and "
    "type-pun tasks in levis_checks/assoc_redteam.py. Synthetic; never targets.",
    "Since the V1_0 pin: the other lab's six targets and their oracles (rotation package, contaminated); the "
    "stupid-attack inputs in levis_checks/assoc_stupid.py (synthetic).",
    "Since the V1_1 pin: Codex's review report and returns (findings C1-C7, the sphere's grades on Claude's practice "
    "tasks, the counts and hashes of his frozen A1 and A2 sets). Not his A1 pair files, A2 task files or private "
    "cases. Association has never been run by Claude on any A1 pair or A2 task.",
    "Since the V1_1 pin: the collision rotation (LEVIS_ASSOC_COLLISION_2026-12-02), synthetic tasks written by "
    "Claude. It imported this code read-only and changed nothing in it.",
]


FORECASTS = [
    "Coincidence: in A2, association SINGLEs whose chance is NOT_RULED_OUT fail Codex's private cases more often "
    "than SINGLEs marked UNLIKELY_BY_CHANCE (JUDGMENT). If they do not, the coincidence check is decoration and "
    "should be said so.",
]


def main():
    p = HERE / custody.PIN_NAME
    if p.exists():
        print(f'{p.name} already exists. A new pin is a new experiment: record why, in a new package.')
        sys.exit(1)
    utc = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rec = custody.code_pin_record(utc, CHANGES_SINCE_A0, SEEN_BEFORE_PIN, FORECASTS)
    p.write_text(json.dumps(rec, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    probs = custody.verify()
    print(f"pinned {utc}: {len(rec['code'])} code files, {len(rec['behaviour'])} seed behaviours; "
          f"verify: {probs or 'clean'}")
    sys.exit(1 if probs else 0)


if __name__ == '__main__':
    main()

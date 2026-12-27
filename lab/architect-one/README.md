# Architect One: the tests

**December 27, 2026 · Experimental**

Architect One is a small reasoner that starts with arithmetic, a "less than" and an "if". It learns rules from noisy readings, builds new rules out of the ones it has, and keeps nothing until a separate check and a person agree. This page shows how it was tested, including what failed.

**The engine isn't published.** The [test scripts](tests/) are here so you can see exactly what was asked. They won't run without it.

## How far to trust this

- Claude wrote the engine, the tests and the practice worlds, all on the same day. Nobody independent has reviewed them.
- For most tests, the code was fingerprinted first and then run on random seeds it hadn't seen.
- Every world is simulated. No real sensor data was used.
- These ran on Linux. The Windows launchers haven't been run yet.

## Learning rules from noise

Fourteen runs. Each has 52 real rules hidden in shaky readings where 1 in 20 is garbage, plus 12 dead wires.

| Question | Result |
| --- | --- |
| How many rules does it find? | 48.9 of 52 |
| How much does it store? | 289 bytes, against 3.1 MB of readings |
| Is it fooled by the dead wires? | No. It set aside 12 of 12 |
| Does stacking rules in shells save space? | A little. 14%, or 4% once zipped |

[light_test.js](tests/light_test.js)

## Does building on earlier rules help?

Fourteen students took a final exam of 18 new rules.

| How the student learned | New rules solved |
| --- | ---: |
| Practice puzzles in order, keeping what it learned | 15.9 |
| The same puzzles in reverse | 14.7 |
| No practice, 10 times the effort | 12.5 |
| No practice | 8.5 |
| Practice, but never keeping a rule | 8.5 |

Keeping earlier rules did most of the work. The order of the puzzles mattered much less. [school_test.js](tests/school_test.js)

## Which safeguards matter?

Twelve runs in a world that changes, gets damaged and contains false reports. There are 82 things to get right.

| Version | Right | Wrong |
| --- | ---: | ---: |
| Everything on | 74.6 | 2.6 |
| Believes other sources without checking | 69.1 | 10.4 |
| Never goes back to recheck | 59.3 | 18.1 |
| Keeps a faulty worker | 48.5 | 19.4 |
| No check before storing a rule | 22.2 | 58.8 |

Three features didn't raise the score: help from other nodes, the source filter used on its own, and the "dreaming" step. Dreaming did find a hidden object in 12 of 12 runs, and never reported one that wasn't there. [all_test.js](tests/all_test.js)

## Catching damage

| Test | Result |
| --- | --- |
| Change one stored instruction | Noticed 741 of 818 |
| Name the damaged rule from the pattern alone | 308 right, 0 wrong, 433 unsure |
| Take new readings to settle the unsure ones | 391 of 433 settled |
| Damage two rules at once | Noticed 384 of 387, but 21 were blamed on a single rule |
| Change one dot in 69,460 | Right layer named 200 of 200 |

[collide_test.js](tests/collide_test.js) · [dog_test.js](tests/dog_test.js)

## Doubting a memory instead of deleting it

Thirty restarts, with 506 good memories and 230 planted false ones.

| | One failed check deletes it | Failed checks lead to a second look |
| --- | ---: | ---: |
| Good memories kept, normal checker | 455 | 496 |
| Good memories kept, checker secretly too strict | 62 | 493 |

No planted memory got through in either of those cases. When the checker was secretly too loose, 4 of 230 did. The system spotted both broken checkers in 30 of 30 restarts. [doubt_test.js](tests/doubt_test.js)

## Saying "I know"

Across 6,995 questions, it said "I know" 2,069 times and was wrong 0 times. Without looking again before answering, it was wrong 23 times out of 2,179. [mouth_test.js](tests/mouth_test.js)

## Geometry

| Test | Result |
| --- | --- |
| Grow a 600-corner 4D shape from two markers | Works |
| Use its overlaps to repair data, 1 error | Fixed 100% |
| The same, 2 errors | Fixed 63.7%, never "fixed" to something false |
| Compare with an ordinary Reed-Solomon code | **The ordinary code repairs more with the same bytes** |
| Store ten versions as quarter turns of ten layers | 2,000 of 2,000 read back exactly |

So far, geometry hasn't been a better way to store data. It has been useful for finding what's wrong and what changed. [fourd_test.js](tests/fourd_test.js) · [quarter_test.js](tests/quarter_test.js)

## Improving itself

It tested changes to its own settings and proposed three. On 24 new runs, its score went from 49.3 to 51.0 of 52 with about half the readings. The changes are **not approved**. It can propose, but only a person can say yes. [exam_self.js](tests/exam_self.js)

## Metatron, the translator

The reasoner only handles numbers. Metatron turns words into numbers and back. It's ordinary code, not a language model.

| Test | Result |
| --- | --- |
| Sentences understood correctly | 25 of 25 |
| Asks when a sentence has two meanings | 4 of 4 |
| Refuses text that isn't numbers or a rule, including commands | 15 of 15 |
| Rules it can put into words | 215 of 259, none said wrong |
| Works out rules it never had | 48 of 54, 0 wrong, 6 "I can't" |
| Asking the best question instead of a random one | **No real gain.** 2.00 questions against 2.04 |

The first three rows use sentences Claude wrote, so real people will find gaps. [metatron_test.js](tests/metatron_test.js)

## With the LEVIS Core

The Core tracks where evidence came from. Architect One checks whether the math holds. Tested on 870 rules, half of them quietly bent:

| | Right rules accepted | Bent rules accepted |
| --- | ---: | ---: |
| Architect One alone | 435 of 435 | 0 of 435 |
| LEVIS Core alone, given real readings | 435 of 435 | 435 of 435 |
| Both together | 435 of 435 | 0 of 435 |

The Core isn't built to check the math, so this shows why the two are paired. In return, the Core counted ten copies of one source as one source every time, which Architect One can't do. This used an unpublished Core version, and its test script isn't included.

## What's still open

- Real data. Every noise pattern so far was made up for the tests.
- Scale. Nothing has been tested beyond about 50 rules.
- A real language model talking through Metatron. Only stand-ins have been tried.
- Independent review.

The ideas here have well-known relatives, including program synthesis, library learning (such as DreamCoder), robust averaging and error-correcting codes. No claim of being first is made.

## Terms

Published for reading and review. No license is granted for this folder yet.

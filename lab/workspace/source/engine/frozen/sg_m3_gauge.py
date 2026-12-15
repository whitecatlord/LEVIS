#!/usr/bin/env python3
"""LEVIS seed-ops shell growth (plan r3): M3, CONSTRUCTIVE GAUGE CHECK. TRUTH SIDE (Codex only).
FROZEN 0.1, supplied as a reference; Codex may use it or reimplement it.

  python sg_m3_gauge.py OUT_DIR/truth/truth.json M3.json

For every P1-add object (add family), apply the gauge to the TRUE seed for s = 1..6:
  core -> core + s * R_shift (mod 7), every rule offset -> offset - s (mod 7)
Decode, and count a GAUGE VARIANT when every observed shell is unchanged and the interior differs.
GAUGE VARIANTS = 1 (the identity) + successes. This counts one kind of symmetry only, never the
total number of compatible interiors (plan r3 §6.3a).
  S-R:  observed {8},     R_shift 8,  cube size 8
  S-R1: observed {9},     R_shift 9,  cube size 9
  D:    observed {8, 9},  R_shift 8 (the shift preserving shell 8), cube size 9
  V:    observed {13},    R_shift 13, cube size 13
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seedops as S  # noqa: E402
from sg_common import K  # noqa: E402

CONDITIONS = {"S-R": ({8}, 8, 8), "S-R1": ({9}, 9, 9), "D": ({8, 9}, 8, 9), "V": ({13}, 13, 13)}


def variants(seed, observed, shift, size):
    G = S.Geometry(size)
    X = S.decode(seed, G)
    obs = np.concatenate([G.shells[k] for k in sorted(observed)])
    hidden = np.flatnonzero(~np.isin(np.arange(G.M), obs))
    count = 1
    for s in range(1, K):
        alt = dict(seed, core=(seed["core"] + s * shift) % K,
                   rule=((np.asarray(seed["rule"], np.int64) - s) % K).astype(np.uint8))
        Y = S.decode(alt, G)
        if (Y[obs] == X[obs]).all() and (Y[hidden] != X[hidden]).any():
            count += 1
    return count


def main():
    truth = json.loads(Path(sys.argv[1]).read_text())
    out = {}
    for o in truth["objects"]:
        if o["population"] != "P1-add":
            continue
        seed = {"kind": "add", "core": o["core"], "rule": np.array(o["rule"], np.uint8),
                "exc_idx": np.zeros(0, np.int64), "exc_col": np.zeros(0, np.uint8)}
        out[o["id"]] = {c: variants(seed, *spec) for c, spec in CONDITIONS.items()}
    Path(sys.argv[2]).write_text(json.dumps(out, sort_keys=True, indent=1))
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()

"""LEVIS seed-ops shell growth (plan r3): shared lattice and file formats. FROZEN 0.1.

Canonical voxel order: within any shell k, voxels are listed in lexicographic (x, y, z) order of
their coordinates relative to the centre. That order is the same in every cube size, so an
observation file is independent of the cube used to read it.

Observation file (builder side; the ONLY input the builder ever receives):
  JSON {"format": "LSG-OBS-1", "obs_id": <opaque random token>, "K": 7,
        "shells": {"<k>": "<hex of uint8 colours in canonical order>", ...}}
  It carries no condition label, population or object id.
"""
import hashlib
import json
from pathlib import Path

import numpy as np

K = 7
FORMAT_OBS = "LSG-OBS-1"


def geometry(R):
    """Identical construction to seed-ops 0.2 recover_inward.geometry and seedops.Geometry."""
    N = 2 * R + 1
    c = np.indices((N,) * 3).reshape(3, -1).T.astype(np.int64) - R
    a = np.abs(c)
    d = a.max(1)
    on_max = (a == d[:, None]) & (d[:, None] > 0)
    sig = np.where(on_max, np.sign(c), 0)
    code = (sig[:, 0] + 1) * 9 + (sig[:, 1] + 1) * 3 + (sig[:, 2] + 1)
    dir_of = np.where(code > 13, code - 1, code)
    pc = c - sig
    parent = ((pc[:, 0] + R) * N + (pc[:, 1] + R)) * N + (pc[:, 2] + R)
    center = ((0 + R) * N + R) * N + R
    dir_of[center] = -1
    return {"R": R, "N": N, "M": N ** 3, "coords": c, "d": d, "dir": dir_of, "parent": parent,
            "center": center, "nc": np.flatnonzero(d > 0)}


def shell_index(g, k):
    """Indices of shell k in canonical order (C-order of the cube = lexicographic (x, y, z))."""
    return np.flatnonzero(g["d"] == k)


def write_obs(path, obs_id, shells):
    body = {"format": FORMAT_OBS, "obs_id": obs_id, "K": K,
            "shells": {str(k): np.asarray(v, np.uint8).tobytes().hex() for k, v in sorted(shells.items())}}
    Path(path).write_text(json.dumps(body, sort_keys=True))


def read_obs(path):
    raw = Path(path).read_bytes()
    body = json.loads(raw)
    assert body["format"] == FORMAT_OBS and body["K"] == K, "not a shell-growth observation file"
    shells = {int(k): np.frombuffer(bytes.fromhex(v), np.uint8) for k, v in body["shells"].items()}
    return body["obs_id"], shells, hashlib.sha256(raw).hexdigest()


def coords_of(g, idx):
    return g["coords"][np.asarray(idx, np.int64)].tolist()

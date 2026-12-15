#!/usr/bin/env python3
"""LEVIS Workspace 0.1: one M2 (CP-SAT) run in a fresh process. Reads one JSON request on
stdin, writes one JSON result on stdout. It calls the frozen sg_m2.run (FROZEN 0.1,
df2094a9...) unchanged. The clock starts before the request is read, as in the experiment."""
import json
import sys
import time
from pathlib import Path

t_start = time.perf_counter()
sys.path.insert(0, str(Path(__file__).resolve().parent / "engine" / "frozen"))
import numpy as np  # noqa: E402
import sg_m2  # noqa: E402

request = json.loads(sys.stdin.read())
shells = {int(k): np.frombuffer(bytes.fromhex(v), np.uint8) for k, v in request["shells"].items()}
budget = float(request["budget"])
result = sg_m2.run(shells, t_start, budget)
result["wall_seconds"] = round(time.perf_counter() - t_start, 4)
sys.stdout.write(json.dumps(result, sort_keys=True))

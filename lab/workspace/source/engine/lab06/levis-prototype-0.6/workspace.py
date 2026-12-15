"""W1: one bounded 2D slice of the native geometric workspace. LAB; authority NONE.

Three layers, kept apart (GEW-0.1 §4, response §3):
  typed store  the authoritative record: points, operation terms, checked facts.
  workspace    native state: nodes with placement and category, ports, receipts,
               a trace and a budget. Placement is an index, never an object
               coordinate; discarding the workspace loses no checked fact (GCIL).
  S4 + LAB     PROJECT emits a typed request; a bounded pure interpreter (S4)
               executes it on witness points; the pinned LAB computes the reference
               independently and returns an authenticated receipt; RECONCILE folds
               the result back into the workspace and the typed store.

Moves (and only these): PROJECT, RECONCILE, ROTATE_VIEW. Operations are named by
term and turn direction, never "r90" (the historical D4 grid basis uses r90 for a
clockwise grid turn; Cartesian rot k=+1 is counterclockwise).
Builder's readings of the spec: PREREGISTRATION-W1.txt (A1-A12).
"""
import copy
import hashlib
import hmac
import json
import os

import prototype
from prototype import FIXTURE_POINT, REFERENCE_SHA, identity, to_canonical

SCHEMA = "levis.workspace.v0"
MOVES = ("PROJECT", "RECONCILE", "ROTATE_VIEW")
# 0.5.1: a typed allowlist of arguments per move (replaces the 0.5 "mentions custody" check).
ALLOWED_ARGS = {"PROJECT": {"op"}, "RECONCILE": {"op", "receipt"},
                "ROTATE_VIEW": {"region", "k", "pivot"}}
SCOPE = "w1-quarter-turn-fixture"
ORIGIN = [0, 0]
BRIDGE_VERSION = "levis-bridge-0.6.0-phase3"  # must equal prototype.BRIDGE_VERSION
FRAMES = ("y-up", "y-down")
KINDS = ("input", "operation", "result")
STATUSES = ("proposed", "checked", "refused", "held")
COORD_LIMIT = 10 ** 6


# ------------------------------------------------------------------ S4 ----

def s4_execute(term, point):
    """Evaluate one typed term on one integer point. No host evaluation; integers only."""
    if not isinstance(term, dict) or not all(type(v) is int for v in point) or len(point) != 2:
        raise ValueError("malformed term or point")
    if term.get("op") == "rot":
        k = term.get("k")
        if type(k) is not int or k not in (1, -1):
            raise ValueError("outside_contract")
        x, y = point
        for _ in range(k % 4):
            x, y = -y, x
        return [x, y]
    if term.get("op") == "translate":
        dx, dy = term.get("dx"), term.get("dy")
        if type(dx) is not int or type(dy) is not int or max(abs(dx), abs(dy)) > COORD_LIMIT:
            raise ValueError("malformed translate")
        return [point[0] + dx, point[1] + dy]
    raise ValueError("unknown term")


def witness_points(point):
    """The input point, e1=(1,0) (e2=(0,1) if the input lies on the x-axis), and the origin.

    0.5.1: three non-collinear witnesses. Two independent points fix a LINEAR map only; W1
    includes an affine term (translate), and an affine map agreeing with rot on (1,2) and
    (1,0) exists (GPT W1 oracle: A(x,y) + (x-1, 0)). Three non-collinear points fix it.
    """
    return [list(point), [1, 0] if point[1] != 0 else [0, 1], list(ORIGIN)]


def term_problem(term, *, claim=False):
    """None if the term is a well-formed W1 term; otherwise the reason (malformed vs outside)."""
    if not isinstance(term, dict) or term.get("op") not in ("rot", "translate"):
        return "unknown term"
    if term["op"] == "rot":
        if type(term.get("k")) is not int:
            return "malformed term"
        if term["k"] not in (1, -1):
            return "outside_contract"
        return None
    if claim:
        return "outside_contract"  # only rotations can be claimed in W1
    dx, dy = term.get("dx"), term.get("dy")
    if type(dx) is not int or type(dy) is not int or max(abs(dx), abs(dy)) > COORD_LIMIT:
        return "malformed term"
    return None


def _canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


# ------------------------------------------------------------- typed store ----

class TypedStore:
    """Authoritative typed records. Facts are append-only and carry their receipt digest."""

    def __init__(self):
        self.refs = {}
        self.facts = []
        self.evidence = {}  # receipt digest -> the authenticated receipt (reference-side, G8)

    def add_point(self, ref, coords, frame="y-up"):
        self.refs[ref] = {"type": "point", "coords": list(coords), "frame": frame}

    def add_operation(self, ref, term, claim=None):
        self.refs[ref] = {"type": "operation", "term": dict(term),
                          "claim": dict(claim) if claim else None}

    def checked_facts(self):
        return copy.deepcopy(self.facts)


# --------------------------------------------------------------- workspace ----

class Workspace:
    def __init__(self, store, verifier, *, budget=32, verify_budget=32, palette=(0, 1, 2)):
        if len(palette) != 3 or sorted(palette) != [0, 1, 2]:
            raise ValueError("invalid palette: needs a permutation of the labels 0, 1, 2")
        self.store = store
        self.verifier = verifier
        self.palette = tuple(palette)  # category label for input, operation, result (A9)
        # 0.5.1 (G6): semantic and view generations are separate counters.
        self.state = {"schema": SCHEMA, "reference_sha256": REFERENCE_SHA,
                      "semantic_generation": 0, "view_generation": 0,
                      "nodes": {}, "ports": [], "receipts": [], "trace": [],
                      "budget": {"limit": budget, "used": 0},
                      "verify_budget": {"limit": verify_budget, "used": 0}}
        self._pending = {}

    # setup (not moves) -------------------------------------------------------
    def add_node(self, node_id, kind, ref, placement, category, frame="y-up"):
        if kind not in KINDS or len(placement) != 3 or node_id in self.state["nodes"]:
            raise ValueError("invalid node")
        self.state["nodes"][node_id] = {"id": node_id, "kind": kind, "ref": ref,
                                        "placement": list(placement), "frame": frame,
                                        "category": category, "status": "proposed"}

    def add_port(self, port_id, source, target, role):
        self.state["ports"].append({"id": port_id, "from": source, "to": target, "role": role})

    def view(self):
        """Nodes, ports and receipts: the part a view rotation must restore exactly (A8)."""
        return copy.deepcopy({k: self.state[k] for k in ("nodes", "ports", "receipts")})

    # moves ---------------------------------------------------------------------
    def move(self, name, **args):
        budget = self.state["budget"]
        if budget["used"] >= budget["limit"]:
            target = args.get("op")
            if target in self.state["nodes"] and self.state["nodes"][target]["status"] == "proposed":
                self.state["nodes"][target]["status"] = "held"
                self.state["nodes"][target]["reason"] = "budget exhausted"
            outcome = {"move": name, "executed": False, "reason": "budget exhausted"}
            self.state["trace"].append(outcome)
            return outcome
        budget["used"] += 1
        if name not in ALLOWED_ARGS or set(args) - ALLOWED_ARGS[name]:
            outcome = {"move": name, "executed": False, "refused": True,
                       "reason": "not a workspace move, or an argument outside its allowlist"}
        else:
            try:
                outcome = getattr(self, "_" + name.lower())(**args)
                outcome = {"move": name, "executed": True, **outcome}
                if name == "RECONCILE":
                    self.state["semantic_generation"] += 1
                elif name == "ROTATE_VIEW":
                    self.state["view_generation"] += 1
            except (KeyError, TypeError, ValueError) as error:
                outcome = {"move": name, "executed": False, "refused": True,
                           "reason": f"invalid arguments: {error}"}
        self.state["trace"].append(json.loads(json.dumps(outcome, default=str)))
        return outcome

    def _input_of(self, op_id):
        sources = [p["from"] for p in self.state["ports"] if p["to"] == op_id and p["role"] == "argument"]
        if len(sources) != 1:
            raise ValueError("operation needs exactly one argument port")
        return self.state["nodes"][sources[0]]

    def _project(self, op):
        node = self.state["nodes"][op]
        if node["kind"] != "operation":
            raise ValueError("PROJECT applies to operation nodes")
        typed = self.store.refs[node["ref"]]
        source = self._input_of(op)
        point = self.store.refs[source["ref"]]
        term = typed["term"]
        coords = point["coords"]
        if point["frame"] not in FRAMES:
            return self._refuse_projection(node, "invalid frame")
        if (not isinstance(coords, list) or len(coords) != 2
                or any(type(v) is not int or abs(v) > COORD_LIMIT for v in coords)):
            return self._refuse_projection(node, "malformed point")
        problem = term_problem(term) or (term_problem(typed["claim"], claim=True)
                                         if typed["claim"] is not None else None)
        if problem:
            return self._refuse_projection(node, problem)
        if tuple(to_canonical(coords, point["frame"])) != FIXTURE_POINT:
            return self._refuse_projection(node, "point_outside_fixture")
        # Canonical request bytes: no placement, color, trace, budget or generation (G6).
        request = {"term": term, "claim": typed["claim"], "frame": point["frame"],
                   "input": coords, "origin": list(ORIGIN), "scope": SCOPE,
                   "witness_points": witness_points(coords),
                   "operation_ref": node["ref"], "input_ref": source["ref"]}
        digest = identity(request)
        # The nonce binds a receipt to THIS projection without entering the request bytes.
        self._pending[op] = {"request": request, "request_sha256": digest,
                             "nonce": os.urandom(16).hex()}
        return {"op": op, "request": request, "request_sha256": digest}

    def _refuse_projection(self, node, reason):
        node["status"] = "refused"
        node["reason"] = reason
        return {"op": node["id"], "request": None, "refused_projection": reason}

    def _reconcile(self, op, receipt):
        node = self.state["nodes"][op]
        pending = self._pending.get(op)
        problem = self._receipt_problem(pending, receipt)
        record = {"op": op, "receipt_sha256": identity(receipt), "accepted": problem is None,
                  "verdict": receipt.get("verdict") if isinstance(receipt, dict) else None,
                  "problem": problem}
        self.state["receipts"].append(record)
        if problem:
            # Kept inert in the workspace for inspection; never written to the typed store.
            self.state.setdefault("rejected_receipts", []).append(
                {"op": op, "problem": problem, "receipt": copy.deepcopy(receipt)})
            node["status"], node["reason"] = "refused", f"receipt rejected: {problem}"
            return {"op": op, "status": "refused", "reason": node["reason"]}
        # Every authentic receipt is evidence, whatever its verdict (a refusal keeps its
        # counterexample rows, GPT W1 oracle W1-04).
        self.store.evidence[record["receipt_sha256"]] = copy.deepcopy(receipt)
        if receipt["verdict"] == "refused":
            node["status"], node["reason"] = "refused", receipt["reason"]
            return {"op": op, "status": "refused", "reason": receipt["reason"]}
        if receipt["verdict"] != "verified":
            node["status"], node["reason"] = "held", receipt.get("reason") or "unresolved"
            return {"op": op, "status": "held", "reason": node["reason"]}
        request = pending["request"]
        result = list(to_canonical(receipt["s4_rows"][0], request["frame"]))
        fact = {"id": f"fact-{len(self.store.facts) + 1}", "operation": request["operation_ref"],
                "input": request["input_ref"], "result": result, "source_frame": request["frame"],
                "scope": request["scope"], "receipt_sha256": record["receipt_sha256"]}
        self.store.facts.append(fact)
        node["status"] = "checked"
        node.pop("reason", None)
        result_id = f"{op}-result"
        placement = [a + b for a, b in zip(node["placement"], (1, 0, 0))]
        self.add_node(result_id, "result", fact["id"], placement, self.palette[2])
        self.state["nodes"][result_id]["status"] = "checked"
        self.add_port(f"{op}->{result_id}", op, result_id, "produces")
        del self._pending[op]
        return {"op": op, "status": "checked", "result": result, "fact": fact["id"]}

    def _receipt_problem(self, pending, receipt):
        if pending is None:
            return "no pending projection"
        if not isinstance(receipt, dict) or "mac" not in receipt:
            return "malformed receipt"
        body = {k: v for k, v in receipt.items() if k != "mac"}
        expected = hmac.new(self.verifier.key, _canonical_bytes(body), hashlib.sha256).hexdigest()
        if not isinstance(receipt["mac"], str) or not hmac.compare_digest(receipt["mac"], expected):
            return "authentication failed"
        if receipt.get("request_sha256") != pending["request_sha256"]:
            return "receipt is for a different request"
        if receipt.get("reference_sha256") != REFERENCE_SHA:
            return "receipt names a different reference"
        if receipt.get("nonce") != pending["nonce"]:
            return "stale receipt (not issued for this projection)"
        if receipt.get("bridge_version") != BRIDGE_VERSION:
            return "receipt from an unexpected bridge version"
        witnesses = pending["request"]["witness_points"]
        if receipt.get("points") != witnesses:
            return "receipt covers different witness points"
        local = [s4_execute(pending["request"]["term"], w) for w in witnesses]
        if receipt.get("s4_rows") != local:
            return "S4 rows differ from local re-execution"
        if receipt.get("verdict") not in ("verified", "refused", "unresolved"):
            return "unknown verdict"
        if receipt["verdict"] == "verified" and len(receipt.get("reference_rows", [])) != len(witnesses):
            return "reference rows do not cover every witness"
        return None

    def _rotate_view(self, region, k, pivot=(0, 0, 0)):
        if (type(k) is not int or not region or any(n not in self.state["nodes"] for n in region)
                or len(pivot) != 3 or any(type(v) is not int for v in pivot)):
            raise ValueError("ROTATE_VIEW needs an integer k, existing nodes and an integer pivot")
        for node_id in region:
            node = self.state["nodes"][node_id]
            i, j, z = (a - b for a, b in zip(node["placement"], pivot))
            for _ in range(k % 4):
                i, j = -j, i
            node["placement"] = [i + pivot[0], j + pivot[1], z + pivot[2]]
        return {"region": list(region), "k": k, "pivot": list(pivot)}

    # the step between PROJECT and RECONCILE (not a move; A3) ------------------
    def execute(self, op):
        """Run S4 on the witness points and ask the pinned LAB for an authenticated receipt.

        Not a move (A3), but verification work has its own budget (G3, 0.5.1).
        Returns None, and holds the operation, when that budget is spent.
        """
        work = self.state["verify_budget"]
        if work["used"] >= work["limit"]:
            node = self.state["nodes"][op]
            node["status"], node["reason"] = "held", "verification budget exhausted"
            return None
        work["used"] += 1
        pending = self._pending[op]
        request = pending["request"]
        rows = [s4_execute(request["term"], w) for w in request["witness_points"]]
        return self.verifier({"type": "witness", "claim": request["claim"] or request["term"],
                              "frame": request["frame"], "points": request["witness_points"],
                              "s4_rows": rows, "request_sha256": pending["request_sha256"],
                              "nonce": pending["nonce"], "reference_sha256": REFERENCE_SHA})


# ------------------------------------------------------------ W1 fixture ----

def build(verifier, *, point=(1, 2), frame="y-up", term=None, claim=None, budget=32,
          verify_budget=32, palette=(0, 1, 2)):
    """The shared W1 setup: P at [0,0,0], O at [1,0,0], port P -> O."""
    store = TypedStore()
    store.add_point("p", point, frame)
    store.add_operation("o", term or {"op": "rot", "k": 1}, claim)
    ws = Workspace(store, verifier, budget=budget, verify_budget=verify_budget, palette=palette)
    ws.add_node("P", "input", "p", [0, 0, 0], palette[0], frame)
    ws.add_node("O", "operation", "o", [1, 0, 0], palette[1], frame)
    ws.add_port("P->O", "P", "O", "argument")
    return ws


def run_operation(ws, op="O", *, forge=None):
    """PROJECT, execute, RECONCILE. `forge` may rewrite the receipt (test of W1-08)."""
    projected = ws.move("PROJECT", op=op)
    if not projected.get("executed") or projected.get("request") is None:
        return projected, None
    receipt = ws.execute(op)
    if receipt is None:
        return projected, None
    if forge:
        receipt = forge(receipt)
    return projected, ws.move("RECONCILE", op=op, receipt=receipt)


def summary(ws):
    """The case answer in the shape the W1 oracle request asked for."""
    nodes = ws.state["nodes"]
    result = next((n for n in nodes.values() if n["kind"] == "result"), None)
    fact = next((f for f in ws.store.facts if result and f["id"] == result["ref"]), None)
    accepted = [r for r in ws.state["receipts"] if r["accepted"]]
    return {
        "verdict": (ws.state["receipts"][-1]["verdict"] if ws.state["receipts"]
                    and ws.state["receipts"][-1]["accepted"] else
                    "rejected" if ws.state["receipts"] else None),
        "result": fact["result"] if fact else None,
        "placements": {k: n["placement"] for k, n in sorted(nodes.items())},
        "statuses": {k: n["status"] for k, n in sorted(nodes.items())},
        "reasons": {k: n["reason"] for k, n in sorted(nodes.items()) if "reason" in n},
        "categories": {k: n["category"] for k, n in sorted(nodes.items())},
        "moves_used": ws.state["budget"]["used"], "accepted_receipts": len(accepted),
        "facts": len(ws.store.facts),
    }


def run_case(case_id, verifier):
    """Run one W1 fixture case (response §5) and return its summary."""
    forged = lambda r: {**r, "s4_rows": [[2, -1], r["s4_rows"][1]]}  # noqa: E731
    setups = {
        "W1-01": {}, "W1-02": {"term": {"op": "rot", "k": -1}},
        "W1-03": {"point": (1, -2), "frame": "y-down"},
        "W1-04": {"term": {"op": "translate", "dx": -3, "dy": -1}, "claim": {"op": "rot", "k": 1}},
        "W1-05": {}, "W1-06": {}, "W1-07": {"palette": (2, 0, 1)}, "W1-08": {}, "W1-09": {},
        "W1-10": {"budget": 2}, "W1-10b": {"budget": 1}, "W1-11": {},
        "W1-12": {"point": (9, 2)}, "W1-13": {"term": {"op": "rot", "k": 2}},
    }
    ws = build(verifier, **setups[case_id])
    run_operation(ws, forge=forged if case_id == "W1-08" else None)
    extra = {}
    if case_id == "W1-05":
        ws.move("ROTATE_VIEW", region=sorted(ws.state["nodes"]), k=1, pivot=(0, 0, 0))
        again = ws.move("PROJECT", op="O")
        extra["reprojected_request_identical"] = (
            again.get("request_sha256") == identity(_first_request(ws)))
    if case_id == "W1-06":
        snapshot = ws.view()
        ws.move("ROTATE_VIEW", region=sorted(ws.state["nodes"]), k=1, pivot=(0, 0, 0))
        ws.move("ROTATE_VIEW", region=sorted(ws.state["nodes"]), k=-1, pivot=(0, 0, 0))
        extra["view_restored"] = ws.view() == snapshot
    if case_id == "W1-09":
        snapshot = ws.view()
        outcome = ws.move("SET", target="custody", field="admitted", value=True)
        extra["custody_move_refused"] = outcome.get("refused", False)
        extra["unchanged"] = ws.view() == snapshot
    if case_id == "W1-11":
        facts = ws.store.checked_facts()
        store = ws.store
        del ws
        extra["facts_after_discard"] = store.checked_facts()
        extra["nothing_lost"] = extra["facts_after_discard"] == facts
        return {"case": case_id, "workspace": "discarded", **extra}
    return {"case": case_id, **summary(ws), **extra}


def _first_request(ws):
    first = next(t for t in ws.state["trace"] if t.get("move") == "PROJECT" and t.get("request"))
    return first["request"]

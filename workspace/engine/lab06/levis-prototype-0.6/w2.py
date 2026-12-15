"""W2: internal geometric diversity. LAB; authority NONE. (0.6, Phase 3: the core.)

Many interiors can produce one exterior. W2 keeps the interiors apart. Every route is its own
pathway in the typed store; equivalent routes share a class id, which is a LINK, never a merge.
Nothing is rewritten or shortened; "shortenable" is a derived annotation for a future learner.

Sources:
  spec      LEVIS-W2-Specification-DRAFT.txt, revision 2 (dcb4f473...), signed W2-D1..D3
  readings  PREREGISTRATION-W2.txt, sealed (e7b25707...), R1-R12
  scoring   owner signature record, 14 December: D3 (= F2) and D4 (= F4)

Layers, as in W1:
  typed store  authoritative (PathwayStore: points, objects, operations, pathway records)
  workspace    native state; disposable (W2Workspace)
  S4 + LAB     S4 composes exact integer matrices. The pinned LAB applies its own
               transform_point one primitive at a time to every witness. Equivalence to the
               target needs BOTH exact map equality AND LAB rows equal to the LAB's target rows
               on every witness.

Phase 4 (0.6):
  - each pathway appears in the workspace as a chain of operation nodes, one per primitive,
    with ports and per-primitive colors from a codebook; ROTATE_VIEW stays view-only;
  - color is metadata. Relabeling the palette and codebook together, or changing what color
    encodes, changes no verdict, class, receipt, placement or admission;
  - Arm I: the plain typed baseline. It uses the same typed store, the same verified service
    (identical request bytes, the same LAB call and receipt checks) and the same verification
    budget, but has no workspace at all. It runs beside the workspace arm.
  The workspace arm and Arm I share one projection (project_request), one LAB message
  (lab_request), one receipt check (receipt_problem) and one record builder (pathway_record),
  so they can differ only in what the workspace adds.
"""
import copy
import hashlib
import hmac
import json
import os

from prototype import REFERENCE_SHA, identity
from workspace import (COORD_LIMIT, FRAMES, TypedStore, Workspace, _canonical_bytes,
                       to_canonical)
import workspace

SCOPE = "w2-pathway-fixture"
MAX_STEPS = 6
PRIMITIVES = {  # W2-D1, Cartesian action in a y-up frame
    ("rot", 1): ((0, -1), (1, 0)),            # quarter turn counterclockwise
    ("rot", -1): ((0, 1), (-1, 0)),           # quarter turn clockwise
    ("reflect", "x"): ((1, 0), (0, -1)),      # (x, y) -> (x, -y)
    ("reflect", "y"): ((-1, 0), (0, 1)),      # (x, y) -> (-x, y)
    ("reflect", "diag"): ((0, 1), (1, 0)),    # (x, y) -> (y, x)
    ("reflect", "antidiag"): ((0, -1), (-1, 0)),  # (x, y) -> (-y, -x)
}
IDENTITY = ((1, 0), (0, 1))
FLIP = ((1, 0), (0, -1))  # the y-up <-> y-down coordinate rule
FIXTURE_P = (1, 2)
P_WITNESSES = ([1, 2], [1, 0], [0, 0])  # three non-collinear points fix an affine map
CORNERS = {"a": [1, 1], "b": [-1, 1], "c": [-1, -1], "d": [1, -1]}
ROLES = ("a", "b", "c", "d")
TARGET = [{"op": "rot", "k": 1}]  # R2: rot +1 in canonical y-up, for every case


class TermError(ValueError):
    """A term the contract refuses. kind is "malformed" or "outside_contract"."""

    def __init__(self, kind, detail):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


# ------------------------------------------------------------------ terms ----

def primitive(step):
    """Validate one primitive. An unknown primitive or a non-integer argument is malformed. A
    quarter turn other than +1 or -1 is well-formed but outside the contract (as in W1)."""
    if not isinstance(step, dict):
        raise TermError("malformed", "a step must be an object")
    op = step.get("op")
    if op == "rot":
        if set(step) != {"op", "k"} or type(step["k"]) is not int:
            raise TermError("malformed", "rot needs exactly one integer k")
        if step["k"] not in (1, -1):
            raise TermError("outside_contract", "only quarter turns k = +1 or -1")
        return {"op": "rot", "k": step["k"]}
    if op == "reflect":
        axis = step.get("axis")
        if set(step) != {"op", "axis"} or not isinstance(axis, str) or ("reflect", axis) not in PRIMITIVES:
            raise TermError("malformed", "reflect needs axis x, y, diag or antidiag")
        return {"op": "reflect", "axis": axis}
    if op == "translate":
        if set(step) != {"op", "dx", "dy"} or any(type(step[a]) is not int for a in ("dx", "dy")):
            raise TermError("malformed", "translate needs integer dx and dy")
        if max(abs(step["dx"]), abs(step["dy"])) > COORD_LIMIT:
            raise TermError("malformed", "translate beyond the coordinate bound")
        return {"op": "translate", "dx": step["dx"], "dy": step["dy"]}
    raise TermError("malformed", "unknown primitive")


def steps_of(term):
    """The ordered primitive list of a term. compose [t1, ..., tn] applies t1 first (R1).
    Empty composition: malformed. More than 6 steps: well-formed but outside_contract.
    Nested composition is not a primitive, so it is malformed."""
    if not isinstance(term, dict):
        raise TermError("malformed", "a term must be an object")
    if term.get("op") == "compose":
        if set(term) != {"op", "steps"} or not isinstance(term["steps"], list):
            raise TermError("malformed", "compose needs exactly a list of steps")
        if not term["steps"]:
            raise TermError("malformed", "empty composition")
        steps = [primitive(step) for step in term["steps"]]
        if len(steps) > MAX_STEPS:
            raise TermError("outside_contract", f"composition longer than {MAX_STEPS} steps")
        return steps
    return [primitive(term)]


# ------------------------------------------------------------ exact maps ----

def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(2)) for j in range(2))
                 for i in range(2))


def _vec(a, v):
    return tuple(sum(a[i][k] * v[k] for k in range(2)) for i in range(2))


def compose(steps):
    """Exact integer composition, left to right: f(p) = M p + t."""
    matrix, shift = IDENTITY, (0, 0)
    for step in steps:
        if step["op"] == "translate":
            shift = (shift[0] + step["dx"], shift[1] + step["dy"])
        else:
            a = PRIMITIVES[(step["op"], step.get("k", step.get("axis")))]
            matrix, shift = _mul(a, matrix), _vec(a, shift)
    return matrix, shift


def canonical_map(steps, frame):
    """R5 and F3: compose on the written coordinates, then conjugate the WHOLE map by the
    frame flip. Primitives are never renamed."""
    if frame not in FRAMES:
        raise ValueError("invalid frame")
    matrix, shift = compose(steps)
    if frame == "y-down":
        matrix, shift = _mul(FLIP, _mul(matrix, FLIP)), _vec(FLIP, shift)
    return {"M": [list(r) for r in matrix], "t": list(shift)}


def apply(mapping, point):
    m, t = mapping["M"], mapping["t"]
    return [m[0][0] * point[0] + m[0][1] * point[1] + t[0],
            m[1][0] * point[0] + m[1][1] * point[1] + t[1]]


def class_id(mapping):
    """R4: a digest of the canonical map alone, independent of object, frame and route."""
    return identity({"M": mapping["M"], "t": mapping["t"]})


def witnesses(obj):
    return [list(p) for p in P_WITNESSES] if obj == "P" else [list(CORNERS[r]) for r in ROLES]


def role_view(rows):
    """R11: role -> the original corner whose position it lands on (None if off the corner
    set), and whether the silhouette (the set of corner positions) is unchanged."""
    where = {tuple(v): r for r, v in CORNERS.items()}
    mapping = {r: where.get(tuple(row)) for r, row in zip(ROLES, rows)}
    unchanged = sorted(map(tuple, rows)) == sorted(map(tuple, CORNERS.values()))
    return mapping, unchanged


def first_difference(obj, rows, target_rows):
    for index, (got, want) in enumerate(zip(rows, target_rows)):
        if got != want:
            if obj == "P":
                return f"witness {index + 1} ({P_WITNESSES[index][0]},{P_WITNESSES[index][1]})"
            return f"role {ROLES[index]}"
    return None


# ------------------------------------------------------------ typed store ----

class PathwayStore(TypedStore):
    """The authoritative record. Pathway records are append-only and never rewritten; class
    membership and "shortenable" are DERIVED on read, so a shorter route arriving later
    annotates without touching any stored record."""

    def __init__(self):
        super().__init__()
        self._pathways = []

    def add_object(self, ref, corners, frame="y-up"):
        self.refs[ref] = {"type": "object", "object": "L",
                          "corners": {r: list(v) for r, v in corners.items()}, "frame": frame}

    def add_pathway(self, record):
        record = copy.deepcopy(record)
        record["id"] = f"pathway-{len(self._pathways) + 1}"
        self._pathways.append(record)
        return record["id"]

    def records(self):
        return copy.deepcopy(self._pathways)

    def classes(self):
        links = {}
        for p in self._pathways:
            links.setdefault(p["class_id"], []).append(p["id"])
        return links

    def view(self, pathway_id, *, among=None):
        """One record plus its derived annotations. `among` restricts the shortenable
        comparison to a set of pathway ids (D3: the scored §12 field uses W2-01..W2-09)."""
        record = next(p for p in self._pathways if p["id"] == pathway_id)
        pool = [p for p in self._pathways if among is None or p["id"] in among]
        shorter = [p["id"] for p in pool if p["class_id"] == record["class_id"]
                   and p["status"] == "checked"
                   and p["cost"]["primitives"] < record["cost"]["primitives"]]
        out = copy.deepcopy(record)
        out["linked"] = [i for i in self.classes()[record["class_id"]] if i != pathway_id]
        out["shortenable"] = bool(shorter)
        out["shorter_pathways"] = shorter
        return out


# ---------------------------------------------- shared by both arms ----

COLOR_KEYS = ("rot+1", "rot-1", "reflect x", "reflect y", "reflect diag", "reflect antidiag",
              "translate")
DEFAULT_CODEBOOK = {key: 3 + i for i, key in enumerate(COLOR_KEYS)}  # 0-2: input/operation/result


def color_key(step):
    if step["op"] == "rot":
        return "rot+1" if step["k"] == 1 else "rot-1"
    if step["op"] == "reflect":
        return f"reflect {step['axis']}"
    return "translate"


def relabel(palette, codebook, permutation):
    """Rename every color label together, palette AND codebook (a relabeling). A change of
    what color ENCODES (a different codebook) is a separate operation and not this one."""
    return (tuple(permutation[c] for c in palette),
            {key: permutation[c] for key, c in codebook.items()})


def project_request(store, input_ref, operation_ref):
    """The canonical W2 request for one pathway, or the reason it is refused. Returns
    (request, reason, detail). The request bytes never contain placement, color, trace, budget
    or generation (G6)."""
    typed = store.refs[operation_ref]
    item = store.refs[input_ref]
    frame = item["frame"]
    if frame not in FRAMES:
        return None, "invalid frame", None
    try:
        steps = steps_of(typed["term"])
        claim = steps_of(typed["claim"]) if typed["claim"] is not None else None
    except TermError as error:
        return None, error.kind, error.detail
    if item["type"] == "point":
        coords = item["coords"]
        if (not isinstance(coords, list) or len(coords) != 2
                or any(type(v) is not int or abs(v) > COORD_LIMIT for v in coords)):
            return None, "malformed point", None
        if tuple(to_canonical(coords, frame)) != FIXTURE_P:
            return None, "point_outside_fixture", None
        obj, written = "P", list(coords)
    elif item["type"] == "object" and item.get("object") == "L":
        corners = item["corners"]
        if (set(corners) != set(ROLES)
                or any(list(to_canonical(corners[r], frame)) != CORNERS[r] for r in ROLES)):
            return None, "object_outside_fixture", None
        obj, written = "L", {r: list(corners[r]) for r in ROLES}
    else:
        return None, "unknown input", None
    request = {"scope": SCOPE, "object": obj, "frame": frame, "input": written,
               "steps": steps, "claim": claim, "target": claim or TARGET,
               "witness_points": witnesses(obj),
               "operation_ref": operation_ref, "input_ref": input_ref}
    return request, None, None


def lab_request(request, digest, nonce):
    """S4 on the witnesses, and the message to the pinned LAB."""
    mapping = canonical_map(request["steps"], request["frame"])
    rows = [apply(mapping, w) for w in request["witness_points"]]
    return {"type": "w2_witness", "steps": request["steps"], "target": request["target"],
            "frame": request["frame"], "points": request["witness_points"], "s4_rows": rows,
            "request_sha256": digest, "nonce": nonce, "reference_sha256": REFERENCE_SHA}


def receipt_problem(key, pending, receipt):
    """None if the receipt is authentic and belongs to THIS projection; otherwise the reason."""
    if pending is None:
        return "no pending projection"
    if not isinstance(receipt, dict) or "mac" not in receipt:
        return "malformed receipt"
    body = {k: v for k, v in receipt.items() if k != "mac"}
    expected = hmac.new(key, _canonical_bytes(body), hashlib.sha256).hexdigest()
    if not isinstance(receipt["mac"], str) or not hmac.compare_digest(receipt["mac"], expected):
        return "authentication failed"
    if receipt.get("type") != "w2_witness":
        return "not a W2 receipt"
    if receipt.get("request_sha256") != pending["request_sha256"]:
        return "receipt is for a different request"
    if receipt.get("reference_sha256") != REFERENCE_SHA:
        return "receipt names a different reference"
    if receipt.get("nonce") != pending["nonce"]:
        return "stale receipt (not issued for this projection)"
    if receipt.get("bridge_version") != workspace.BRIDGE_VERSION:
        return "receipt from an unexpected bridge version"
    request = pending["request"]
    if receipt.get("steps") != request["steps"]:
        return "receipt names a different primitive list"
    if receipt.get("target") != request["target"]:
        return "receipt names a different target"
    if receipt.get("frame") != request["frame"]:
        return "receipt names a different frame"
    if receipt.get("points") != request["witness_points"]:
        return "receipt covers different witness points"
    mapping = canonical_map(request["steps"], request["frame"])
    if receipt.get("s4_rows") != [apply(mapping, w) for w in request["witness_points"]]:
        return "S4 rows differ from local re-execution"
    if receipt.get("verdict") not in ("verified", "refused", "unresolved"):
        return "unknown verdict"
    if receipt["verdict"] == "verified" and (
            len(receipt.get("reference_rows", [])) != len(request["witness_points"])
            or len(receipt.get("target_rows", [])) != len(request["witness_points"])):
        return "reference rows do not cover every witness"
    return None


def pathway_record(request, receipt, receipt_sha256):
    """The typed pathway record for an ACCEPTED, verified receipt, or (None, reason) when the
    operation must be held. Both arms decide equivalence here, the same way."""
    obj, points = request["object"], request["witness_points"]
    mapping = canonical_map(request["steps"], request["frame"])
    target = canonical_map(request["target"], "y-up")
    exact_target_rows = [apply(target, w) for w in points]
    if receipt["target_rows"] != exact_target_rows:
        return None, "LAB target rows differ from the exact target"
    rows = receipt["reference_rows"]
    exact_equal = mapping == target
    lab_equal = rows == receipt["target_rows"]
    if exact_equal != lab_equal:  # impossible for affine maps on 3 non-collinear witnesses
        return None, "exact and LAB equivalence disagree"
    equivalent = exact_equal and lab_equal
    pathway = {
        "object": obj, "frame": request["frame"], "input": request["input_ref"],
        "operation": request["operation_ref"], "primitives": copy.deepcopy(request["steps"]),
        "map": mapping, "class_id": class_id(mapping),
        "receipt_sha256": receipt_sha256,
        "cost": {"primitives": len(request["steps"]), "verifier_calls": 1},
        "conditions": {"frame": request["frame"],
                       "domain": "fixture P (1,2)" if obj == "P" else "fixture L",
                       "map": "linear" if mapping["t"] == [0, 0] else "affine"},
        "status": "checked", "equivalent_to_target": equivalent,
        "claim": copy.deepcopy(request["claim"]),
        "claim_verdict": None if request["claim"] is None else (
            "VERIFIED" if equivalent else "REFUSED"),
        # R10: the first distinguishing witness or role belongs to a claim verdict only.
        "first_distinguishing": None if request["claim"] is None or equivalent else
        first_difference(obj, rows, receipt["target_rows"]),
        "negative_example_for": (class_id(target) if request["claim"] is not None
                                 and not equivalent else None),
    }
    if obj == "P":
        pathway["witness_rows"] = rows
        pathway["written_result"] = (list(to_canonical(rows[0], request["frame"]))
                                     if request["frame"] == "y-down" else None)
    else:
        roles, unchanged = role_view(rows)
        pathway["role_mapping"] = roles if all(roles.values()) else None
        pathway["role_positions"] = None if all(roles.values()) else dict(zip(ROLES, rows))
        pathway["silhouette_unchanged"] = unchanged
    return pathway, None


# --------------------------------------------------------------- workspace ----

class W2Workspace(Workspace):
    """The W1 workspace with W2 projection, execution and reconciliation. Moves, budgets,
    nonces, ROTATE_VIEW and the argument allowlist are inherited unchanged.

    Phase 4: a pathway is shown as a chain of operation nodes, one per primitive, colored from
    the codebook. The chain is a VIEW of one typed operation: one projection, one receipt for
    the full primitive list, and the chain's statuses follow the pathway's operation node."""

    def __init__(self, store, verifier, *, budget=32, verify_budget=32, palette=(0, 1, 2),
                 codebook=None):
        super().__init__(store, verifier, budget=budget, verify_budget=verify_budget)
        codebook = dict(DEFAULT_CODEBOOK if codebook is None else codebook)
        if (len(palette) != 3 or set(codebook) != set(COLOR_KEYS)
                or any(type(c) is not int for c in list(palette) + list(codebook.values()))):
            raise ValueError("invalid palette or codebook")
        self.palette = tuple(palette)
        self.codebook = codebook
        self._chains = {}

    def add_chain(self, op, steps):
        node = self.state["nodes"][op]
        row = node["placement"][1]
        previous = self._input_of(op)["id"]
        chain = []
        for index, step in enumerate(steps, 1):
            step_id = f"{op}/{index}"
            self.add_node(step_id, "operation", node["ref"], [index, row, 0],
                          self.codebook[color_key(step)], node["frame"])
            self.state["nodes"][step_id].update(
                {"step": index, "primitive": dict(step), "pathway": op})
            self.add_port(f"{previous}->{step_id}", previous, step_id, "step")
            previous = step_id
            chain.append(step_id)
        self.add_port(f"{previous}->{op}", previous, op, "step")
        self._chains[op] = chain

    def _mirror(self, op):
        if op not in self._chains:
            return
        source = self.state["nodes"][op]
        for step_id in self._chains[op]:
            node = self.state["nodes"][step_id]
            node["status"] = source["status"]
            if "reason" in source:
                node["reason"] = source["reason"]
            else:
                node.pop("reason", None)

    def move(self, name, **args):
        outcome = super().move(name, **args)
        if isinstance(args.get("op"), str):
            self._mirror(args["op"])
        return outcome

    def _project(self, op):
        node = self.state["nodes"][op]
        if node.get("pathway"):
            raise ValueError("a step is projected with its pathway, never alone")
        if node["kind"] != "operation":
            raise ValueError("PROJECT applies to operation nodes")
        source = self._input_of(op)
        request, reason, detail = project_request(self.store, source["ref"], node["ref"])
        if request is None:
            if detail:
                node["detail"] = detail
            return self._refuse_projection(node, reason)
        digest = identity(request)
        self._pending[op] = {"request": request, "request_sha256": digest,
                             "nonce": os.urandom(16).hex()}
        return {"op": op, "request": request, "request_sha256": digest}

    def execute(self, op):
        """S4 on the witnesses, then the pinned LAB. Costs one unit of verification budget."""
        work = self.state["verify_budget"]
        if work["used"] >= work["limit"]:
            node = self.state["nodes"][op]
            node["status"], node["reason"] = "held", "verification budget exhausted"
            self._mirror(op)
            return None
        work["used"] += 1
        pending = self._pending[op]
        return self.verifier(lab_request(pending["request"], pending["request_sha256"],
                                         pending["nonce"]))

    def _receipt_problem(self, pending, receipt):
        return receipt_problem(self.verifier.key, pending, receipt)

    def _reconcile(self, op, receipt):
        node = self.state["nodes"][op]
        pending = self._pending.get(op)
        problem = self._receipt_problem(pending, receipt)
        record = {"op": op, "receipt_sha256": identity(receipt), "accepted": problem is None,
                  "verdict": receipt.get("verdict") if isinstance(receipt, dict) else None,
                  "problem": problem}
        self.state["receipts"].append(record)
        if problem:
            self.state.setdefault("rejected_receipts", []).append(
                {"op": op, "problem": problem, "receipt": copy.deepcopy(receipt)})
            node["status"], node["reason"] = "refused", f"receipt rejected: {problem}"
            return {"op": op, "status": "refused", "reason": node["reason"]}
        self.store.evidence[record["receipt_sha256"]] = copy.deepcopy(receipt)
        if receipt["verdict"] == "refused":  # S4 disagrees with the LAB on its OWN map
            node["status"], node["reason"] = "refused", receipt["reason"]
            return {"op": op, "status": "refused", "reason": receipt["reason"]}
        if receipt["verdict"] != "verified":
            node["status"], node["reason"] = "held", receipt.get("reason") or "unresolved"
            return {"op": op, "status": "held", "reason": node["reason"]}
        pathway, hold = pathway_record(pending["request"], receipt, record["receipt_sha256"])
        if pathway is None:
            node["status"], node["reason"] = "held", hold
            return {"op": op, "status": "held", "reason": node["reason"]}
        pathway_id = self.store.add_pathway(pathway)
        node["status"] = "checked"
        node.pop("reason", None)
        if pathway["claim_verdict"] == "REFUSED":
            node["claim"] = "refused: not equivalent to the claimed target"
        result_id = f"{op}-result"
        placement = [a + b for a, b in zip(node["placement"], (1, 0, 0))]
        self.add_node(result_id, "result", pathway_id, placement, self.palette[2])
        self.state["nodes"][result_id]["status"] = "checked"
        self.add_port(f"{op}->{result_id}", op, result_id, "produces")
        del self._pending[op]
        return {"op": op, "status": "checked", "pathway": pathway_id,
                "class_id": pathway["class_id"], "claim_verdict": pathway["claim_verdict"]}


# ------------------------------------------------------------ W2 fixtures ----

def _add_input(store, case):
    ref = f"{case['id']}:in"
    if case["object"] == "P":
        store.add_point(ref, list(case["point"]), case["frame"])
    else:
        store.add_object(ref, case["corners"], case["frame"])
    return ref


def build(store, verifier, case, *, budget=32, verify_budget=32, palette=(0, 1, 2),
          codebook=None):
    """One case on a SHARED typed store. Input at [0,0,0]; for pathway i (row 2(i-1)) the
    chain of steps at [1..n, row, 0], its operation node at [n+1, row, 0] and, once checked,
    its result at [n+2, row, 0]. A term with no valid primitive list gets no chain."""
    tag = case["id"]
    frame = case["frame"]
    input_ref = _add_input(store, case)
    ws = W2Workspace(store, verifier, budget=budget, verify_budget=verify_budget,
                     palette=palette, codebook=codebook)
    ws.add_node("IN", "input", input_ref, [0, 0, 0], ws.palette[0], frame)
    terms = case.get("pathways") or [case["term"]]
    ops = []
    for index, term in enumerate(terms, 1):
        op = f"O{index}"
        store.add_operation(f"{tag}:op{index}", term, case.get("claim"))
        try:
            steps = steps_of(term)
        except TermError:
            steps = None
        row = 2 * (index - 1)
        ws.add_node(op, "operation", f"{tag}:op{index}", [len(steps or ()) + 1, row, 0],
                    ws.palette[1], frame)
        ws.add_port(f"IN->{op}", "IN", op, "argument")
        if steps:
            ws.add_chain(op, steps)
        ops.append(op)
    return ws, ops


def run_pathway(ws, op):
    projected = ws.move("PROJECT", op=op)
    if not projected.get("executed") or projected.get("request") is None:
        return projected, None
    receipt = ws.execute(op)
    if receipt is None:
        return projected, None
    return projected, ws.move("RECONCILE", op=op, receipt=receipt)


def load_cases(path):
    with open(path, encoding="utf-8") as handle:
        cases = json.load(handle)["cases"]
    return {k: {"id": k, **v} for k, v in cases.items()}


REFERENCE_CASES = tuple(f"W2-0{i}" for i in range(1, 10))  # D3: the scored §12 comparison set


def run_all(verifier, cases, **options):
    """Every case on ONE typed store (workspaces are disposable). Returns per-case answers in
    the shape of the sealed pre-registration, plus the store."""
    answers, store, _ = run_all_detailed(verifier, cases, **options)
    return answers, store


def run_all_detailed(verifier, cases, *, palette=(0, 1, 2), codebook=None):
    """As run_all, plus per-case workspace detail: the view (nodes, ports, receipts), the
    request digests, and the receipt bodies with the per-run nonce and MAC removed."""
    store = PathwayStore()
    raw, details = {}, {}
    for case_id, case in sorted(cases.items()):
        ws, ops = build(store, verifier, case, palette=palette, codebook=codebook)
        outcomes, digests = [], {}
        for op in ops:
            projected, reconciled = run_pathway(ws, op)
            digests[op] = projected.get("request_sha256")
            node = ws.state["nodes"][op]
            pathway_id = reconciled.get("pathway") if reconciled else None
            outcomes.append({"op": op, "node": copy.deepcopy(node), "pathway": pathway_id,
                             "steps": _step_count(case, op)})
        raw[case_id] = outcomes
        details[case_id] = {
            "view": ws.view(), "requests": digests,
            "moves": ws.state["budget"]["used"], "verifier_calls": ws.state["verify_budget"]["used"],
            "receipts": [_portable(store.evidence[r["receipt_sha256"]])
                         for r in ws.state["receipts"] if r["receipt_sha256"] in store.evidence]}
    return _answers(store, cases, raw), store, details


def _portable(receipt):
    return {k: v for k, v in receipt.items() if k not in ("nonce", "mac")}


def _answers(store, cases, raw):
    reference_ids = {o["pathway"] for c in REFERENCE_CASES for o in raw.get(c, []) if o["pathway"]}
    answers = {}
    for case_id, outcomes in raw.items():
        parts = [_answer(store, o, reference_ids) for o in outcomes]
        answers[case_id] = parts[0] if len(parts) == 1 else {"object": cases[case_id]["object"],
                                                              "status": "ok", "pathways": parts}
    return answers


def _step_count(case, op):
    term = (case.get("pathways") or [case["term"]])[int(op[1:]) - 1]
    if isinstance(term, dict) and term.get("op") == "compose" and isinstance(term.get("steps"), list):
        return len(term["steps"])
    return 1


def _answer(store, outcome, reference_ids):
    node = outcome["node"]
    if outcome["pathway"] is None:
        status = node.get("reason") if node["status"] == "refused" else node["status"]
        return {"status": status, "steps": outcome["steps"], "class": None, "pathway": None}
    p = store.view(outcome["pathway"])
    scored = store.view(outcome["pathway"], among=reference_ids | {outcome["pathway"]})
    answer = {"object": p["object"], "status": "ok", "steps": p["cost"]["primitives"],
              "class_id": p["class_id"], "map": p["map"],
              "equivalent_to_target": p["equivalent_to_target"],
              "claim_verdict": p["claim_verdict"], "first_distinguishing": p["first_distinguishing"],
              "shortenable_ref": scored["shortenable"], "shortenable_store": p["shortenable"]}
    if p["object"] == "P":
        answer.update({"witness_rows": p["witness_rows"], "written_result": p["written_result"]})
    else:
        answer.update({"role_mapping": p["role_mapping"],
                       "silhouette_unchanged": p["silhouette_unchanged"]})
        if p["role_positions"] is not None:
            answer["role_positions"] = p["role_positions"]
    return answer


# ------------------------------------------------------------------ Arm I ----

def arm_i(verifier, cases, *, verify_budget=32):
    """Arm I, the plain typed baseline: the same typed store, the same verified service
    (project_request, lab_request, receipt_problem, pathway_record) and the same verification
    budget per case, with NO workspace: no nodes, placements, colors, chains, moves or views.
    Returns (answers, store, details) in the same shape as run_all_detailed."""
    store = PathwayStore()
    raw, details = {}, {}
    for case_id, case in sorted(cases.items()):
        input_ref = _add_input(store, case)
        terms = case.get("pathways") or [case["term"]]
        calls, outcomes, digests, receipts = 0, [], {}, []
        for index, term in enumerate(terms, 1):
            op, ref = f"O{index}", f"{case['id']}:op{index}"
            store.add_operation(ref, term, case.get("claim"))
            node, pathway_id = {"status": "proposed"}, None
            request, reason, _ = project_request(store, input_ref, ref)
            if request is None:
                node = {"status": "refused", "reason": reason}
            elif calls >= verify_budget:
                node = {"status": "held", "reason": "verification budget exhausted"}
            else:
                digest, nonce = identity(request), os.urandom(16).hex()
                digests[op] = digest
                receipt = verifier(lab_request(request, digest, nonce))
                calls += 1
                pending = {"request": request, "request_sha256": digest, "nonce": nonce}
                problem = receipt_problem(verifier.key, pending, receipt)
                if problem:
                    node = {"status": "refused", "reason": f"receipt rejected: {problem}"}
                else:
                    receipt_sha256 = identity(receipt)
                    store.evidence[receipt_sha256] = copy.deepcopy(receipt)
                    receipts.append(_portable(receipt))
                    if receipt["verdict"] == "refused":
                        node = {"status": "refused", "reason": receipt["reason"]}
                    elif receipt["verdict"] != "verified":
                        node = {"status": "held", "reason": receipt.get("reason") or "unresolved"}
                    else:
                        pathway, hold = pathway_record(request, receipt, receipt_sha256)
                        if pathway is None:
                            node = {"status": "held", "reason": hold}
                        else:
                            pathway_id = store.add_pathway(pathway)
                            node = {"status": "checked"}
            outcomes.append({"op": op, "node": node, "pathway": pathway_id,
                             "steps": _step_count(case, op)})
            if op not in digests:
                digests[op] = identity(request) if request is not None else None
        raw[case_id] = outcomes
        details[case_id] = {"requests": digests, "moves": 0, "verifier_calls": calls,
                            "receipts": receipts}
    return _answers(store, cases, raw), store, details

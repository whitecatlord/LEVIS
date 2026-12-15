"""Load only the pinned LAB archive supplied by the prototype.

Request types:
  (default) geometry + custody — the 0.4 behaviour (see geometry() and custody()).
  "witness"  W1: compute the LAB reference for a claimed quarter-turn on given
             witness points (in the stated frame, with the LAB's own y-down
             conjugation), compare with the S4 rows the prototype sent, and
             return an authenticated receipt.
  "w2_witness"  W2 (0.6, Phase 3): apply the pathway's primitives one at a time
             with the LAB's geometry.transform_point to every witness, and the
             target the same way; compare with the S4 rows; return one
             authenticated receipt that binds the full primitive list.

Modes:
  one-shot  python reference_bridge.py <lab>          one JSON request on stdin
  serve     python reference_bridge.py <lab> --serve  first line: session key
            (hex); the bridge answers {"ready": BRIDGE_VERSION} once the LAB is
            imported and the key is read (0.6, F-P1); then one JSON request per
            line, one JSON answer per line.

The bridge reads some LAB internals (_state, _scene_json, _authority_json)
because the frozen LAB has no public accessors for them.
"""
from dataclasses import asdict
import hashlib
import hmac
import json
from pathlib import Path
import sys

BRIDGE_VERSION = "levis-bridge-0.6.0-phase3"
MAX_MESSAGE = 4 * 1024 * 1024
LAB_FRAMES = {"y-up": "x-right, y-up, declared origin",
              "y-down": "x-right, y-down, declared origin"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def geometry(request, lab):
    Skeleton, demo_scene, RotationContract = lab["Skeleton"], lab["demo_scene"], lab["RotationContract"]
    scene = demo_scene()
    app = Skeleton(scene)
    scope = ("direction", "x", "y")
    tower = app.handoff(scope)
    if tower.governance.outcome is not lab["Outcome"].VERIFIED:
        return {"outcome": tower.governance.outcome.value}
    lessons = app.rotation_lessons(tower, "coordinates")
    oracle = [list(item.branch) for item in lessons]
    contract = scene.rotation_contracts["coordinates"]
    computed, in_scope, agree = [], True, True
    for operation in request.get("operations", []):
        point, label = tuple(operation["point"]), operation["direction"]
        if point != tuple(contract.point) or label not in contract.turns:
            in_scope = False
            continue
        single = RotationContract(point=point, origin=contract.origin, frame=contract.frame,
                                  roles=contract.roles, turns={label: contract.turns[label]})
        rows = single.rows()
        agree = agree and set(rows) == single.reference_rows()
        computed.extend(list(row) for row in rows)
    assessments = [app.assess_proposal(lab["LearnerProposal"](roles=scope, values=tuple(row))).status
                   for row in request.get("proposals", [])]
    return {
        "outcome": tower.governance.outcome.value, "oracle_rows": oracle,
        "computed_rows": computed, "in_scope": in_scope, "implementations_agree": agree,
        "contract": {"point": list(contract.point), "origin": list(contract.origin),
                     "frame": contract.frame},
        "reference_language": app.render(tower, lab["default_plan"](tower)),
        "assessments": assessments, "authority_effect": "NONE",
    }


def custody(request, lab):
    Skeleton, Scene = lab["Skeleton"], lab["Scene"]
    VerificationAuthority, Observation, Handoff = (lab["VerificationAuthority"], lab["Observation"],
                                                   lab["Handoff"])
    snapshot = request.get("snapshot")
    if snapshot is None:
        session = Skeleton(lab["demo_scene"]())
    else:
        session = Skeleton(Scene.model_validate_json(snapshot["scene_json"]),
                           authority=VerificationAuthority.model_validate_json(
                               snapshot["authority_json"]),
                           _generation=snapshot["generation"])
    start = session.generation
    results = []
    for item in request.get("clarifications", []):
        text = item["text"]
        observation = Observation(id=item["id"], source_group_id="unattested-intake",
                                  artifact="prototype intake", span=(0, len(text)),
                                  text=text, frame=None)
        try:
            current = Scene.model_validate_json(session._scene_json)
            plane = next(p for p in current.planes if p.id == "clarification").model_copy(update={
                "rows": tuple((turned,) for turned in item["turned"]),
                "evidence_ids": (observation.id,),
                "source_group_id": observation.source_group_id})
            receipt = session.issue_clarification(plane, observation)
            session = session.revised(plane, (observation,),
                                      expected_generation=session.generation, receipt=receipt)
            results.append({"id": item["id"], "accepted": True, "generation": session.generation})
        except (ValueError, StopIteration) as error:
            results.append({"id": item["id"], "accepted": False, "error": str(error)[:200]})
    scope = tuple(request["scope"])
    tower = session.handoff(scope)
    packet = Handoff.model_validate_json(tower.packet_json)
    work = asdict(tower.work)
    opened = set(work["opened"])
    spheres, seen = [], set()
    for roles, relations in session._state.components.values():
        key = (tuple(sorted(roles)), tuple(sorted(relations)))
        if key in seen:
            continue
        seen.add(key)
        spheres.append({"roles": list(key[0]), "relations": list(key[1]),
                        "opened": bool(opened & set(relations))})
    authority = VerificationAuthority.model_validate_json(session._authority_json)
    head = authority.clarification_heads.get("clarification")
    return {
        "status": "ok", "start_generation": start, "generation": session.generation,
        "clarifications": results, "clarification_head": head,
        "head_text": next((obs.text for obs in Scene.model_validate_json(session._scene_json)
                           .observations if obs.id == head), None),
        "joint": {
            "status": tower.status, "outcome": tower.governance.outcome.value,
            "scope": list(scope),
            "rows": [[reading.roles[k] for k in scope] for reading in packet.readings
                     if reading.predicate == "joint result"],
            "candidate_set_complete": packet.candidate_set_complete,
            "work": work, "spheres": spheres,
            "links": [[link.source, link.target, link.kind] for link in packet.links],
        },
        "scene_json": session._scene_json, "authority_json": session._authority_json,
    }


def witness(request, lab, key):
    """W1 receipt: LAB reference rows for the claimed quarter turn versus the S4 rows."""
    RotationContract = lab["RotationContract"]
    claim = request["claim"]
    frame = request["frame"]
    body = {"request_sha256": request["request_sha256"], "claim": claim, "frame": frame,
            "points": request["points"], "s4_rows": request["s4_rows"],
            "nonce": request.get("nonce"), "bridge_version": BRIDGE_VERSION}
    if claim.get("op") != "rot" or claim.get("k") not in (1, -1) or frame not in LAB_FRAMES:
        body.update({"verdict": "unresolved", "reason": "no LAB reference for this claim",
                     "reference_rows": []})
    else:
        # The LAB's named turns are visual. A coordinate-rule turn k reads as visual k in y-up
        # and as visual -k in y-down (the declared 0.2 convention).
        visual = claim["k"] if frame == "y-up" else -claim["k"]
        label = "ccw" if visual == 1 else "cw"
        reference, agree = [], True
        for point in request["points"]:
            contract = RotationContract(point=tuple(point), origin=(0, 0), frame=LAB_FRAMES[frame],
                                        roles=("direction", "x", "y"), turns={label: visual})
            (row,) = contract.rows()
            agree = agree and {row} == contract.reference_rows()
            reference.append([int(row[1]), int(row[2])])
        if not agree:
            body.update({"verdict": "unresolved", "reason": "LAB implementations disagree",
                         "reference_rows": reference})
        else:
            match = [list(map(int, r)) for r in request["s4_rows"]] == reference
            body.update({"verdict": "verified" if match else "refused",
                         "reason": None if match else "S4 rows differ from the LAB reference",
                         "reference_rows": reference})
    body["reference_sha256"] = request.get("reference_sha256")
    body["mac"] = hmac.new(key, canonical(body), hashlib.sha256).hexdigest() if key else None
    return body


# W2 spec section 2: Cartesian primitive -> the LAB's historical row-major D4 name.
LAB_D4 = {("rot", 1): "r270", ("rot", -1): "r90", ("reflect", "x"): "fv",
          ("reflect", "y"): "fh", ("reflect", "diag"): "atr", ("reflect", "antidiag"): "tr"}


def _lab_step(point, step, geometry):
    """One primitive, applied by the LAB. A translation is not a D4 element, so it is applied
    as two LAB reflections per axis: fh about x=0 then about x=dx/2 moves x by dx (exact in
    binary floating point for integers within the bound); likewise fv for y."""
    if step["op"] == "translate":
        point = geometry.transform_point(point, "fh", origin=(0, 0))
        point = geometry.transform_point(point, "fh", origin=(step["dx"] / 2, 0))
        point = geometry.transform_point(point, "fv", origin=(0, 0))
        return geometry.transform_point(point, "fv", origin=(0, step["dy"] / 2))
    return geometry.transform_point(point, LAB_D4[(step["op"], step.get("k", step.get("axis")))])


def _lab_rows(steps, frame, points, geometry):
    """Canonical witness -> written coordinates -> LAB primitives in order -> canonical."""
    rows = []
    for x, y in points:
        point = (x, y) if frame == "y-up" else (x, -y)
        for step in steps:
            point = _lab_step(point, step, geometry)
        u, v = point
        if u != int(u) or v != int(v):
            raise ValueError("LAB produced a non-integer coordinate")
        rows.append([int(u), int(v) if frame == "y-up" else -int(v)])
    return rows


def w2_witness(request, lab, key):
    """W2 receipt. One receipt per pathway: it names the full primitive list, the frame, the
    witnesses, the S4 rows, the LAB rows for the pathway and the LAB rows for the target."""
    geometry = lab["lab_geometry"]
    steps, target, frame = request["steps"], request["target"], request["frame"]
    body = {"request_sha256": request["request_sha256"], "type": "w2_witness", "steps": steps,
            "target": target, "frame": frame, "points": request["points"],
            "s4_rows": request["s4_rows"], "nonce": request.get("nonce"),
            "bridge_version": BRIDGE_VERSION}
    known = all(s.get("op") == "translate" or
                (s.get("op"), s.get("k", s.get("axis"))) in LAB_D4 for s in steps + target)
    if frame not in LAB_FRAMES or not known:
        body.update({"verdict": "unresolved", "reason": "no LAB reference for this term",
                     "reference_rows": [], "target_rows": []})
    else:
        used = sorted({LAB_D4[(s["op"], s.get("k", s.get("axis")))] for s in steps + target
                       if s["op"] != "translate"} | ({"fh", "fv"} if any(
                           s["op"] == "translate" for s in steps + target) else set()))
        # The LAB's own consistency check between its grid and point definitions.
        agree = all(geometry.grid_point_agreement(name) for name in used)
        reference = _lab_rows(steps, frame, request["points"], geometry)
        # The target is compared in canonical y-up (owner decision D4 / builder reading R2).
        target_rows = _lab_rows(target, "y-up", request["points"], geometry)
        if not agree:
            body.update({"verdict": "unresolved", "reason": "LAB implementations disagree",
                         "reference_rows": reference, "target_rows": target_rows})
        else:
            match = [list(map(int, r)) for r in request["s4_rows"]] == reference
            body.update({"verdict": "verified" if match else "refused",
                         "reason": None if match else "S4 rows differ from the LAB reference",
                         "reference_rows": reference, "target_rows": target_rows})
    body["reference_sha256"] = request.get("reference_sha256")
    body["mac"] = hmac.new(key, canonical(body), hashlib.sha256).hexdigest() if key else None
    return body


def answer(request, lab, key):
    if request.get("type") == "witness":
        return witness(request, lab, key)
    if request.get("type") == "w2_witness":
        return w2_witness(request, lab, key)
    response = geometry(request, lab)
    if request.get("custody", True):
        try:
            response["custody"] = custody(request, lab)
        except (ValueError, KeyError, TypeError) as error:
            response["custody"] = {"status": "blocked", "error": str(error)[:200]}
    return response


def load(path):
    sys.path.insert(0, str(Path(path).resolve()))
    import geometry as lab_geometry  # W2 (0.6): transform_point, grid_point_agreement
    from education import RotationContract
    from governance import Outcome
    from lab import Handoff, Observation
    from skeleton import (LearnerProposal, Scene, Skeleton, VerificationAuthority,
                          default_plan, demo_scene)
    return {"lab_geometry": lab_geometry,
            "RotationContract": RotationContract, "Outcome": Outcome, "Handoff": Handoff,
            "Observation": Observation, "LearnerProposal": LearnerProposal, "Scene": Scene,
            "Skeleton": Skeleton, "VerificationAuthority": VerificationAuthority,
            "default_plan": default_plan, "demo_scene": demo_scene}


def main():
    lab = load(sys.argv[1])
    if "--serve" in sys.argv[2:]:
        key = bytes.fromhex(sys.stdin.readline().strip())
        # 0.6 (F-P1): ready only now, after the LAB imports (load() above) and the session key.
        sys.stdout.write(json.dumps({"ready": BRIDGE_VERSION}) + "\n")
        sys.stdout.flush()
        for line in sys.stdin:
            if not line.strip():
                continue
            request_id = None
            try:
                if len(line) > MAX_MESSAGE:
                    raise ValueError("request exceeds the message bound")
                request = json.loads(line)
                request_id = request.pop("request_id", None)
                result = answer(request, lab, key)
            except Exception as error:  # report, never crash the session silently
                result = {"error": type(error).__name__, "detail": str(error)[:200]}
            # Transport field, added after any receipt MAC was computed.
            result["request_id"] = request_id
            sys.stdout.write(json.dumps(result) + "\n")
            sys.stdout.flush()
        return
    print(json.dumps(answer(json.load(sys.stdin), lab, None)))


if __name__ == "__main__":
    main()

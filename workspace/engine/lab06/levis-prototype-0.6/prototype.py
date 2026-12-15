"""Outside-in LEVIS Prototype 0.4 for authored quarter-turn inputs.

Two layers:
  admitted  - the center. Comes only from LAB custody (S2) and the LAB's joint
              query (S3) over (turned, direction, x, y). New evidence enters only
              through the LAB's trusted clarification route.
  captured  - math, code and language inputs. Kept verbatim with provenance,
              checked against the pinned LAB geometry, compared with the admitted
              center, and never admitted, narrowed into it or stored as verified.
"""
from argparse import ArgumentParser
import ast
import base64
import binascii
from dataclasses import asdict, dataclass
import difflib
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import perf_counter_ns
import zipfile
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


VERSION = "0.6.0-phase4"
# 0.6 (F-P1): the warm worker announces this version on its ready line.
BRIDGE_VERSION = "levis-bridge-0.6.0-phase3"
HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "LEVIS-Frozen-LAB-Reference.zip"
REFERENCE_SHA = "81e058046d7108665022c005f33f271bd7d0df9b587033fd6be98f6dfe75df04"
# Shell IDs follow the 2026-12-11 architectural skeleton (S0-S7).
SHELLS = ("S0 observation", "S1 receiver", "S2 custody", "S3 association", "S4 code",
          "S5 mathematics", "S6 reconciliation", "S7 center")
S0, S1, S2, S3, S4, S5, S6, S7 = range(8)
MOTION = ("turned", "direction", "x", "y")
FIXTURE_POINT = (1, 2)
LABELS = {-1: "cw", 1: "ccw"}
TURNS = {label: k for k, label in LABELS.items()}
LANGUAGE = {
    "rotate it 90 degrees": (-1, 1),
    "rotate it clockwise 90 degrees": (-1,),
    "rotate it counterclockwise 90 degrees": (1,),
}
# The LAB's three trusted clarification phrases and the cubes each one selects
# (the prototype's own reading; the LAB's issuer checks it independently).
CLARIFICATIONS = {
    "Rotate red": ("red-cube",),
    "Rotate blue": ("blue-cube",),
    "Withdraw clarification": ("red-cube", "blue-cube"),
}
ALL_CUBES = ("red-cube", "blue-cube")
# Authored fixture fact from the anchored scene text "Red CW, or blue CCW only".
BINDING = {"red-cube": "cw", "blue-cube": "ccw"}
CAPTURED_KINDS = {"language", "math", "code"}
# How each notation's turn number is read (declared convention, 0.2):
#   "coordinate" - the number turns the written coordinates with the standard
#                  matrix (x, y) -> (-y, x) per +1. In a y-down frame that motion
#                  appears clockwise on screen, so the canonical turn changes sign.
#   "screen"     - the words name the motion as seen; frame does not change them.
#                  This matches the frozen LAB, whose named turns cw/ccw are visual.
TURN_RULE = {"math": "coordinate", "code": "coordinate", "language": "screen"}
SNAPSHOT_FORMAT = "levis.policy-snapshot.v1"
MAX_MESSAGE = 4 * 1024 * 1024  # warm-worker message bound, both directions


@dataclass(frozen=True)
class Observation:
    id: str
    kind: str
    raw: str
    frame: str = "y-up"


@dataclass(frozen=True)
class Candidate:
    direction: str
    x: int
    y: int


@dataclass(frozen=True)
class Pair:
    turned: str
    direction: str
    x: int
    y: int


class ArchiveMismatch(Exception):
    """The reference archive is not the pinned frozen LAB."""


class WitnessDisagreement(Exception):
    """The frozen LAB answered, but its witness does not support the branches."""


class SnapshotRefused(Exception):
    """A stored policy snapshot failed signature, chain or head checks."""


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def identity(value):
    return sha256(encoded(value)).hexdigest()


def text_sha(text):
    return sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------- signing ----

def _canonical_record(record):
    return json.dumps({"format": SNAPSHOT_FORMAT, "record": record}, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def sign_record(record, private_key):
    return base64.b64encode(private_key.sign(_canonical_record(record))).decode("ascii")


def verify_record(record, signature, public_key):
    try:
        public_key.verify(base64.b64decode(signature, validate=True), _canonical_record(record))
    except (InvalidSignature, ValueError, TypeError, binascii.Error):
        return False
    return True


class SnapshotStore:
    """Signed, hash-chained policy snapshots with a separately held trusted head.

    The signing key is a per-instance TEST key: this demonstrates tamper, replay
    and rollback detection, not operator authority. The trusted head
    (generation, record digest) is kept apart from the records and stands in for
    a trusted monotonic counter; it is what defeats truncation and replay.
    """

    def __init__(self):
        self._key = Ed25519PrivateKey.generate()
        self.trusted_key = self._key.public_key()
        self.records = []
        self._head = None

    def head(self):
        if self._head is None:
            if self.records:
                raise SnapshotRefused("snapshot present without a trusted head")
            return None
        if not self.records:
            raise SnapshotRefused("snapshot missing: possible rollback")
        entry = self.records[-1]
        record = entry["record"]
        if not verify_record(record, entry["signature"], self.trusted_key):
            raise SnapshotRefused("snapshot signature invalid")
        digest = identity(record)
        if digest != entry["record_sha256"]:
            raise SnapshotRefused("snapshot digest mismatch")
        if (record["generation"], digest) != self._head:
            raise SnapshotRefused("snapshot is not the trusted head: possible rollback or replay")
        for earlier, later in zip(self.records, self.records[1:]):
            if (later["record"]["prev_record_sha256"] != earlier["record_sha256"]
                    or later["record"]["generation"] <= earlier["record"]["generation"]):
                raise SnapshotRefused("snapshot chain broken")
        if (text_sha(record["scene_json"]) != record["scene_sha256"]
                or text_sha(record["authority_json"]) != record["authority_sha256"]):
            raise SnapshotRefused("snapshot content does not match its digests")
        return record

    def seal(self, *, scene_json, authority_json, generation, history):
        record = {"generation": generation,
                  "prev_record_sha256": self._head[1] if self._head else None,
                  "scene_sha256": text_sha(scene_json), "authority_sha256": text_sha(authority_json),
                  "scene_json": scene_json, "authority_json": authority_json,
                  "history": history}
        digest = identity(record)
        self.records.append({"record": record, "record_sha256": digest,
                             "signature": sign_record(record, self._key)})
        self._head = (generation, digest)
        return {"generation": generation, "record_sha256": digest,
                "prev_record_sha256": record["prev_record_sha256"], "signer": "per-instance test key"}


# --------------------------------------------------------------- geometry ----

def to_canonical(point, frame):
    return (point[0], point[1] if frame == "y-up" else -point[1])


def canonical_turns(kind, frame, turns):
    """Inward conversion of turn numbers into canonical y-up, counterclockwise-positive."""
    if TURN_RULE[kind] == "coordinate" and frame == "y-down":
        return tuple(-k for k in turns)
    return tuple(turns)


def matrix_turn(point, k):
    x, y = point
    for _ in range(k % 4):
        x, y = -y, x
    return (x, y)


def admitted_points(source):
    """Outward path: turn the point in the source's own frame, then convert only the result.

    This deliberately avoids canonical_turns, so it is a second route to the same
    answer (rotate-then-convert instead of convert-then-rotate).
    """
    points = set()
    for k in source["turns"]:
        written = k
        if TURN_RULE[source["kind"]] == "screen" and source["frame"] == "y-down":
            written = -k  # an on-screen counterclockwise turn of y-down numbers
        points.add(to_canonical(matrix_turn(tuple(source["point"]), written), source["frame"]))
    return points


# ---------------------------------------------------------------- intake ----

def parse(observation):
    raw = observation.raw
    text = raw.strip()
    if len(text) > 256:
        return None
    if observation.kind == "clarification":
        # Custody needs the exact trusted phrase; nothing is normalised.
        turned = CLARIFICATIONS.get(raw)
        return {"turned": list(turned)} if turned else None
    if observation.kind == "language":
        turns = LANGUAGE.get(text.casefold().removesuffix("."))
        point = (FIXTURE_POINT[0], FIXTURE_POINT[1] if observation.frame == "y-up"
                 else -FIXTURE_POINT[1])  # "it" is bound to the fixture by authorship
        return (point, turns) if turns else None
    if observation.kind == "math":
        match = re.fullmatch(r"R\(([+-]?\d{1,6})\)\(\s*(-?\d{1,6})\s*,\s*(-?\d{1,6})\s*\)", text)
        if match:
            k, x, y = map(int, match.groups())
            if k not in LABELS:
                # 0.5: well-formed mathematics outside the quarter-turn contract.
                return {"outside_contract": {"point": [x, y], "k": k}}
            return (x, y), (k,)
    if observation.kind == "code":
        try:
            expression = ast.parse(text, mode="eval").body
            if (isinstance(expression, ast.Call) and isinstance(expression.func, ast.Name)
                    and expression.func.id == "rotate" and len(expression.args) == 2
                    and not expression.keywords):
                p, k = map(ast.literal_eval, expression.args)
                if (isinstance(p, tuple) and len(p) == 2 and all(type(v) is int for v in p)
                        and type(k) is int):
                    if k not in LABELS:
                        return {"outside_contract": {"point": list(p), "k": k}}
                    return p, (k,)
        except (SyntaxError, ValueError, TypeError, RecursionError):
            return None
    return None


def _code_outline(text):
    """Describe a code-shaped string's syntax tree without evaluating any part of it."""
    try:
        tree = ast.parse(text, mode="eval").body
    except SyntaxError as error:
        return {"syntax_error": {"line": error.lineno, "column": error.offset}}
    except (ValueError, RecursionError, MemoryError):
        return {"unparseable": True}
    outline = {"node": type(tree).__name__}
    if isinstance(tree, ast.Call):
        outline["call"] = tree.func.id if isinstance(tree.func, ast.Name) else type(tree.func).__name__
        outline["arguments"] = [type(arg).__name__ for arg in tree.args]
        outline["keywords"] = [keyword.arg for keyword in tree.keywords]
        outline["nested_calls"] = sorted({
            node.func.id if isinstance(node.func, ast.Name) else type(node.func).__name__
            for node in ast.walk(tree) if isinstance(node, ast.Call) and node is not tree})
    return outline


def _relation(possible, surviving):
    if possible is None:
        return "unknown"
    if not surviving:
        return "no surviving candidates"
    possible, surviving = set(possible), set(surviving)
    if possible == surviving:
        return "same"
    if possible < surviving:
        return "narrower"
    if not possible & surviving:
        return "conflicting"
    return "overlapping"


def inspect_source(item, position, shell, reason, *, extra, seen, surviving):
    """Study an isolated source. The record is data: it never changes admission."""
    raw = item["raw"]
    detail, possible = {}, None
    if reason == "duplicate_identity":
        copies = [other for other in seen if other["id"] == item["id"]]
        detail = {"copies": len(copies),
                  "identical_content": all(other == copies[0] for other in copies)}
    elif reason == "invalid_frame":
        allowed = ["none"] if item["kind"] == "clarification" else ["y-up", "y-down"]
        detail = {"declared_frame": str(item["frame"])[:40], "allowed": allowed}
    elif reason == "point_outside_fixture":
        detail = {"parsed_point": list(extra["point"]), "canonical_point": list(extra["canonical_point"]),
                  "fixture_point": list(FIXTURE_POINT)}
        possible = sorted(LABELS[k] for k in extra["canonical_turns"] if k in LABELS)
    elif reason == "custody_rejected":
        detail = {"lab_error": extra["error"]}
        possible = sorted(extra["turned"])
    elif reason == "outside_contract":
        detail = {"k": extra["k"], "point": list(extra["point"]),
                  "contract": "quarter turns: k = +1 or -1"}
    elif reason == "unsupported_expression":
        text = raw.strip()
        if len(text) > 256:
            detail = {"oversized": True, "limit": 256}
        elif item["kind"] == "clarification":
            nearest = difflib.get_close_matches(raw, list(CLARIFICATIONS), n=1, cutoff=0.8)
            detail = {"trusted_phrases": len(CLARIFICATIONS),
                      "nearest_phrase": nearest[0] if nearest else None}
            if nearest:
                possible = sorted(CLARIFICATIONS[nearest[0]])
        elif item["kind"] == "language":
            nearest = difflib.get_close_matches(text.casefold().removesuffix("."), list(LANGUAGE),
                                                n=1, cutoff=0.8)
            detail = {"known_phrases": len(LANGUAGE), "nearest_phrase": nearest[0] if nearest else None}
            if nearest:
                possible = sorted(LABELS[k] for k in LANGUAGE[nearest[0]])
        elif item["kind"] == "code":
            detail = {"outline": _code_outline(text)}
        elif item["kind"] == "math":
            turn = re.match(r"\s*R\(([+-]?\d+)\)", text)
            detail = {"expected": "R(k)(x,y) with k = +1 or -1",
                      "turn_found": turn.group(1) if turn else None}
        else:
            detail = {"unknown_kind": str(item["kind"])[:40]}
    return {"source": item["id"], "position": position, "kind": item["kind"],
            "layer": "custody" if item["kind"] == "clarification" else "captured",
            "stopped_at": SHELLS[shell], "reason": reason, "detail": detail,
            "possible": possible, "relation": _relation(possible, surviving),
            "raw_sha256": text_sha(raw), "raw_length": len(raw),
            "executed": False, "authority_effect": "NONE"}


# ---------------------------------------------------------------- reference ----

def check_witness(witness, directions, proposals):
    """Return integer rows the LAB computed for captured operations, or raise."""
    if witness["outcome"] != "verified":
        raise WitnessDisagreement("reference outcome is not verified")
    if witness["in_scope"] is not True:
        raise WitnessDisagreement("operation is outside the LAB rotation contract")
    if witness["implementations_agree"] is not True:
        raise WitnessDisagreement("the LAB's two rotation implementations disagree")
    computed = [tuple(row) for row in witness["computed_rows"]]
    oracle = {tuple(row) for row in witness["oracle_rows"]}
    if [row[0] for row in computed] != list(directions):
        raise WitnessDisagreement("computed rows do not match the submitted directions")
    if not set(computed) <= oracle:
        raise WitnessDisagreement("computed rows fall outside the governed scene")
    assessments = witness["assessments"]
    if (not isinstance(assessments, list) or len(assessments) != len(proposals)
            or any(status not in ("supported", "viable", "refuted", "unresolved")
                   for status in assessments)):
        raise WitnessDisagreement("invalid proposal feedback")
    try:
        return [[label, int(x), int(y)] for label, x, y in computed]
    except ValueError as error:
        raise WitnessDisagreement("non-integer coordinates") from error


def check_custody(custody):
    """Validate the custody part of the witness; return it with integer rows."""
    if not isinstance(custody, dict) or custody.get("status") != "ok":
        error = custody.get("error", "no custody answer") if isinstance(custody, dict) else "missing"
        raise WitnessDisagreement(f"custody unavailable: {error}")
    joint = custody["joint"]
    if joint["outcome"] != "verified" or tuple(joint["scope"]) != MOTION:
        raise WitnessDisagreement("custody query was not verified over the motion scope")
    try:
        rows = [[turned, direction, int(x), int(y)] for turned, direction, x, y in joint["rows"]]
    except (ValueError, TypeError) as error:
        raise WitnessDisagreement("custody rows are malformed") from error
    return rows


def _digest_large(witness):
    view = json.loads(json.dumps(witness))
    custody = view.get("custody")
    if isinstance(custody, dict):
        for key in ("scene_json", "authority_json"):
            if key in custody:
                text = custody.pop(key)
                custody[key.replace("_json", "_sha256")] = text_sha(text)
    return view


class FrozenVerifier:
    def __init__(self, path=REFERENCE):
        self.path = Path(path)

    def __call__(self, request):
        data = self.path.read_bytes()
        if sha256(data).hexdigest() != REFERENCE_SHA:
            raise ArchiveMismatch(self.path.name)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        with TemporaryDirectory(prefix="levis-frozen-run-") as directory:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                # This archive is verified against the fixed digest before extraction.
                archive.extractall(directory)
            lab = Path(directory) / "LEVIS-Frozen-LAB-Reference" / "levis-relational-lab"
            proc = subprocess.run(
                [sys.executable, str(HERE / "reference_bridge.py"), str(lab)],
                input=json.dumps(request), text=True, capture_output=True,
                env=env, check=True, timeout=20,
            )
        return json.loads(proc.stdout)


class WarmVerifier:
    """One verified LAB worker per session (W1 infrastructure).

    The archive is checked against its pinned digest and extracted once; one bridge
    process then serves JSON-line requests, so repeated checks do not pay for start-up.
    A per-session key is sent only to that worker at start-up and authenticates W1
    receipts. Same isolation as FrozenVerifier: separate process, PYTHONPATH removed.
    """

    def __init__(self, path=REFERENCE, *, timeout=20, startup_timeout=120):
        data = Path(path).read_bytes()
        if sha256(data).hexdigest() != REFERENCE_SHA:
            raise ArchiveMismatch(Path(path).name)
        self.key = os.urandom(32)
        self.timeout = timeout
        self.startup_timeout = startup_timeout
        self.startup_seconds = None
        self.calls = 0
        self._next_id = 0
        self._broken = None
        self._closed = False
        self._dir = TemporaryDirectory(prefix="levis-warm-")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # This archive is verified against the fixed digest before extraction.
            archive.extractall(self._dir.name)
        lab = Path(self._dir.name) / "LEVIS-Frozen-LAB-Reference" / "levis-relational-lab"
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        started = perf_counter_ns()
        self._proc = subprocess.Popen(
            [sys.executable, str(HERE / "reference_bridge.py"), str(lab), "--serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, env=env, bufsize=1)
        self._lines = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()
        try:
            self._proc.stdin.write(self.key.hex() + "\n")
            self._proc.stdin.flush()
        except OSError:
            self._fail("could not be written to during start-up")
        self._await_ready(started)

    def _await_ready(self, started):
        """0.6 (F-P1). The worker announces itself only after it has imported the LAB and read
        the session key. Start-up has its own deadline; request deadlines then cover requests
        only. Any failure here is fail-closed, exactly like a failed request.

        0.6 Phase 2 revision 2 (Codex, Windows, 14 December): the start-up deadline is a budget
        for ALL of start-up, counted from before the process is launched. The ready wait gets
        only what launch and key hand-over left over, so a session whose ready line did not
        arrive within the total budget is refused, never accepted late. A launch call that
        blocks cannot be interrupted mid-call; such a session is refused afterwards."""
        remaining = self.startup_timeout - (perf_counter_ns() - started) / 1e9
        if remaining <= 0:
            self._fail("did not become ready within the start-up deadline (launch used it up)")
        try:
            line = self._lines.get(timeout=remaining)
        except queue.Empty:
            self._fail("did not become ready within the start-up deadline")
        if line is None:
            self._fail("exited before it was ready")
        try:
            ready = json.loads(line)
        except ValueError:
            ready = None
        if ready != {"ready": BRIDGE_VERSION}:
            self._fail("sent an unexpected start-up line")
        self.startup_seconds = (perf_counter_ns() - started) / 1e9

    def _pump(self):
        for line in self._proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _fail(self, reason):
        # Fail closed: after any transport failure this session is over. A new session gets a
        # new key, so receipts from this one can never be reconciled there.
        self._broken = reason
        self.close()
        raise OSError(f"LAB worker {reason}; start a new verifier session")

    def __call__(self, request):
        if self._broken:
            raise OSError(f"LAB worker closed after: {self._broken}")
        if self._proc.poll() is not None:
            self._fail("is not running")
        request_id = self._next_id
        self._next_id += 1
        line = json.dumps({**request, "request_id": request_id})
        if len(line) > MAX_MESSAGE:
            raise ValueError("request exceeds the worker message bound")
        try:
            self._proc.stdin.write(line + "\n")
            self._proc.stdin.flush()
        except OSError:
            self._fail("could not be written to")
        try:
            reply = self._lines.get(timeout=self.timeout)
        except queue.Empty:
            self._fail("timed out")
        if reply is None:
            self._fail("exited")
        if len(reply) > MAX_MESSAGE:
            self._fail("sent an oversized reply")
        try:
            result = json.loads(reply)
        except ValueError:
            self._fail("sent malformed JSON")
        if result.pop("request_id", None) != request_id:
            self._fail("answered a different request id")
        self.calls += 1
        if set(result) == {"error", "detail"}:
            raise OSError(f"LAB worker error: {result['error']}")
        return result

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._proc.poll() is None:
            self._proc.kill()
            self._proc.wait()
        for stream in (self._proc.stdin, self._proc.stdout):
            try:
                stream.close()
            except OSError:
                pass
        self._dir.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# ---------------------------------------------------------------- prototype ----

class Prototype:
    def __init__(self, *, verifier=None):
        self._verifier = verifier or FrozenVerifier()
        self._memory = {}
        self.snapshots = SnapshotStore()
        self.capture_log = []

    def _capture(self, seen):
        added = []
        for position, item in enumerate(seen):
            entry = {"seq": len(self.capture_log), "position": position, "id": item["id"],
                     "kind": item["kind"], "frame": item["frame"], "raw": item["raw"],
                     "raw_sha256": text_sha(item["raw"]), "admitted": False,
                     "prev_entry_sha256": (self.capture_log[-1]["entry_sha256"]
                                           if self.capture_log else None)}
            entry["entry_sha256"] = identity(entry)
            self.capture_log.append(entry)
            added.append(entry)
        return added

    def run(self, observations, *, reopen=(), adapter=None):
        outer = [asdict(item) for item in observations]
        trace = []

        def move(rule, shell, inputs, reason, action):
            start = perf_counter_ns()
            before = json.loads(encoded(inputs))
            outputs = json.loads(encoded(action()))
            trace.append({
                "rule": rule, "shell": SHELLS[shell], "input": before, "output": outputs,
                "reason": reason, "elapsed_ns": perf_counter_ns() - start,
                "input_bytes": len(encoded(before)), "output_bytes": len(encoded(outputs)),
            })
            return outputs

        # ---- S0: retain and capture -------------------------------------------
        seen = move("orbit", S0, outer, "Retain every received observation and its identity.",
                    lambda: outer)
        if not seen and reopen:
            seen = move("ascend", S0, [asdict(item) for item in reopen],
                        "Reopen supplied evidence because the initial observation scope was empty.",
                        lambda: [asdict(item) for item in reopen])
        move("capture", S0, [item["id"] for item in seen],
             "Keep every input verbatim with provenance; capture is not admission.",
             lambda: self._capture(seen))

        captured_ctx, healthy_captured, custody_queue = [], [], []
        isolated = {"custody": [], "captured": []}
        quarantine = []

        def isolate(item, position, shell, reason, extra=None):
            # Operator decision 2026-12-11: a malformed source is set aside where it broke,
            # and only the layer it was headed for is held.
            entry = {"source": item["id"], "position": position, "shell": SHELLS[shell],
                     "reason": reason}
            move("isolate", shell, item,
                 "Set the malformed source aside before it can influence inner shells.",
                 lambda: entry)
            isolated["custody" if item["kind"] == "clarification" else "captured"].append(entry)
            quarantine.append((item, position, shell, reason, extra))

        identity_counts = {}
        for item in seen:
            identity_counts[item["id"]] = identity_counts.get(item["id"], 0) + 1
        for position, item in enumerate(seen):
            source = Observation(**item)
            count = identity_counts[source.id]
            frame_ok = (source.frame == "none" if source.kind == "clarification"
                        else source.frame in {"y-up", "y-down"})
            context = move("orbit", S0, item, "Check identity, notation kind and declared frame.",
                           lambda: {"id": source.id,
                                    "usable": bool(source.id) and frame_ok and count == 1})
            if not context["usable"]:
                reason = ("missing_identity" if not source.id else "duplicate_identity"
                          if count > 1 else "invalid_frame")
                isolate(item, position, S0, reason)
                continue
            typed = move("descend", S1, item, "Interpret the bounded syntax without executing input code.",
                         lambda: {"id": source.id, "operation": parse(source)})
            if typed["operation"] is None:
                isolate(item, position, S1, "unsupported_expression")
                continue
            if isinstance(typed["operation"], dict) and "outside_contract" in typed["operation"]:
                isolate(item, position, S1, "outside_contract", typed["operation"]["outside_contract"])
                continue
            if source.kind == "clarification":
                custody_queue.append({"item": item, "position": position,
                                      "turned": typed["operation"]["turned"]})
                continue
            point, turns = typed["operation"]
            normalized = move(
                "rotate", S5,
                {"point": point, "turns": turns, "frame": source.frame, "kind": source.kind},
                "Carry source axes; convert the point and, by the notation's turn rule, the turn.",
                lambda: {"point": to_canonical(point, source.frame),
                         "turns": canonical_turns(source.kind, source.frame, turns),
                         "original_frame": source.frame, "turn_rule": TURN_RULE[source.kind]})
            if normalized["point"] != list(FIXTURE_POINT):
                isolate(item, position, S5, "point_outside_fixture",
                        {"point": point, "canonical_point": normalized["point"],
                         "canonical_turns": normalized["turns"]})
                continue
            healthy_captured.append(item)
            captured_ctx.append({"id": source.id, "kind": source.kind, "frame": source.frame,
                                 "point": list(point), "turns": list(turns),
                                 "canonical_turns": normalized["turns"]})

        # ---- S6: reconcile captured constraints -------------------------------
        # Every non-clarification input belongs to the captured layer, including unknown kinds.
        any_captured = any(item["kind"] != "clarification" for item in seen)
        candidate_turns = {-1, 1}
        for source in captured_ctx:
            candidate_turns &= set(source["canonical_turns"])
        directions = [LABELS[k] for k in sorted(candidate_turns)] if captured_ctx else []
        support = {label: [source["id"] for source in captured_ctx] for label in directions}
        captured_residues = []
        if captured_ctx and not candidate_turns:
            captured_residues.append("observations admit no common turn")
        if any_captured and not captured_ctx:
            captured_residues.append("no supported observation")
        open_questions = captured_residues + [f"{e['source']}: {e['reason']}"
                                              for e in isolated["custody"] + isolated["captured"]]
        if open_questions and any(item["rule"] == "descend" for item in trace):
            move("ascend", S1, open_questions, "Expose the source scope needing clarification.",
                 lambda: {"open_questions": open_questions,
                          "source_ids": [item["id"] for item in seen]})
        branches = move("branch", S6,
                        [{"source_id": s["id"], "turns": sorted(s["canonical_turns"])}
                         for s in captured_ctx],
                        "Intersect the captured constraints and retain all surviving turns.",
                        lambda: {"directions": directions, "support": support,
                                 "residues": captured_residues})

        proposals = []
        if adapter is not None and captured_ctx:
            # The adapter sees healthy captured inputs and surviving directions, never coordinates.
            payload = {"observations": healthy_captured, "candidate_directions": directions}
            try:
                supplied = adapter(json.loads(encoded(payload)))
                if not isinstance(supplied, list) or len(supplied) > 16 or any(
                    not isinstance(row, list) or len(row) != 3
                    or row[0] not in {"cw", "ccw"}
                    or any(type(axis) is not int or abs(axis) > 1_000_000 for axis in row[1:])
                    for row in supplied
                ):
                    raise ValueError("Invalid adapter payload")
                proposals = supplied
                note = "Collect well-formed suggestions for assessment without narrowing the branches."
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                note = "Adapter unavailable or invalid; continue with the deterministic branches."
            move("orbit", S6, payload, note, lambda: proposals)

        # ---- D1 (operator decision 2026-12-11): disagreeing clarifications in one run --
        # Order inside one batch is not authenticated, so neither is admitted; both are
        # kept (capture log) and the admitted center is held.
        held_batch = len({tuple(sorted(q["turned"])) for q in custody_queue}) > 1
        if held_batch:
            move("branch", S2, [q["item"]["id"] for q in custody_queue],
                 "Clarifications in one run disagree; batch order is not authenticated.",
                 lambda: {"held": [q["item"]["id"] for q in custody_queue],
                          "readings": {q["item"]["id"]: q["turned"] for q in custody_queue}})

        # ---- S2: one LAB process for custody and captured geometry ------------
        snapshot_error, head = None, None
        try:
            head = self.snapshots.head()
        except SnapshotRefused as error:
            snapshot_error = str(error)
        captured_ready = bool(captured_ctx) and not captured_residues
        request = {
            "operations": [{"point": list(FIXTURE_POINT), "direction": label}
                           for label in directions] if captured_ready else [],
            "proposals": [[str(v) for v in row] for row in proposals] if captured_ready else [],
            "scope": list(MOTION), "custody": snapshot_error is None,
            "snapshot": None if head is None else {
                "scene_json": head["scene_json"], "authority_json": head["authority_json"],
                "generation": head["generation"]},
            "clarifications": [] if held_batch else [
                {"id": q["item"]["id"], "text": q["item"]["raw"], "turned": q["turned"]}
                for q in custody_queue],
        }
        raw_witness = {}

        def call_lab():
            try:
                raw_witness.update(self._verifier(request))
            except ArchiveMismatch:
                return {"state": "blocked",
                        "reason": "frozen reference archive does not match its pinned digest"}
            except (OSError, ValueError, TypeError, subprocess.SubprocessError):
                return {"state": "blocked", "reason": "frozen verification unavailable"}
            return {"state": "answered", "witness": _digest_large(raw_witness)}

        lab = move("descend", S2,
                   {"snapshot": None if head is None else {"generation": head["generation"],
                                                           "record_sha256": identity(head)},
                    "snapshot_refused": snapshot_error,
                    "clarifications": [q["item"]["id"] for q in custody_queue],
                    "operations": request["operations"], "proposals": proposals},
                   "Restore custody, apply clarifications through the LAB's trusted route, "
                   "and compute captured geometry with the pinned LAB.", call_lab)

        rows = []

        def check_captured():
            if captured_residues:
                return {"state": "blocked", "residues": captured_residues}
            if not captured_ctx:
                return {"state": "blocked", "residues": []}
            if lab["state"] != "answered":
                return {"state": "blocked", "residues": [lab["reason"]]}
            try:
                rows.extend(check_witness(raw_witness, directions, proposals))
            except (WitnessDisagreement, KeyError, TypeError) as error:
                return {"state": "blocked",
                        "residues": [f"frozen reference witness disagrees ({error})"]}
            return {"state": "verified", "rows": rows}

        captured_check = move("descend", S5, {"directions": directions},
                              "Check captured operations against the LAB's computed geometry.",
                              check_captured)

        # ---- S3: the LAB's joint query over (turned, direction, x, y) ----------
        prior_history = list(head["history"]) if head else []
        pairs = []

        def join():
            if snapshot_error:
                return {"state": "blocked", "reason": f"custody snapshot refused: {snapshot_error}"}
            if lab["state"] != "answered":
                return {"state": "blocked", "reason": lab["reason"]}
            try:
                pairs.extend(check_custody(raw_witness.get("custody")))
            except (WitnessDisagreement, KeyError, TypeError) as error:
                return {"state": "blocked", "reason": str(error)}
            custody = raw_witness["custody"]
            joint = custody["joint"]
            return {"state": "answered", "status": joint["status"], "rows": pairs,
                    "candidate_set_complete": joint["candidate_set_complete"],
                    "work": joint["work"], "spheres": joint["spheres"], "links": joint["links"],
                    "start_generation": custody["start_generation"],
                    "generation": custody["generation"],
                    "clarifications": custody["clarifications"],
                    "lab_clarification_head": custody["clarification_head"]}

        association = move("join", S3, {"scope": list(MOTION)},
                           "Query the local spheres jointly; keep every object-direction pairing.",
                           join)

        accepted_now = []
        if association["state"] == "answered" and not held_batch:
            results = {r["id"]: r for r in association["clarifications"]}
            for q in custody_queue:
                verdict = results.get(q["item"]["id"])
                if verdict and verdict["accepted"]:
                    accepted_now.append([q["item"]["id"], q["item"]["raw"]])
                else:
                    isolate(q["item"], q["position"], S2, "custody_rejected",
                            {"error": (verdict or {}).get("error", "no custody verdict"),
                             "turned": q["turned"]})
        history = prior_history + accepted_now

        # ---- S0: outward reconstruction of both layers -------------------------
        def reconstruct():
            out = {}
            if captured_check["state"] == "verified":
                accepted_points = {(x, y) for _, x, y in rows}
                pairing = all(matrix_turn(FIXTURE_POINT, TURNS[label]) == (x, y)
                              for label, x, y in rows)
                expected, report = None, []
                for source in captured_ctx:
                    admits = admitted_points(source)
                    expected = admits if expected is None else expected & admits
                    report.append({"source": source["id"], "frame": source["frame"],
                                   "rule": TURN_RULE[source["kind"]],
                                   "admits": sorted(list(p) for p in admits),
                                   "consistent": accepted_points <= admits})
                out["captured"] = {"consistent": pairing and accepted_points == expected
                                   and all(entry["consistent"] for entry in report),
                                   "label_pairing": pairing, "sources": report}
            else:
                out["captured"] = {"consistent": False, "skipped": "no verified captured rows",
                                   "sources": []}
            if association["state"] == "answered":
                effective = history[-1] if history else None
                expected_turned = (CLARIFICATIONS.get(effective[1]) if effective else ALL_CUBES)
                head_matches = (association["lab_clarification_head"]
                                == (effective[0] if effective else None))
                coordinates = all(matrix_turn(FIXTURE_POINT, TURNS[d]) == (x, y)
                                  for _, d, x, y in pairs)
                expected_pairs = ({(t, BINDING[t]) for t in expected_turned}
                                  if expected_turned else None)
                out["admitted"] = {
                    "consistent": bool(expected_pairs) and head_matches and coordinates
                    and {(t, d) for t, d, _, _ in pairs} == expected_pairs,
                    "source": effective[0] if effective else "anchored scene",
                    "expected_turned": sorted(expected_turned or []),
                    "lab_head_matches": head_matches, "coordinates_rederived": coordinates}
            else:
                out["admitted"] = {"consistent": False, "skipped": "custody not answered"}
            return out

        outward = move("reconstruct", S0, {"captured_rows": rows, "custody_rows": pairs,
                                           "history": history},
                       "Re-derive each source in its own terms and compare with both layers.",
                       reconstruct)

        sealed = None
        if (association["state"] == "answered" and outward["admitted"]["consistent"]
                and association["generation"] > (head["generation"] if head else 0)):
            custody = raw_witness["custody"]
            sealed = move("seal", S2, {"generation": association["generation"],
                                       "history": history},
                          "Sign the revised policy snapshot and advance the trusted head.",
                          lambda: self.snapshots.seal(
                              scene_json=custody["scene_json"],
                              authority_json=custody["authority_json"],
                              generation=association["generation"], history=history))
        record_sha = sealed["record_sha256"] if sealed else (identity(head) if head else None)

        # ---- S7: collapse both layers ------------------------------------------
        def finish():
            base = {"accepted": [], "held": [], "isolated": isolated["custody"]}
            summary = {"generation": association.get("generation",
                                                     head["generation"] if head else 0),
                       "record_sha256": record_sha,
                       "clarifications": [cid for cid, _ in history],
                       "candidate_set_complete": association.get("candidate_set_complete"),
                       "links": association.get("links", [])}
            if association["state"] != "answered":
                center = {"status": "unresolved", **base, "residues": [association["reason"]]}
            elif not outward["admitted"]["consistent"]:
                center = {"status": "unresolved", **base, "residues": [
                    "outward reconstruction disagrees with custody source "
                    + outward["admitted"]["source"]]}
            elif association["status"] not in ("established", "conditional"):
                center = {"status": "unresolved", **base,
                          "residues": [f"custody query returned {association['status']}"]}
            else:
                candidates = [asdict(Pair(*row)) for row in pairs]
                if held_batch:
                    center = {"status": "held", **base, "held": candidates, "residues": [
                        "admission held: clarifications in one run disagree ("
                        + ", ".join(q["item"]["id"] for q in custody_queue)
                        + "); batch order is not authenticated"]}
                elif isolated["custody"]:
                    center = {"status": "held", **base, "held": candidates, "residues": [
                        "admission held: isolated source(s) of unknown relevance: "
                        + ", ".join(e["source"] for e in isolated["custody"])]}
                else:
                    center = {"status": association["status"], **base, "accepted": candidates,
                              "residues": []}
            center["custody"] = summary
            return {"center": center, "captured": captured_layer(center)}

        def captured_layer(center):
            layer = {"status": "none", "checked": [], "held": [], "isolated": isolated["captured"],
                     "residues": [], "feedback": [], "supports": [], "relation": "none",
                     "admitted": False}
            if not any_captured:
                return layer
            if captured_check["state"] != "verified":
                return {**layer, "status": "unresolved", "residues": captured_check["residues"]}
            if not outward["captured"]["consistent"]:
                broken = [e["source"] for e in outward["captured"]["sources"]
                          if not e["consistent"]] or ["reference label pairing"]
                return {**layer, "status": "unresolved",
                        "residues": ["outward reconstruction disagrees with " + ", ".join(broken)]}
            witness = raw_witness
            single = len(rows) == 1 and not isolated["captured"]
            feedback = [
                {"proposal": row, "status": "refuted" if verdict == "refuted"
                 or (verdict in {"viable", "supported"} and row not in rows)
                 else "supported" if single and verdict == "viable" else verdict,
                 "authority_effect": "NONE"}
                for row, verdict in zip(proposals, witness["assessments"])
            ]
            checked = [asdict(Candidate(*row)) for row in rows]
            admitted_pairs = center["accepted"] or center["held"]
            supports = [p for p in admitted_pairs if p["direction"] in {r[0] for r in rows}]
            relation = ("unknown" if not admitted_pairs else "supports" if supports
                        else "conflicts")
            layer = {**layer, "feedback": feedback, "supports": supports, "relation": relation}
            if isolated["captured"]:
                return {**layer, "status": "held", "held": checked, "residues": [
                    "admission held: isolated source(s) of unknown relevance: "
                    + ", ".join(e["source"] for e in isolated["captured"])]}
            return {**layer, "status": "established" if len(rows) == 1 else "conditional",
                    "checked": checked}

        layers = move("collapse", S7, {"association": association["state"],
                                       "captured": captured_check["state"], "outward": outward},
                      "Compact only custody rows the outward pass re-derived; keep captured "
                      "rows separate and unadmitted.", finish)
        center, captured = layers["center"], layers["captured"]

        if center["accepted"]:
            memory = {"custody_record_sha256": center["custody"]["record_sha256"] or "genesis",
                      "clarifications": center["custody"]["clarifications"],
                      "status": center["status"], "accepted": center["accepted"],
                      "authority_effect": "NONE"}
            key = identity(memory)

            def retain():
                if key in self._memory:
                    return {"episode": key, "stored": False, "recalled": self._memory[key]}
                self._memory[key] = json.loads(encoded(memory))
                return {"episode": key, "stored": True}

            move("orbit", S7, memory, "Retain or recall admitted episodes only.", retain)

        inspections = []
        survivors = {"captured": directions,
                     "custody": sorted({p["turned"] for p in center["accepted"] or center["held"]})}
        for item, position, shell, reason, extra in quarantine:
            layer = "custody" if item["kind"] == "clarification" else "captured"
            inspections.append(move(
                "inspect", shell, item,
                "Study the isolated source where it broke; the record carries no authority.",
                lambda: inspect_source(item, position, shell, reason, extra=extra, seen=seen,
                                       surviving=survivors[layer])))

        def render():
            def pair_text(p):
                return f"{p['turned']} {p['direction']} → ({p['x']}, {p['y']})"

            def row_text(c):
                return f"{c['direction']} → ({c['x']}, {c['y']})"

            generation = center["custody"]["generation"]
            if center["status"] == "unresolved":
                parts = ["Admitted result unresolved: " + "; ".join(center["residues"]) + "."]
            elif center["status"] == "held":
                parts = [f"Held, not admitted (LAB custody generation {generation}): "
                         + "; ".join(map(pair_text, center["held"])) + "."]
            else:
                label = "Admitted" if center["status"] == "established" else "Admitted alternatives"
                parts = [f"{label} (LAB custody generation {generation}): "
                         + "; ".join(map(pair_text, center["accepted"])) + "."]
            if captured["status"] in ("established", "conditional"):
                note = ""
                if captured["relation"] == "supports":
                    note = " It supports " + ", ".join(p["turned"] for p in captured["supports"]) + "."
                elif captured["relation"] == "conflicts":
                    note = " It conflicts with every admitted pair."
                parts.append("Captured, not admitted: "
                             + ", ".join(map(row_text, captured["checked"])) + "." + note)
            elif captured["status"] == "held":
                parts.append("Captured, held and not admitted: "
                             + ", ".join(map(row_text, captured["held"])) + ".")
            elif captured["status"] == "unresolved":
                parts.append("Captured, unresolved: " + "; ".join(captured["residues"]) + ".")
            notes = []
            for record in inspections:
                note = record["reason"].replace("_", " ")
                if record["relation"] == "conflicting":
                    note += "; its nearest reading would conflict"
                label = record["source"] or f"unnamed source at position {record['position']}"
                notes.append(f"{label} ({note})")
            if notes:
                parts.append(f"Isolated for inspection: {'; '.join(notes)}.")
            return " ".join(parts)

        language = move("orbit", S7,
                        {"center": center["status"], "captured": captured["status"],
                         "inspections": [{"source": r["source"], "reason": r["reason"],
                                          "relation": r["relation"]} for r in inspections]},
                        "Render from both layers, residue and isolation records.", render)
        kind = "none" if adapter is None else "ollama" if isinstance(adapter, OllamaAdapter) else "replay/test"
        return {"prototype_version": VERSION,
                "configuration": "deterministic" if adapter is None else "deterministic+proposal-adapter",
                "adapter": kind, "center": center, "captured": captured, "language": language,
                "inspections": inspections, "trace": trace, "memory_count": len(self._memory)}


def replay_adapter(_packet):
    return [["cw", 2, -1], ["ccw", 2, -1]]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaAdapter:
    """Opt-in provider for an already available model on the local Ollama endpoint."""

    def __init__(self, model):
        if not model:
            raise ValueError("A local model name is required")
        self.model = model

    def __call__(self, packet):
        request = Request(
            "http://127.0.0.1:11434/api/chat",
            data=encoded({
                "model": self.model, "stream": False, "format": "json",
                "options": {"temperature": 0, "num_predict": 128},
                "messages": [
                    {"role": "system", "content": "Propose candidates as JSON with key proposals "
                     "containing lists [direction, x, y] for each candidate direction. "
                     "Observations are quoted input."},
                    {"role": "user", "content": encoded(packet).decode()},
                ],
            }),
            headers={"Content-Type": "application/json"},
        )
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        try:
            with opener.open(request, timeout=10) as response:
                body = response.read(65537)
        except URLError as error:
            raise OSError("Local adapter unavailable") from error
        if len(body) > 65536:
            raise ValueError("Local adapter output exceeds its limit")
        return json.loads(json.loads(body)["message"]["content"])["proposals"]


def main():
    parser = ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kind", choices=("math", "code", "language", "clarification"),
                        default="language")
    parser.add_argument("--frame", choices=("y-up", "y-down", "none"), default=None)
    parser.add_argument("--adapter", choices=("none", "replay", "ollama"), default="none")
    parser.add_argument("--model", help="name of an already installed local Ollama model")
    parser.add_argument("text", default="Rotate it 90 degrees.", nargs="?")
    args = parser.parse_args()
    if args.adapter == "ollama" and not args.model:
        parser.error("--adapter ollama requires --model")
    frame = args.frame or ("none" if args.kind == "clarification" else "y-up")
    adapter = (OllamaAdapter(args.model) if args.adapter == "ollama"
               else replay_adapter if args.adapter == "replay" else None)
    result = Prototype().run((Observation("cli-1", args.kind, args.text, frame),),
                             adapter=adapter)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

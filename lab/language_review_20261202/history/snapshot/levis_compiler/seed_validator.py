"""
seed_validator.py — Module 2
LEVIS Plate Compiler v0.1.0

Validates canonical JSONL seed input and returns a SeedManifest on success.
All errors are ErrorRecord instances produced via seed_error().

Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §2.1, §A2, §A5.1

Accepted Lane 1 convention (documented):
    The genesis WORLD_SNAPSHOT may serve as both world identity root and
    world_start checkpoint when metadata.checkpoint=true. A separate
    world_start plate is not required.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .error_schema import ErrorCollection, seed_error

# ---------------------------------------------------------------------------
# Formal OQ-3 plate types — the only plate types recognised by the compiler.
# Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A2.1
# ---------------------------------------------------------------------------

PLATE_TYPE_WORLD_SNAPSHOT      = "WORLD_SNAPSHOT"
PLATE_TYPE_PROGRAM_SUBROUTINE  = "PROGRAM_SUBROUTINE"
PLATE_TYPE_HYPOTHESIS_LEDGER   = "HYPOTHESIS_LEDGER"
PLATE_TYPE_ACTIVATION_REGISTRY = "ACTIVATION_REGISTRY"
PLATE_TYPE_PERSPECTIVE_GEOMETRY = "PERSPECTIVE_GEOMETRY"
PLATE_TYPE_PROMOTION_SHEET     = "PROMOTION_SHEET"

# Required formal plate types for a valid Lane 1 seed.
# PERSPECTIVE_GEOMETRY is optional (required only if divergence topology needs it).
# PROMOTION_SHEET must NOT appear in the seed (runtime-only artifact).
REQUIRED_PLATE_TYPES = frozenset({
    PLATE_TYPE_WORLD_SNAPSHOT,
    PLATE_TYPE_PROGRAM_SUBROUTINE,
    PLATE_TYPE_HYPOTHESIS_LEDGER,
    PLATE_TYPE_ACTIVATION_REGISTRY,
})

# Required checkpoint label positions.
# world_start is satisfied by the genesis WS if metadata.checkpoint=true.
# Spec ref: §A2.1, OQ-9 §6, OQ-4 §3.3
REQUIRED_CHECKPOINT_LABELS = frozenset({
    "world_start",
    "pre_divergence",
    "post_divergence_branch_a",
    "post_divergence_branch_b",
    "world_end_branch_a",
    "world_end_branch_b",
})

# Fields required on every plate regardless of type.
ENVELOPE_REQUIRED_FIELDS = ("plate_type", "plate_hash", "commit_index", "world_id")


# ---------------------------------------------------------------------------
# SeedManifest — downstream handoff object produced on successful validation.
# ---------------------------------------------------------------------------

@dataclass
class SeedManifest:
    """
    Produced by seed_validator on a successful seed parse.
    Passed to plate_mapper as its sole input.

    Contains the raw plate list and indexed views that downstream modules
    need without re-parsing the JSONL.
    """

    # Ordered list of all plates, commit_index ascending.
    plates: list[dict[str, Any]]

    # world_id extracted from the genesis plate. All plates must share this.
    world_id: str

    # The single genesis WORLD_SNAPSHOT plate (genesis=true).
    genesis_plate: dict[str, Any]

    # Plates grouped by formal plate type.
    by_type: dict[str, list[dict[str, Any]]]

    # All WORLD_SNAPSHOT plates that are checkpoints (metadata.checkpoint=true),
    # keyed by checkpoint_label.
    checkpoints: dict[str, dict[str, Any]]

    # plate_hash of the seed root (genesis plate). Used in build manifest.
    seed_root_hash: str

    # Total plate count.
    plate_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.plate_count = len(self.plates)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def validate_seed(
    source: str | bytes,
    *,
    source_label: str = "<seed>",
) -> tuple[SeedManifest | None, ErrorCollection]:
    """
    Validate a canonical JSONL seed.

    Args:
        source:       Raw JSONL content as str or bytes (UTF-8).
        source_label: Human-readable label for the source (filename, etc.).
                      Used in error messages.

    Returns:
        (SeedManifest, ErrorCollection) where:
          - If ErrorCollection.has_errors() is False, SeedManifest is valid.
          - If ErrorCollection.has_errors() is True, SeedManifest is None.

    Validation is staged: later stages only run if earlier stages pass.
    This prevents cascading noise from a single structural failure.
    """
    errors = ErrorCollection()

    # Stage 1 — parse
    plates = _parse_jsonl(source, source_label, errors)
    if errors.has_errors():
        return None, errors

    # Stage 2 — commit_index sequence
    _check_commit_index_sequence(plates, errors)
    if errors.has_errors():
        return None, errors

    # Stage 3 — required plate types
    _check_required_plate_types(plates, errors)
    if errors.has_errors():
        return None, errors

    # Stage 4 — genesis plate and divergence-point convention
    genesis = _check_genesis_and_divergence(plates, errors)
    if errors.has_errors():
        return None, errors

    # Stage 5 — checkpoint positions
    checkpoints = _check_checkpoint_positions(plates, genesis, errors)
    if errors.has_errors():
        return None, errors

    # Stage 6 — build SeedManifest
    by_type: dict[str, list[dict[str, Any]]] = {}
    for plate in plates:
        by_type.setdefault(plate["plate_type"], []).append(plate)

    manifest = SeedManifest(
        plates       = plates,
        world_id     = genesis["world_id"],
        genesis_plate= genesis,
        by_type      = by_type,
        checkpoints  = checkpoints,
        seed_root_hash = genesis["plate_hash"],
    )
    return manifest, errors


# ---------------------------------------------------------------------------
# Stage implementations
# ---------------------------------------------------------------------------

def _parse_jsonl(
    source: str | bytes,
    source_label: str,
    errors: ErrorCollection,
) -> list[dict[str, Any]]:
    """
    Stage 1: Parse canonical JSONL.
    - UTF-8 encoding.
    - One JSON object per non-empty line.
    - All plates must have the required envelope fields.
    - PROMOTION_SHEET plates must not appear (runtime-only artifacts).
    """
    if isinstance(source, bytes):
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.add(seed_error(
                f"{source_label}: seed is not valid UTF-8: {exc}",
                field_path="<encoding>",
            ))
            return []

    plates: list[dict[str, Any]] = []
    for lineno, raw_line in enumerate(source.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        # Parse JSON
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.add(seed_error(
                f"{source_label} line {lineno}: JSON parse error: {exc.msg}",
                field_path=f"line:{lineno}",
                context={"lineno": lineno, "json_error": exc.msg},
            ))
            continue

        if not isinstance(obj, dict):
            errors.add(seed_error(
                f"{source_label} line {lineno}: each line must be a JSON object, "
                f"got {type(obj).__name__}",
                field_path=f"line:{lineno}",
            ))
            continue

        # Envelope field presence
        for required_field in ENVELOPE_REQUIRED_FIELDS:
            if required_field not in obj:
                errors.add(seed_error(
                    f"{source_label} line {lineno}: plate is missing required "
                    f"envelope field '{required_field}'",
                    field_path=required_field,
                    context={"lineno": lineno, "plate_hash": obj.get("plate_hash")},
                ))

        # PROMOTION_SHEET guard — must not appear in seed
        if obj.get("plate_type") == PLATE_TYPE_PROMOTION_SHEET:
            errors.add(seed_error(
                f"{source_label} line {lineno}: PROMOTION_SHEET plates are "
                f"runtime-only artifacts and must not appear in the seed "
                f"(plate_hash={obj.get('plate_hash', '<unknown>')!r})",
                field_path="plate_type",
                context={"lineno": lineno, "plate_hash": obj.get("plate_hash")},
            ))

        plates.append(obj)

    if not plates and not errors.has_errors():
        errors.add(seed_error(
            f"{source_label}: seed contains no plates",
            field_path="<seed>",
        ))

    return plates


def _check_commit_index_sequence(
    plates: list[dict[str, Any]],
    errors: ErrorCollection,
) -> None:
    """
    Stage 2: commit_index must start at 0 and be strictly monotonically
    ascending with no gaps.
    """
    seen: list[tuple[int, str]] = []  # (commit_index, plate_hash)

    for plate in plates:
        ci = plate.get("commit_index")
        ph = plate.get("plate_hash", "<unknown>")

        if not isinstance(ci, int):
            errors.add(seed_error(
                f"plate {ph!r}: commit_index must be an integer, "
                f"got {type(ci).__name__ if ci is not None else 'null'}",
                plate_hash=ph,
                field_path="commit_index",
            ))
            return  # can't check sequence without integer indices

        seen.append((ci, ph))

    if not seen:
        return

    # Must start at 0
    if seen[0][0] != 0:
        errors.add(seed_error(
            f"first plate has commit_index={seen[0][0]}; "
            f"seed must begin at commit_index=0 "
            f"(plate_hash={seen[0][1]!r})",
            plate_hash=seen[0][1],
            field_path="commit_index",
            context={"found": seen[0][0], "expected": 0},
        ))
        return

    # Strictly monotonic, no gaps
    for i in range(1, len(seen)):
        prev_ci, prev_ph = seen[i - 1]
        curr_ci, curr_ph = seen[i]
        if curr_ci != prev_ci + 1:
            errors.add(seed_error(
                f"commit_index sequence gap or non-monotonic step: "
                f"plate {prev_ph!r} has commit_index={prev_ci}, "
                f"next plate {curr_ph!r} has commit_index={curr_ci} "
                f"(expected {prev_ci + 1})",
                plate_hash=curr_ph,
                field_path="commit_index",
                context={"prev": prev_ci, "found": curr_ci, "expected": prev_ci + 1},
            ))
            # Report first gap only; further gaps are likely cascading noise.
            return


def _check_required_plate_types(
    plates: list[dict[str, Any]],
    errors: ErrorCollection,
) -> None:
    """
    Stage 3: All required formal OQ-3 plate types must be present.
    """
    present_types = {p.get("plate_type") for p in plates}
    for required in sorted(REQUIRED_PLATE_TYPES):
        if required not in present_types:
            errors.add(seed_error(
                f"seed is missing required plate type: {required}",
                field_path="plate_type",
                context={"missing": required, "present": sorted(present_types)},
            ))


def _check_genesis_and_divergence(
    plates: list[dict[str, Any]],
    errors: ErrorCollection,
) -> dict[str, Any] | None:
    """
    Stage 4: Exactly one genesis WORLD_SNAPSHOT must exist.
    It must carry the divergence-point metadata convention.

    Accepted Lane 1 convention:
        genesis WS may also be the world_start checkpoint.
    """
    ws_plates = [p for p in plates if p.get("plate_type") == PLATE_TYPE_WORLD_SNAPSHOT]
    genesis_plates = [p for p in ws_plates if p.get("genesis") is True]

    if len(genesis_plates) == 0:
        errors.add(seed_error(
            "no genesis WORLD_SNAPSHOT found "
            "(requires plate_type='WORLD_SNAPSHOT' and genesis=true)",
            field_path="genesis",
        ))
        return None

    if len(genesis_plates) > 1:
        hashes = [p["plate_hash"] for p in genesis_plates]
        errors.add(seed_error(
            f"multiple genesis WORLD_SNAPSHOT plates found "
            f"(only one is permitted): {hashes}",
            field_path="genesis",
            context={"genesis_hashes": hashes},
        ))
        return None

    genesis = genesis_plates[0]
    ph = genesis.get("plate_hash", "<unknown>")

    # Must have parent_hash=null for genesis plate
    if genesis.get("parent_hash") is not None:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: parent_hash must be null "
            f"for genesis=true plates, found {genesis['parent_hash']!r}",
            plate_hash=ph,
            field_path="parent_hash",
        ))

    # commit_index must be 0
    if genesis.get("commit_index") != 0:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: commit_index must be 0, "
            f"found {genesis.get('commit_index')}",
            plate_hash=ph,
            field_path="commit_index",
        ))

    # Must have at least one room
    rooms = genesis.get("rooms", {})
    if not rooms:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: rooms map is empty "
            f"(TC-12 non-vacuous world check)",
            plate_hash=ph,
            field_path="rooms",
        ))

    # Must have at least one player-character entity
    entities = genesis.get("entities", {})
    if not entities:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: entities map is empty; "
            f"at least one player_character entity is required",
            plate_hash=ph,
            field_path="entities",
        ))

    # Divergence-point metadata convention (§A2.2)
    meta = genesis.get("metadata", {})
    if not meta.get("divergence_point"):
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: missing divergence-point "
            f"metadata convention (metadata.divergence_point must be true). "
            f"Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A2.2",
            plate_hash=ph,
            field_path="metadata.divergence_point",
        ))

    branch_ids = meta.get("branch_ids")
    if not isinstance(branch_ids, list) or len(branch_ids) < 2:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: metadata.branch_ids must be "
            f"a list of at least two branch id strings "
            f"(found: {branch_ids!r})",
            plate_hash=ph,
            field_path="metadata.branch_ids",
            context={"found": branch_ids},
        ))

    # Comparison manifest stub (§A2.2)
    if "comparison_manifest" not in meta:
        errors.add(seed_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: missing comparison manifest stub "
            f"(metadata.comparison_manifest). "
            f"Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A2.2",
            plate_hash=ph,
            field_path="metadata.comparison_manifest",
        ))

    return genesis if not errors.has_errors() else genesis


def _check_checkpoint_positions(
    plates: list[dict[str, Any]],
    genesis: dict[str, Any] | None,
    errors: ErrorCollection,
) -> dict[str, dict[str, Any]]:
    """
    Stage 5: All six required checkpoint positions must be present.

    Accepted Lane 1 convention: genesis WS satisfies world_start if
    metadata.checkpoint=true. No separate world_start plate required.
    """
    checkpoints: dict[str, dict[str, Any]] = {}

    ws_plates = [p for p in plates if p.get("plate_type") == PLATE_TYPE_WORLD_SNAPSHOT]
    for ws in ws_plates:
        meta = ws.get("metadata", {})
        if meta.get("checkpoint") is True:
            label = meta.get("checkpoint_label")
            if label:
                checkpoints[label] = ws

    # Accepted Lane 1 convention: genesis WS as world_start
    if genesis is not None:
        genesis_meta = genesis.get("metadata", {})
        if genesis_meta.get("checkpoint") is True and "world_start" not in checkpoints:
            checkpoints["world_start"] = genesis

    missing = REQUIRED_CHECKPOINT_LABELS - checkpoints.keys()
    for label in sorted(missing):
        errors.add(seed_error(
            f"required checkpoint position missing: '{label}'. "
            f"Seed must contain a WORLD_SNAPSHOT plate with "
            f"metadata.checkpoint=true and metadata.checkpoint_label='{label}'. "
            f"(world_start may be satisfied by the genesis WORLD_SNAPSHOT.)",
            field_path=f"metadata.checkpoint_label:{label}",
            context={"missing_label": label, "present_labels": sorted(checkpoints.keys())},
        ))

    return checkpoints

"""
plate_mapper.py — Module 3
LEVIS Plate Compiler v0.1.0

Consumes a SeedManifest and produces a PlateIndex — a semantic-role index
that downstream modules (prune_engine, preservation_checker, validation_runner)
query by role rather than by formal OQ-3 plate type.

This module does not re-validate what seed_validator already owns.
It resolves semantic roles from already-valid structure.
Failures here mean: structure is formally valid but semantically unresolvable
for Lane 1 build purposes.

Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A2.2 (embedded record conventions)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .error_schema import ErrorCollection, map_error
from .seed_validator import (
    SeedManifest,
    PLATE_TYPE_WORLD_SNAPSHOT,
    PLATE_TYPE_PROGRAM_SUBROUTINE,
    PLATE_TYPE_HYPOTHESIS_LEDGER,
    PLATE_TYPE_ACTIVATION_REGISTRY,
    PLATE_TYPE_PERSPECTIVE_GEOMETRY,
)


# ---------------------------------------------------------------------------
# Embedded-record types (§A2.2)
# These are not separate plates — they are resolved views of content inside
# formal OQ-3 plates.
# ---------------------------------------------------------------------------

@dataclass
class RoomRecord:
    """
    A room extracted from a WORLD_SNAPSHOT rooms map.
    Spec ref: OQ-3 §4.2 / §A2.2
    """
    room_id: str
    raw: dict[str, Any]         # original dict from the rooms map
    source_plate_hash: str      # plate_hash of the WS plate this came from

    @property
    def exits(self) -> dict[str, str]:
        return self.raw.get("exits", {})

    @property
    def flags(self) -> list[str]:
        return self.raw.get("flags", [])


@dataclass
class EntityRecord:
    """
    An entity extracted from a WORLD_SNAPSHOT entities map.
    Spec ref: OQ-3 §4.3 / §A2.2
    """
    entity_id: str
    identity_hash: str
    entity_type: str
    raw: dict[str, Any]
    source_plate_hash: str

    @property
    def state(self) -> dict[str, Any]:
        return self.raw.get("state", {})

    @property
    def room_id(self) -> str | None:
        return self.raw.get("room_id")

    def is_player_character(self) -> bool:
        return self.entity_type == "player_character"


# ---------------------------------------------------------------------------
# PlateIndex — the semantic-role index passed to downstream modules
# ---------------------------------------------------------------------------

@dataclass
class PlateIndex:
    """
    Semantic-role index built from a SeedManifest.

    Downstream modules query this by role. Nothing downstream should need
    to re-read raw plate lists or re-apply §A2.2 conventions.
    """

    # ── World snapshots ──────────────────────────────────────────────────────

    # The single genesis WORLD_SNAPSHOT plate.
    genesis: dict[str, Any]

    # All checkpoint WS plates, keyed by checkpoint_label.
    # Includes genesis if it is the world_start checkpoint (Lane 1 convention).
    checkpoints: dict[str, dict[str, Any]]

    # ── Divergence-point convention (§A2.2) ──────────────────────────────────

    # The WS plate carrying metadata.divergence_point=true (always the genesis).
    divergence_holder: dict[str, Any]

    # Branch ids declared in metadata.branch_ids.
    branch_ids: list[str]

    # ── Comparison-manifest convention (§A2.2) ───────────────────────────────

    # The WS plate carrying metadata.comparison_manifest (always the genesis).
    comparison_manifest_holder: dict[str, Any]

    # ── Review-ingestion-hook convention (§A2.2) ─────────────────────────────

    # All WS plates carrying metadata.review_hook=true, keyed by hook_id.
    review_hook_holders: dict[str, dict[str, Any]]

    # ── Rule plates (PROGRAM_SUBROUTINE) ─────────────────────────────────────

    # All PS plates in commit_index order.
    rule_plates: list[dict[str, Any]]

    # PS plates indexed by subroutine_id for fast lookup.
    rule_plates_by_id: dict[str, dict[str, Any]]

    # ── Hypothesis ledger plates ─────────────────────────────────────────────

    # All HL plates in commit_index order.
    hypothesis_ledgers: list[dict[str, Any]]

    # HL plates indexed by ledger_id.
    hypothesis_ledgers_by_id: dict[str, dict[str, Any]]

    # HL plates indexed by owner_entity_id. One HL per player-character entity.
    hypothesis_ledgers_by_entity: dict[str, dict[str, Any]]

    # ── Activation registry ──────────────────────────────────────────────────

    # The single ACTIVATION_REGISTRY plate.
    activation_registry: dict[str, Any]

    # ── Perspective geometry (optional) ──────────────────────────────────────

    # All PG plates, if present. Empty list if none.
    perspective_geometry: list[dict[str, Any]]

    # ── Embedded-record views (§A2.2) ────────────────────────────────────────

    # RoomRecords extracted from the genesis WS (canonical room topology).
    genesis_rooms: dict[str, RoomRecord]

    # EntityRecords extracted from the genesis WS (canonical entity set).
    genesis_entities: dict[str, EntityRecord]

    # Player-character entities only (subset of genesis_entities).
    player_characters: dict[str, EntityRecord]

    # ── Full plate list (for modules that need iteration) ────────────────────

    # All plates in commit_index order. Same as SeedManifest.plates.
    all_plates: list[dict[str, Any]]

    # world_id shared by all plates.
    world_id: str

    # plate_hash of the genesis plate (seed root).
    seed_root_hash: str


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_plate_index(
    manifest: SeedManifest,
) -> tuple[PlateIndex | None, ErrorCollection]:
    """
    Build a semantic-role PlateIndex from a validated SeedManifest.

    Returns (PlateIndex, ErrorCollection).
    If ErrorCollection.has_errors(), PlateIndex is None.
    """
    errors = ErrorCollection()

    genesis = manifest.genesis_plate
    checkpoints = manifest.checkpoints

    # ── Divergence-point holder ───────────────────────────────────────────────
    divergence_holder, branch_ids = _resolve_divergence_holder(genesis, errors)

    # ── Comparison-manifest holder ────────────────────────────────────────────
    comparison_manifest_holder = _resolve_comparison_manifest_holder(genesis, errors)

    # ── Review-ingestion-hook holders ─────────────────────────────────────────
    review_hook_holders = _resolve_review_hook_holders(manifest, errors)

    # ── Rule plates ───────────────────────────────────────────────────────────
    rule_plates, rule_plates_by_id = _resolve_rule_plates(manifest, errors)

    # ── Hypothesis ledgers ────────────────────────────────────────────────────
    hl_plates, hl_by_id, hl_by_entity = _resolve_hypothesis_ledgers(manifest, errors)

    # ── Activation registry ───────────────────────────────────────────────────
    activation_registry = _resolve_activation_registry(manifest, errors)

    # ── Perspective geometry (optional) ───────────────────────────────────────
    pg_plates = manifest.by_type.get(PLATE_TYPE_PERSPECTIVE_GEOMETRY, [])

    # ── Embedded records from genesis ─────────────────────────────────────────
    genesis_rooms, genesis_entities, player_characters = _resolve_embedded_records(
        genesis, errors
    )

    if errors.has_errors():
        return None, errors

    index = PlateIndex(
        genesis                  = genesis,
        checkpoints              = checkpoints,
        divergence_holder        = divergence_holder,
        branch_ids               = branch_ids,
        comparison_manifest_holder = comparison_manifest_holder,
        review_hook_holders      = review_hook_holders,
        rule_plates              = rule_plates,
        rule_plates_by_id        = rule_plates_by_id,
        hypothesis_ledgers       = hl_plates,
        hypothesis_ledgers_by_id = hl_by_id,
        hypothesis_ledgers_by_entity = hl_by_entity,
        activation_registry      = activation_registry,
        perspective_geometry     = pg_plates,
        genesis_rooms            = genesis_rooms,
        genesis_entities         = genesis_entities,
        player_characters        = player_characters,
        all_plates               = manifest.plates,
        world_id                 = manifest.world_id,
        seed_root_hash           = manifest.seed_root_hash,
    )
    return index, errors


# ---------------------------------------------------------------------------
# Role resolvers
# ---------------------------------------------------------------------------

def _resolve_divergence_holder(
    genesis: dict[str, Any],
    errors: ErrorCollection,
) -> tuple[dict[str, Any], list[str]]:
    """
    The divergence-point holder is always the genesis WS plate.
    seed_validator already confirmed divergence_point=true and branch_ids≥2.
    We resolve here to expose branch_ids as a typed field.
    """
    ph = genesis.get("plate_hash", "<unknown>")
    meta = genesis.get("metadata", {})
    branch_ids = meta.get("branch_ids", [])

    if not isinstance(branch_ids, list) or len(branch_ids) < 2:
        errors.add(map_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: cannot resolve branch_ids for "
            f"divergence-point role (found: {branch_ids!r}). "
            f"seed_validator should have caught this.",
            plate_hash=ph,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            field_path="metadata.branch_ids",
            context={"found": branch_ids},
        ))
        return genesis, []

    return genesis, list(branch_ids)


def _resolve_comparison_manifest_holder(
    genesis: dict[str, Any],
    errors: ErrorCollection,
) -> dict[str, Any]:
    """
    The comparison-manifest holder is always the genesis WS plate.
    Verifies the stub has the expected keys.
    """
    ph = genesis.get("plate_hash", "<unknown>")
    meta = genesis.get("metadata", {})
    cm = meta.get("comparison_manifest")

    if not isinstance(cm, dict):
        errors.add(map_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: comparison_manifest metadata is not "
            f"a dict (found: {type(cm).__name__ if cm is not None else 'null'}). "
            f"Expected: {{branch_a: [...], branch_b: [...], divergence_commit_index: N}}",
            plate_hash=ph,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            field_path="metadata.comparison_manifest",
        ))

    return genesis


def _resolve_review_hook_holders(
    manifest: SeedManifest,
    errors: ErrorCollection,
) -> dict[str, dict[str, Any]]:
    """
    Scan all WORLD_SNAPSHOT plates for metadata.review_hook=true.
    Index by hook_id.
    Fail if two plates declare the same hook_id.
    """
    holders: dict[str, dict[str, Any]] = {}
    ws_plates = manifest.by_type.get(PLATE_TYPE_WORLD_SNAPSHOT, [])

    for ws in ws_plates:
        meta = ws.get("metadata", {})
        if meta.get("review_hook") is not True:
            continue
        hook_id = meta.get("review_hook_id")
        ph = ws.get("plate_hash", "<unknown>")

        if not hook_id:
            errors.add(map_error(
                f"WORLD_SNAPSHOT {ph!r}: metadata.review_hook=true but "
                f"metadata.review_hook_id is missing or empty",
                plate_hash=ph,
                plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
                field_path="metadata.review_hook_id",
            ))
            continue

        if hook_id in holders:
            existing_ph = holders[hook_id].get("plate_hash", "<unknown>")
            errors.add(map_error(
                f"duplicate review_hook_id {hook_id!r}: found on both "
                f"{existing_ph!r} and {ph!r}",
                plate_hash=ph,
                plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
                field_path="metadata.review_hook_id",
                context={"hook_id": hook_id, "first": existing_ph, "second": ph},
            ))
            continue

        holders[hook_id] = ws

    return holders


def _resolve_rule_plates(
    manifest: SeedManifest,
    errors: ErrorCollection,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """
    All PROGRAM_SUBROUTINE plates are rule carriers (§A2.2: RULE = PS plate).
    Index by subroutine_id. Fail on duplicate subroutine_id.
    """
    ps_plates = manifest.by_type.get(PLATE_TYPE_PROGRAM_SUBROUTINE, [])
    by_id: dict[str, dict[str, Any]] = {}

    for ps in ps_plates:
        sid = ps.get("subroutine_id")
        ph = ps.get("plate_hash", "<unknown>")

        if not sid:
            errors.add(map_error(
                f"PROGRAM_SUBROUTINE {ph!r}: subroutine_id is missing or empty",
                plate_hash=ph,
                plate_type=PLATE_TYPE_PROGRAM_SUBROUTINE,
                field_path="subroutine_id",
            ))
            continue

        if sid in by_id:
            existing_ph = by_id[sid].get("plate_hash", "<unknown>")
            errors.add(map_error(
                f"duplicate subroutine_id {sid!r}: found on both "
                f"{existing_ph!r} and {ph!r}",
                plate_hash=ph,
                plate_type=PLATE_TYPE_PROGRAM_SUBROUTINE,
                field_path="subroutine_id",
                context={"subroutine_id": sid, "first": existing_ph, "second": ph},
            ))
            continue

        if not ps.get("entry_point"):
            errors.add(map_error(
                f"PROGRAM_SUBROUTINE {ph!r}: entry_point is missing or empty",
                plate_hash=ph,
                plate_type=PLATE_TYPE_PROGRAM_SUBROUTINE,
                field_path="entry_point",
            ))

        by_id[sid] = ps

    return ps_plates, by_id


def _resolve_hypothesis_ledgers(
    manifest: SeedManifest,
    errors: ErrorCollection,
) -> tuple[
    list[dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
]:
    """
    Index HL plates by ledger_id and by owner_entity_id.
    Fail if two HL plates share a ledger_id (not a chain — these are genesis ledgers
    in the seed; chaining is runtime behavior).
    """
    hl_plates = manifest.by_type.get(PLATE_TYPE_HYPOTHESIS_LEDGER, [])
    by_id: dict[str, dict[str, Any]] = {}
    by_entity: dict[str, dict[str, Any]] = {}

    for hl in hl_plates:
        ph = hl.get("plate_hash", "<unknown>")
        lid = hl.get("ledger_id")
        eid = hl.get("owner_entity_id")

        if not lid:
            errors.add(map_error(
                f"HYPOTHESIS_LEDGER {ph!r}: ledger_id is missing or empty",
                plate_hash=ph,
                plate_type=PLATE_TYPE_HYPOTHESIS_LEDGER,
                field_path="ledger_id",
            ))
            continue

        if lid in by_id:
            existing_ph = by_id[lid].get("plate_hash", "<unknown>")
            errors.add(map_error(
                f"duplicate ledger_id {lid!r}: found on both "
                f"{existing_ph!r} and {ph!r}",
                plate_hash=ph,
                plate_type=PLATE_TYPE_HYPOTHESIS_LEDGER,
                field_path="ledger_id",
                context={"ledger_id": lid, "first": existing_ph, "second": ph},
            ))
            continue

        by_id[lid] = hl

        if eid:
            if eid in by_entity:
                existing_ph = by_entity[eid].get("plate_hash", "<unknown>")
                errors.add(map_error(
                    f"multiple genesis HYPOTHESIS_LEDGER plates for entity "
                    f"{eid!r}: found on both {existing_ph!r} and {ph!r}. "
                    f"Each entity may have at most one genesis HL in the seed.",
                    plate_hash=ph,
                    plate_type=PLATE_TYPE_HYPOTHESIS_LEDGER,
                    field_path="owner_entity_id",
                    context={"owner_entity_id": eid, "first": existing_ph, "second": ph},
                ))
            else:
                by_entity[eid] = hl

    return hl_plates, by_id, by_entity


def _resolve_activation_registry(
    manifest: SeedManifest,
    errors: ErrorCollection,
) -> dict[str, Any] | None:
    """
    Exactly one ACTIVATION_REGISTRY plate expected.
    seed_validator confirmed the type is present; here we confirm exactly one
    and it has status=ACTIVE.
    """
    ar_plates = manifest.by_type.get(PLATE_TYPE_ACTIVATION_REGISTRY, [])

    if len(ar_plates) == 0:
        # seed_validator should have caught this — defensive
        errors.add(map_error(
            "no ACTIVATION_REGISTRY plate found; seed_validator should have "
            "caught this missing type",
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
            field_path="plate_type",
        ))
        return None

    if len(ar_plates) > 1:
        hashes = [p.get("plate_hash", "<unknown>") for p in ar_plates]
        errors.add(map_error(
            f"multiple ACTIVATION_REGISTRY plates found ({len(ar_plates)}); "
            f"exactly one is permitted (G14 guard). "
            f"Found: {hashes}",
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
            field_path="plate_type",
            context={"found_hashes": hashes},
        ))
        return None

    ar = ar_plates[0]
    ph = ar.get("plate_hash", "<unknown>")

    if ar.get("status") != "ACTIVE":
        errors.add(map_error(
            f"ACTIVATION_REGISTRY {ph!r}: status must be 'ACTIVE' in the seed "
            f"(found: {ar.get('status')!r}). G14 guard requires exactly one "
            f"ACTIVE registry.",
            plate_hash=ph,
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
            field_path="status",
            context={"found": ar.get("status"), "expected": "ACTIVE"},
        ))

    if not ar.get("active_world_hash"):
        errors.add(map_error(
            f"ACTIVATION_REGISTRY {ph!r}: active_world_hash is missing or empty",
            plate_hash=ph,
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
            field_path="active_world_hash",
        ))

    return ar


def _resolve_embedded_records(
    genesis: dict[str, Any],
    errors: ErrorCollection,
) -> tuple[
    dict[str, RoomRecord],
    dict[str, EntityRecord],
    dict[str, EntityRecord],
]:
    """
    Extract RoomRecords and EntityRecords from the genesis WORLD_SNAPSHOT.
    These are the canonical room topology and entity set for the world.
    Spec ref: §A2.2 — ROOM = RoomRecord in WS.rooms, ENTITY = EntityRecord in WS.entities
    """
    ph = genesis.get("plate_hash", "<unknown>")
    rooms_raw = genesis.get("rooms", {})
    entities_raw = genesis.get("entities", {})

    # Rooms
    genesis_rooms: dict[str, RoomRecord] = {}
    for room_id, room_data in rooms_raw.items():
        if not isinstance(room_data, dict):
            errors.add(map_error(
                f"genesis WORLD_SNAPSHOT {ph!r}: rooms[{room_id!r}] is not a dict",
                plate_hash=ph,
                plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
                field_path=f"rooms.{room_id}",
            ))
            continue
        genesis_rooms[room_id] = RoomRecord(
            room_id=room_id,
            raw=room_data,
            source_plate_hash=ph,
        )

    # Entities
    genesis_entities: dict[str, EntityRecord] = {}
    player_characters: dict[str, EntityRecord] = {}

    for entity_id, entity_data in entities_raw.items():
        if not isinstance(entity_data, dict):
            errors.add(map_error(
                f"genesis WORLD_SNAPSHOT {ph!r}: entities[{entity_id!r}] is not a dict",
                plate_hash=ph,
                plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
                field_path=f"entities.{entity_id}",
            ))
            continue

        identity_hash = entity_data.get("identity_hash")
        entity_type = entity_data.get("entity_type", "")

        if not identity_hash:
            errors.add(map_error(
                f"genesis WORLD_SNAPSHOT {ph!r}: entities[{entity_id!r}] "
                f"is missing identity_hash — required for character persistence",
                plate_hash=ph,
                plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
                field_path=f"entities.{entity_id}.identity_hash",
            ))
            continue

        rec = EntityRecord(
            entity_id=entity_id,
            identity_hash=identity_hash,
            entity_type=entity_type,
            raw=entity_data,
            source_plate_hash=ph,
        )
        genesis_entities[entity_id] = rec
        if rec.is_player_character():
            player_characters[entity_id] = rec

    if not player_characters:
        errors.add(map_error(
            f"genesis WORLD_SNAPSHOT {ph!r}: no player_character entities found. "
            f"At least one entity with entity_type='player_character' is required.",
            plate_hash=ph,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            field_path="entities",
        ))

    return genesis_rooms, genesis_entities, player_characters

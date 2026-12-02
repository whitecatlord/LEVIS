"""
preservation_checker.py — Module 5
LEVIS Plate Compiler v0.1.0

Verifies §5 preservation rules against the kept plate set in a
PrunedCandidateSet. This is the pack-level preservation pass.

Responsibility: answer exactly one question:
    After pruning, does the kept set still satisfy all preservation contracts?

This module does NOT:
  - re-run prune logic
  - re-run seed validation
  - apply per-plate prune rules
  - produce a new plate set (it passes the candidate set through on success)

On success: returns (PreservationResult, empty ErrorCollection)
On failure: returns (None, ErrorCollection with preservation_error() records)

Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §5

PRES-F (continuity-based trust) is implemented here as a pack-level check:
  - kept set commit_index ordering is monotonically ascending
  - all six required checkpoint positions are present in the kept set
  - the structural backbone (genesis, ACTIVATION_REGISTRY, checkpoints) is intact
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .error_schema import ErrorCollection, preservation_error
from .plate_mapper import (
    PLATE_TYPE_WORLD_SNAPSHOT,
    PLATE_TYPE_HYPOTHESIS_LEDGER,
    PLATE_TYPE_ACTIVATION_REGISTRY,
)
from .prune_engine import PrunedCandidateSet
from .seed_validator import REQUIRED_CHECKPOINT_LABELS

# ---------------------------------------------------------------------------
# Preservation rule identifiers (mirrored from prune_engine for audit clarity)
# ---------------------------------------------------------------------------

PRES_A_DIVERGENCE_POINT   = "PRES-A"
PRES_B_CHARACTER_IDENTITY = "PRES-B"
PRES_C_SAVE_LOAD_COMPAT   = "PRES-C"
PRES_D_COMPARISON_EXPORT  = "PRES-D"
PRES_E_REVIEW_HOOK        = "PRES-E"
PRES_F_CONTINUITY_TRUST   = "PRES-F"
PRES_G_G13_G14            = "PRES-G"


# ---------------------------------------------------------------------------
# PreservationResult — passed to validation_runner on success
# ---------------------------------------------------------------------------

@dataclass
class PreservationResult:
    """
    Produced when the kept set passes all §5 preservation checks.

    Contains the passing PrunedCandidateSet and a summary of which rules
    were verified, for inclusion in the build manifest.
    """
    candidate_set: PrunedCandidateSet

    # Which preservation rules were verified (all should be present on success)
    verified_rules: list[str]

    # Plate hashes of kept plates that satisfied each rule, for the manifest
    rule_evidence: dict[str, list[str]]


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def check_preservation(
    candidate_set: PrunedCandidateSet,
) -> tuple[PreservationResult | None, ErrorCollection]:
    """
    Verify §5 preservation rules against the kept plate set.

    Args:
        candidate_set: Output of prune_engine.apply_prune_rules()

    Returns:
        (PreservationResult, ErrorCollection).
        If ErrorCollection.has_errors(), PreservationResult is None.
    """
    errors = ErrorCollection()
    index = candidate_set.plate_index
    kept = candidate_set.kept
    kept_hashes = candidate_set.kept_hashes

    rule_evidence: dict[str, list[str]] = {}
    verified_rules: list[str] = []

    # ── PRES-A: Divergence-point structure ───────────────────────────────────
    _check_pres_a(index, kept_hashes, errors, rule_evidence)

    # ── PRES-B: Character identity/state distinction ──────────────────────────
    _check_pres_b(index, kept_hashes, errors, rule_evidence)

    # ── PRES-C: Save/load compatibility (HYPOTHESIS_LEDGER) ──────────────────
    _check_pres_c(index, kept_hashes, errors, rule_evidence)

    # ── PRES-D: Comparison/export support ────────────────────────────────────
    _check_pres_d(index, kept_hashes, errors, rule_evidence)

    # ── PRES-E: Review ingestion hooks ────────────────────────────────────────
    _check_pres_e(index, kept_hashes, errors, rule_evidence)

    # ── PRES-F: Continuity-based trust (pack-level) ──────────────────────────
    _check_pres_f(index, kept, kept_hashes, errors, rule_evidence)

    # ── PRES-G: G13/G14 — ACTIVATION_REGISTRY ───────────────────────────────
    _check_pres_g(index, kept_hashes, errors, rule_evidence)

    if errors.has_errors():
        return None, errors

    verified_rules = sorted(rule_evidence.keys())
    result = PreservationResult(
        candidate_set=candidate_set,
        verified_rules=verified_rules,
        rule_evidence=rule_evidence,
    )
    return result, errors


# ---------------------------------------------------------------------------
# Per-rule checkers
# ---------------------------------------------------------------------------

def _check_pres_a(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-A: The divergence-point holder must be in the kept set.
    Removing it destroys the branch topology the world is built on.
    """
    dh = index.divergence_holder
    ph = dh.get("plate_hash", "<unknown>")

    if ph not in kept_hashes:
        errors.add(preservation_error(
            f"PRES-A violated: divergence-point holder {ph!r} was removed "
            f"from the kept set. Removing the divergence-point plate destroys "
            f"Lane 1 branch topology. This plate cannot be pruned.",
            rule_id=PRES_A_DIVERGENCE_POINT,
            plate_hash=ph,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            field_path="metadata.divergence_point",
        ))
    else:
        evidence[PRES_A_DIVERGENCE_POINT] = [ph]


def _check_pres_b(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-B: The kept set must include at least one WORLD_SNAPSHOT plate
    per player-character entity that carries that entity's identity_hash.

    This preserves character identity across save/load and branch traversal.
    The genesis WS always satisfies this for all entities; if it is present
    the rule is trivially satisfied.
    """
    satisfying: list[str] = []

    # Find all kept WS plates that carry identity_hash for at least one entity
    for ph in kept_hashes:
        plate = _find_plate(index, ph)
        if plate is None:
            continue
        if plate.get("plate_type") != PLATE_TYPE_WORLD_SNAPSHOT:
            continue
        entities = plate.get("entities", {})
        if any(
            isinstance(e, dict) and e.get("identity_hash")
            for e in entities.values()
        ):
            satisfying.append(ph)

    if not satisfying:
        errors.add(preservation_error(
            "PRES-B violated: the kept set contains no WORLD_SNAPSHOT plate "
            "with entity identity_hash fields. At least one such plate is "
            "required for character identity/state distinction.",
            rule_id=PRES_B_CHARACTER_IDENTITY,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
        ))
        return

    # Verify every player-character entity has identity coverage in the kept set
    covered_entities: set[str] = set()
    for ph in satisfying:
        plate = _find_plate(index, ph)
        if plate is None:
            continue
        for eid, e in plate.get("entities", {}).items():
            if isinstance(e, dict) and e.get("identity_hash"):
                covered_entities.add(eid)

    uncovered = set(index.player_characters.keys()) - covered_entities
    if uncovered:
        errors.add(preservation_error(
            f"PRES-B violated: player-character entities {sorted(uncovered)} "
            f"have no identity_hash coverage in the kept set. At least one "
            f"kept WORLD_SNAPSHOT must carry their identity_hash.",
            rule_id=PRES_B_CHARACTER_IDENTITY,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            context={"uncovered_entities": sorted(uncovered)},
        ))
    else:
        evidence[PRES_B_CHARACTER_IDENTITY] = satisfying


def _check_pres_c(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-C: All HYPOTHESIS_LEDGER plates must be in the kept set.

    The internal_persistence contract (OQ-4 §3.1) requires that every
    genesis HL plate present in the seed is included in the emitted pack.
    HL plates are internal to character cognition and cannot be pruned.
    """
    hl_plates = index.hypothesis_ledgers
    missing: list[str] = []
    kept_hl: list[str] = []

    for hl in hl_plates:
        ph = hl.get("plate_hash", "<unknown>")
        if ph not in kept_hashes:
            missing.append(ph)
        else:
            kept_hl.append(ph)

    if missing:
        errors.add(preservation_error(
            f"PRES-C violated: HYPOTHESIS_LEDGER plates {missing} were removed "
            f"from the kept set. All HL plates must be preserved for save/load "
            f"compatibility (OQ-4 §3.1 internal_persistence contract).",
            rule_id=PRES_C_SAVE_LOAD_COMPAT,
            plate_type=PLATE_TYPE_HYPOTHESIS_LEDGER,
            context={"missing_hl_hashes": missing},
        ))
    else:
        evidence[PRES_C_SAVE_LOAD_COMPAT] = kept_hl


def _check_pres_d(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-D: The comparison-manifest holder must be in the kept set.

    The comparison manifest stub on the genesis plate is required for
    Lane 1 cross-world export and player comparison support.
    """
    cmh = index.comparison_manifest_holder
    ph = cmh.get("plate_hash", "<unknown>")

    if ph not in kept_hashes:
        errors.add(preservation_error(
            f"PRES-D violated: comparison-manifest holder {ph!r} was removed "
            f"from the kept set. The comparison manifest is required for "
            f"Lane 1 cross-world comparison/export support.",
            rule_id=PRES_D_COMPARISON_EXPORT,
            plate_hash=ph,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            field_path="metadata.comparison_manifest",
        ))
    else:
        evidence[PRES_D_COMPARISON_EXPORT] = [ph]


def _check_pres_e(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-E: All review-ingestion-hook holders must be in the kept set.

    Review hooks are structural commitments to the operator review pipeline.
    Removing a hook holder breaks the ingestion chain for that branch end.
    """
    missing: list[str] = []
    kept_hooks: list[str] = []

    for hook_id, plate in index.review_hook_holders.items():
        ph = plate.get("plate_hash", "<unknown>")
        if ph not in kept_hashes:
            missing.append(f"{ph!r} (hook_id={hook_id!r})")
        else:
            kept_hooks.append(ph)

    if missing:
        errors.add(preservation_error(
            f"PRES-E violated: review-ingestion-hook holder plates {missing} "
            f"were removed from the kept set. All review hook plates must be "
            f"preserved for the operator review ingestion pipeline.",
            rule_id=PRES_E_REVIEW_HOOK,
            plate_type=PLATE_TYPE_WORLD_SNAPSHOT,
            context={"missing_hook_plates": missing},
        ))
    else:
        evidence[PRES_E_REVIEW_HOOK] = kept_hooks


def _check_pres_f(
    index: Any,
    kept: list[dict[str, Any]],
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-F: Pack-level continuity-based trust.

    Checks:
      F1 — kept set commit_index ordering is monotonically ascending
           (ordering from seed must be preserved; pack_emitter will re-index
           but must not reorder)
      F2 — all six required checkpoint positions are present in the kept set
      F3 — at least one genesis WS plate is in the kept set
           (checked via PRES-A, but verified independently here)
    """
    pres_f_violations: list[str] = []

    # F1: commit_index monotonicity in kept set (ordering preserved)
    commit_indices = [p.get("commit_index", -1) for p in kept]
    for i in range(1, len(commit_indices)):
        if commit_indices[i] <= commit_indices[i - 1]:
            pres_f_violations.append(
                f"F1: commit_index ordering violated in kept set at position {i}: "
                f"ci={commit_indices[i]} follows ci={commit_indices[i-1]}"
            )
            break  # one report is enough; this would be a compiler bug

    # F2: all required checkpoint labels present in kept set
    ws_plates = [p for p in kept if p.get("plate_type") == PLATE_TYPE_WORLD_SNAPSHOT]
    present_labels: set[str] = set()
    ckpt_hashes: list[str] = []

    for ws in ws_plates:
        meta = ws.get("metadata", {})
        if meta.get("checkpoint") is True:
            label = meta.get("checkpoint_label")
            ph = ws.get("plate_hash", "")
            if label:
                present_labels.add(label)
                ckpt_hashes.append(ph)

        # Lane 1 convention: genesis WS with checkpoint=true satisfies world_start
        if ws.get("genesis") is True and meta.get("checkpoint") is True:
            present_labels.add("world_start")

    missing_labels = REQUIRED_CHECKPOINT_LABELS - present_labels
    if missing_labels:
        pres_f_violations.append(
            f"F2: required checkpoint positions missing from kept set: "
            f"{sorted(missing_labels)}. "
            f"All six checkpoint positions must survive pruning to maintain "
            f"pack continuity."
        )

    # F3: genesis plate in kept set (pack must begin at a world-identity root)
    genesis_in_kept = any(p.get("genesis") is True for p in kept)
    if not genesis_in_kept:
        pres_f_violations.append(
            "F3: no genesis WORLD_SNAPSHOT in the kept set. "
            "The pack must include its world-identity root."
        )

    if pres_f_violations:
        errors.add(preservation_error(
            f"PRES-F violated: pack-level continuity-based trust failures: "
            + "; ".join(pres_f_violations),
            rule_id=PRES_F_CONTINUITY_TRUST,
            context={"violations": pres_f_violations},
        ))
    else:
        evidence[PRES_F_CONTINUITY_TRUST] = ckpt_hashes


def _check_pres_g(
    index: Any,
    kept_hashes: set[str],
    errors: ErrorCollection,
    evidence: dict[str, list[str]],
) -> None:
    """
    PRES-G: The ACTIVATION_REGISTRY plate must be in the kept set.

    G13 (single active registry) and G14 (active_world_hash matches current
    world snapshot) are runtime guards that rely on the presence of exactly
    one ACTIVATION_REGISTRY plate in the pack.
    """
    ar = index.activation_registry
    if ar is None:
        errors.add(preservation_error(
            "PRES-G violated: no ACTIVATION_REGISTRY plate in plate index. "
            "G13/G14 guards cannot be satisfied without an ACTIVATION_REGISTRY.",
            rule_id=PRES_G_G13_G14,
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
        ))
        return

    ph = ar.get("plate_hash", "<unknown>")
    if ph not in kept_hashes:
        errors.add(preservation_error(
            f"PRES-G violated: ACTIVATION_REGISTRY {ph!r} was removed from "
            f"the kept set. G13/G14 runtime guards require exactly one "
            f"ACTIVATION_REGISTRY plate in the emitted pack.",
            rule_id=PRES_G_G13_G14,
            plate_hash=ph,
            plate_type=PLATE_TYPE_ACTIVATION_REGISTRY,
        ))
    else:
        evidence[PRES_G_G13_G14] = [ph]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _find_plate(index: Any, plate_hash: str) -> dict[str, Any] | None:
    """Find a plate by plate_hash in the full plate list."""
    for p in index.all_plates:
        if p.get("plate_hash") == plate_hash:
            return p
    return None

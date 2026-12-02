"""
prune_engine.py — Module 4
LEVIS Plate Compiler v0.1.0

Applies §4 prune rules to a PlateIndex and produces a PrunedCandidateSet.
Preservation rules (§5) always win over prune rules.

This module decides which plates survive into the Lane 1 pack.
It does not validate — that is preservation_checker.py's job.
It does not re-apply seed_validator.py checks.

Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §4 (prune rules), §5 (preservation rules)

Design:
    For each plate:
        1. Evaluate all prune rules → collect matching prune rule ids
        2. If any prune rules match → evaluate preservation rules
        3. If any preservation rules apply → keep (preservation wins, log reason)
        4. If no preservation rules apply → prune (log reason)
        5. If no prune rules match → keep unconditionally (log as KEEP_DEFAULT)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .error_schema import ErrorCollection, prune_error
from .plate_mapper import (
    PlateIndex,
    PLATE_TYPE_WORLD_SNAPSHOT,
    PLATE_TYPE_PROGRAM_SUBROUTINE,
    PLATE_TYPE_HYPOTHESIS_LEDGER,
    PLATE_TYPE_ACTIVATION_REGISTRY,
    PLATE_TYPE_PERSPECTIVE_GEOMETRY,
)

# ---------------------------------------------------------------------------
# Prune rule identifiers (§4)
# ---------------------------------------------------------------------------

PR_01_TEACHING_SCAFFOLD = "PR-01"   # metadata.scaffold=true
PR_02_BUILDER_WORLD     = "PR-02"   # metadata.builder_world=true
PR_03_ECONOMY           = "PR-03"   # metadata.economy=true or metadata.economy_plate=true
PR_04_GEOMETRY_GHMP     = "PR-04"   # PERSPECTIVE_GEOMETRY plates or metadata.ghmp=true
PR_05_PASSIVE_LEARNING  = "PR-05"   # metadata.passive_learning=true or metadata.phase8=true

# ---------------------------------------------------------------------------
# Preservation rule identifiers (§5)
# ---------------------------------------------------------------------------

PRES_A_DIVERGENCE_POINT   = "PRES-A"  # plate is divergence-point holder
PRES_B_CHARACTER_IDENTITY = "PRES-B"  # plate carries identity_hash-bearing entity records
PRES_C_SAVE_LOAD_COMPAT   = "PRES-C"  # HYPOTHESIS_LEDGER — internal save/load contract
PRES_D_COMPARISON_EXPORT  = "PRES-D"  # plate is comparison-manifest holder
PRES_E_REVIEW_HOOK        = "PRES-E"  # plate carries a review ingestion hook
PRES_F_CONTINUITY_TRUST   = "PRES-F"  # plate is part of commit_index chain (all plates)
PRES_G_G13_G14            = "PRES-G"  # plate is ACTIVATION_REGISTRY (G13/G14 guard)

# ---------------------------------------------------------------------------
# Decision outcomes
# ---------------------------------------------------------------------------

DECISION_KEEP_DEFAULT      = "KEEP_DEFAULT"       # no prune rule matched
DECISION_KEEP_PRESERVED    = "KEEP_PRESERVED"     # prune rule matched, preservation won
DECISION_PRUNED            = "PRUNED"             # prune rule matched, no preservation


# ---------------------------------------------------------------------------
# PruneDecision — per-plate record of what happened and why
# ---------------------------------------------------------------------------

@dataclass
class PruneDecision:
    """
    Records the prune/keep decision for a single plate.

    This becomes the prune decision log in the build manifest.
    """
    plate_hash: str
    plate_type: str
    commit_index: int
    outcome: str                        # DECISION_* constant
    matched_prune_rules: list[str]      # PR-* ids that fired, if any
    matched_preservation_rules: list[str]  # PRES-* ids that overrode, if any
    rationale: str                      # human-readable summary


# ---------------------------------------------------------------------------
# PrunedCandidateSet — output of the prune engine
# ---------------------------------------------------------------------------

@dataclass
class PrunedCandidateSet:
    """
    Output of the prune engine. Passed to preservation_checker and then
    validation_runner as the definitive plate set for the Lane 1 pack.

    Fields:
        kept        All plates that survive pruning, in commit_index order.
        pruned      All plates that were removed, in commit_index order.
        decisions   Per-plate PruneDecision log, indexed by plate_hash.
        plate_index The original PlateIndex (passed through for downstream use).
    """
    kept: list[dict[str, Any]]
    pruned: list[dict[str, Any]]
    decisions: dict[str, PruneDecision]
    plate_index: PlateIndex

    @property
    def kept_hashes(self) -> set[str]:
        return {p["plate_hash"] for p in self.kept}

    @property
    def pruned_hashes(self) -> set[str]:
        return {p["plate_hash"] for p in self.pruned}

    @property
    def kept_count(self) -> int:
        return len(self.kept)

    @property
    def pruned_count(self) -> int:
        return len(self.pruned)

    def decision_for(self, plate_hash: str) -> PruneDecision | None:
        return self.decisions.get(plate_hash)

    def prune_log(self) -> list[dict[str, Any]]:
        """Return all decisions as a list of dicts for the build manifest."""
        result = []
        for ph in [p["plate_hash"] for p in self.plate_index.all_plates]:
            d = self.decisions.get(ph)
            if d:
                result.append({
                    "plate_hash": d.plate_hash,
                    "plate_type": d.plate_type,
                    "commit_index": d.commit_index,
                    "outcome": d.outcome,
                    "matched_prune_rules": d.matched_prune_rules,
                    "matched_preservation_rules": d.matched_preservation_rules,
                    "rationale": d.rationale,
                })
        return result


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def apply_prune_rules(
    index: PlateIndex,
    override_manifest: dict[str, str] | None = None,
) -> tuple[PrunedCandidateSet | None, ErrorCollection]:
    """
    Apply §4 prune rules to a PlateIndex and produce a PrunedCandidateSet.

    Args:
        index:             The semantic-role index from plate_mapper.
        override_manifest: Optional operator-supplied prune overrides.
                           Keys are plate_hash strings; values are one of:
                           "force_prune" — prune even if preservation would keep it
                                           (must supply rationale in §A prune spec)
                           "force_keep"  — keep even if prune rule matches
                           NOTE: force_prune overriding preservation rules is a
                           HARD constraint violation if that plate is required for
                           G13/G14 or commit_index continuity. The prune engine
                           will emit a prune_error in that case and refuse.

    Returns:
        (PrunedCandidateSet, ErrorCollection).
        If ErrorCollection.has_errors(), PrunedCandidateSet is None.
    """
    errors = ErrorCollection()
    overrides = override_manifest or {}

    # Build the preservation context once — used for every plate's check
    pres_ctx = _PreservationContext(index)

    kept: list[dict[str, Any]] = []
    pruned: list[dict[str, Any]] = []
    decisions: dict[str, PruneDecision] = {}

    for plate in index.all_plates:
        ph = plate.get("plate_hash", "<unknown>")
        pt = plate.get("plate_type", "<unknown>")
        ci = plate.get("commit_index", -1)

        override = overrides.get(ph)

        # Step 1 — evaluate prune rules
        matched_prune = _evaluate_prune_rules(plate, index)

        # Step 2 — evaluate preservation rules (always, even with override)
        matched_pres = pres_ctx.evaluate(plate)

        # Step 3 — decide
        if override == "force_keep":
            # Operator explicitly keeps this plate regardless of prune rules.
            outcome = DECISION_KEEP_PRESERVED if matched_prune else DECISION_KEEP_DEFAULT
            rationale = f"operator force_keep override; prune rules matched: {matched_prune}"
            kept.append(plate)

        elif override == "force_prune":
            # Operator explicitly prunes this plate.
            # Refuse if preservation rules that are hard constraints apply.
            hard_pres = _hard_preservation_rules(matched_pres)
            if hard_pres:
                errors.add(prune_error(
                    f"plate {ph!r}: operator force_prune override refused — "
                    f"plate is covered by hard preservation rules {hard_pres} "
                    f"that cannot be overridden in Lane 1 build. "
                    f"Spec ref: §5 non-negotiables.",
                    plate_hash=ph,
                    plate_type=pt,
                    field_path="override_manifest",
                    context={"plate_hash": ph, "hard_preservation_rules": hard_pres},
                ))
                # Still record the decision attempt for the error log
                outcome = "FORCE_PRUNE_REFUSED"
                rationale = f"force_prune refused: {hard_pres}"
                kept.append(plate)  # kept by default since prune was refused
            else:
                outcome = DECISION_PRUNED
                rationale = f"operator force_prune override"
                pruned.append(plate)

        elif not matched_prune:
            # No prune rules matched — keep unconditionally.
            outcome = DECISION_KEEP_DEFAULT
            rationale = "no prune rules matched"
            kept.append(plate)

        elif matched_pres:
            # Prune rule matched, but preservation wins.
            outcome = DECISION_KEEP_PRESERVED
            rationale = (
                f"prune rules {matched_prune} matched but overridden by "
                f"preservation rules {matched_pres}"
            )
            kept.append(plate)

        else:
            # Prune rule matched, no preservation. Remove.
            outcome = DECISION_PRUNED
            rationale = f"prune rules matched: {matched_prune}; no preservation rules apply"
            pruned.append(plate)

        decisions[ph] = PruneDecision(
            plate_hash=ph,
            plate_type=pt,
            commit_index=ci,
            outcome=outcome,
            matched_prune_rules=matched_prune,
            matched_preservation_rules=matched_pres,
            rationale=rationale,
        )

    if errors.has_errors():
        return None, errors

    candidate_set = PrunedCandidateSet(
        kept=kept,
        pruned=pruned,
        decisions=decisions,
        plate_index=index,
    )
    return candidate_set, errors


# ---------------------------------------------------------------------------
# Prune rule evaluators (§4)
# ---------------------------------------------------------------------------

def _evaluate_prune_rules(
    plate: dict[str, Any],
    index: PlateIndex,
) -> list[str]:
    """
    Return a list of prune rule ids that match this plate.
    Empty list means: keep unconditionally.
    """
    matched: list[str] = []
    meta = plate.get("metadata", {})
    pt = plate.get("plate_type", "")

    # PR-01: Teaching scaffold
    if meta.get("scaffold") is True:
        matched.append(PR_01_TEACHING_SCAFFOLD)

    # PR-02: Builder world
    if meta.get("builder_world") is True:
        matched.append(PR_02_BUILDER_WORLD)

    # PR-03: Economy system
    if meta.get("economy") is True or meta.get("economy_plate") is True:
        matched.append(PR_03_ECONOMY)

    # PR-04: Advanced geometry / GHMP
    # PERSPECTIVE_GEOMETRY plates are always in scope for this rule.
    # Individual WS plates may also be flagged.
    if pt == PLATE_TYPE_PERSPECTIVE_GEOMETRY:
        matched.append(PR_04_GEOMETRY_GHMP)
    elif meta.get("ghmp") is True or meta.get("advanced_geometry") is True:
        matched.append(PR_04_GEOMETRY_GHMP)

    # PR-05: Passive learning / Phase 8
    if meta.get("passive_learning") is True or meta.get("phase8") is True:
        matched.append(PR_05_PASSIVE_LEARNING)

    return matched


# ---------------------------------------------------------------------------
# Preservation rule evaluators (§5)
# ---------------------------------------------------------------------------

@dataclass
class _PreservationContext:
    """
    Pre-computed sets used during preservation rule evaluation.
    Built once per prune pass from the PlateIndex.
    """
    _divergence_hash: str
    _comparison_hash: str
    _review_hook_hashes: set[str]
    _hl_hashes: set[str]
    _ar_hash: str
    # PRES-F is a pack-level invariant; not tracked per-plate in this context.

    def __init__(self, index: PlateIndex) -> None:
        self._divergence_hash = index.divergence_holder.get("plate_hash", "")
        self._comparison_hash = index.comparison_manifest_holder.get("plate_hash", "")
        self._review_hook_hashes = {
            p.get("plate_hash", "") for p in index.review_hook_holders.values()
        }
        self._hl_hashes = {
            p.get("plate_hash", "") for p in index.hypothesis_ledgers
        }
        self._ar_hash = (
            index.activation_registry.get("plate_hash", "")
            if index.activation_registry else ""
        )

    def evaluate(self, plate: dict[str, Any]) -> list[str]:
        """Return list of preservation rule ids that protect this plate."""
        matched: list[str] = []
        ph = plate.get("plate_hash", "")
        pt = plate.get("plate_type", "")

        # PRES-A: Divergence-point structure
        if ph == self._divergence_hash:
            matched.append(PRES_A_DIVERGENCE_POINT)

        # PRES-B: Character identity/state distinction
        # Any WS plate carrying entity records with identity_hash fields.
        if pt == PLATE_TYPE_WORLD_SNAPSHOT:
            entities = plate.get("entities", {})
            if any(
                isinstance(e, dict) and e.get("identity_hash")
                for e in entities.values()
            ):
                matched.append(PRES_B_CHARACTER_IDENTITY)

        # PRES-C: Save/load compatibility — HYPOTHESIS_LEDGER internal contract
        if ph in self._hl_hashes:
            matched.append(PRES_C_SAVE_LOAD_COMPAT)

        # PRES-D: Comparison/export support
        if ph == self._comparison_hash:
            matched.append(PRES_D_COMPARISON_EXPORT)

        # PRES-E: Review ingestion hooks
        if ph in self._review_hook_hashes:
            matched.append(PRES_E_REVIEW_HOOK)

        # PRES-F: Continuity-based trust (commit_index chain)
        # PRES-F is a pack-level invariant verified post-pruning by
        # preservation_checker.py. The output pack is re-indexed by
        # pack_emitter; no individual plate's removal breaks commit_index
        # continuity. PRES-F is intentionally NOT applied per-plate here.

        # PRES-G: G13/G14 guard — ACTIVATION_REGISTRY
        if ph == self._ar_hash:
            matched.append(PRES_G_G13_G14)

        return matched


# ---------------------------------------------------------------------------
# Hard preservation rules — cannot be overridden by force_prune
# ---------------------------------------------------------------------------

# These preservation rules represent invariants that, if violated, would
# produce a structurally broken pack that cannot be validated.
# Operator force_prune overrides are refused when these apply.
_HARD_PRESERVATION_RULES = frozenset({
    PRES_A_DIVERGENCE_POINT,    # removing destroys branch topology
    # PRES-F excluded: it is a pack-level invariant, not per-plate
    PRES_G_G13_G14,             # removing violates G13/G14 guard
})


def _hard_preservation_rules(matched_pres: list[str]) -> list[str]:
    """Return subset of matched preservation rules that are hard constraints."""
    return [r for r in matched_pres if r in _HARD_PRESERVATION_RULES]

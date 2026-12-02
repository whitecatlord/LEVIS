"""
error_schema.py — Module 1
LEVIS Plate Compiler v0.1.0

Defines the canonical ErrorRecord schema for all compiler modules.
All structured errors produced anywhere in the compiler pipeline
must be instances of ErrorRecord serialized via this module.

Spec ref: LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A5.3
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any

# ---------------------------------------------------------------------------
# Exit codes — load-bearing for the Phase 27B subprocess boundary contract.
# levis-translate health gate reads these. Do not change without a compiler
# MAJOR version increment.
# ---------------------------------------------------------------------------

EXIT_OK    = 0   # build succeeded, all rules passed
EXIT_FAIL  = 1   # build failed, ≥1 ERROR-severity records in output
EXIT_CRASH = 2   # internal compiler error (unexpected exception)


# ---------------------------------------------------------------------------
# Module identifiers — used in error_id and ErrorRecord.module.
# Must match the module filenames exactly (without .py).
# ---------------------------------------------------------------------------

MODULE_SEED_VALIDATOR       = "seed_validator"
MODULE_PLATE_MAPPER         = "plate_mapper"
MODULE_PRUNE_ENGINE         = "prune_engine"
MODULE_PRESERVATION_CHECKER = "preservation_checker"
MODULE_VALIDATION_RUNNER    = "validation_runner"
MODULE_PACK_EMITTER         = "pack_emitter"

_MODULE_PREFIXES = {
    MODULE_SEED_VALIDATOR:       "SEED",
    MODULE_PLATE_MAPPER:         "MAP",
    MODULE_PRUNE_ENGINE:         "PRUNE",
    MODULE_PRESERVATION_CHECKER: "PRES",
    MODULE_VALIDATION_RUNNER:    "VAL",
    MODULE_PACK_EMITTER:         "EMIT",
}

# Per-module sequence counters. Incremented each time a constructor is called
# for that module. Produces unique error_ids within a single compiler run.
_module_counters: dict[str, int] = {m: 0 for m in _MODULE_PREFIXES}


def reset_counters() -> None:
    """Reset per-module sequence counters. Call between compiler runs in tests."""
    for key in _module_counters:
        _module_counters[key] = 0


# ---------------------------------------------------------------------------
# Severity
# ---------------------------------------------------------------------------

SEVERITY_ERROR = "ERROR"
# SEVERITY_WARNING is reserved but not used in Lane 1.
# All issues are ERRORs. A build either passes or fails.


# ---------------------------------------------------------------------------
# ErrorRecord
# ---------------------------------------------------------------------------

@dataclass
class ErrorRecord:
    """
    Canonical error record for all compiler modules.

    Fields match LEVIS_PLATE_COMPILER_SPEC_v0_1_1 §A5.3 exactly.
    No field may be added or removed without a compiler MINOR version increment.
    """

    # Unique identifier for this error instance. Format: ERR-{MODULE_PREFIX}-{sequence:03d}
    error_id: str

    # Validation rule id if applicable (V-01..V-18, V-OA-01..V-OA-07). None otherwise.
    rule_id: str | None

    # The compiler module that produced this error.
    module: str

    # Severity. Always SEVERITY_ERROR in Lane 1.
    severity: str

    # plate_hash of the affected plate, if applicable. None for seed-level errors.
    plate_hash: str | None

    # Formal OQ-3 plate type of the affected plate, if applicable.
    plate_type: str | None

    # Dot-notation path to the specific failing field, if applicable.
    field_path: str | None

    # Human-readable description. Must name plate/field/rule clearly enough
    # for an author to locate and fix the problem without reading source code.
    message: str

    # Machine-readable supplementary data. JSON-serializable. None if unused.
    context: dict[str, Any] | None = field(default=None)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dict representation."""
        return asdict(self)

    def to_json(self) -> str:
        """Return a compact JSON string representation."""
        return json.dumps(self.to_dict(), separators=(",", ":"))


# ---------------------------------------------------------------------------
# Per-module constructor helpers
# Each downstream module imports and uses its own constructor.
# Callers only need to supply the fields they have; the constructor fills
# error_id, module, and severity automatically.
# ---------------------------------------------------------------------------

def _make_error(
    module: str,
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    prefix = _MODULE_PREFIXES[module]
    _module_counters[module] += 1
    seq = _module_counters[module]
    return ErrorRecord(
        error_id   = f"ERR-{prefix}-{seq:03d}",
        rule_id    = rule_id,
        module     = module,
        severity   = SEVERITY_ERROR,
        plate_hash = plate_hash,
        plate_type = plate_type,
        field_path = field_path,
        message    = message,
        context    = context,
    )


def seed_error(
    message: str,
    *,
    rule_id: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for seed_validator errors."""
    return _make_error(
        MODULE_SEED_VALIDATOR, message,
        rule_id=rule_id, field_path=field_path, context=context,
    )


def map_error(
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for plate_mapper errors."""
    return _make_error(
        MODULE_PLATE_MAPPER, message,
        rule_id=rule_id, plate_hash=plate_hash, plate_type=plate_type,
        field_path=field_path, context=context,
    )


def prune_error(
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for prune_engine errors (e.g. preservation-rule violations detected during pruning)."""
    return _make_error(
        MODULE_PRUNE_ENGINE, message,
        rule_id=rule_id, plate_hash=plate_hash, plate_type=plate_type,
        field_path=field_path, context=context,
    )


def preservation_error(
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for preservation_checker errors."""
    return _make_error(
        MODULE_PRESERVATION_CHECKER, message,
        rule_id=rule_id, plate_hash=plate_hash, plate_type=plate_type,
        field_path=field_path, context=context,
    )


def validation_error(
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for validation_runner errors (V-01..V-18, V-OA-01..V-OA-07)."""
    return _make_error(
        MODULE_VALIDATION_RUNNER, message,
        rule_id=rule_id, plate_hash=plate_hash, plate_type=plate_type,
        field_path=field_path, context=context,
    )


def emit_error(
    message: str,
    *,
    rule_id: str | None = None,
    plate_hash: str | None = None,
    plate_type: str | None = None,
    field_path: str | None = None,
    context: dict[str, Any] | None = None,
) -> ErrorRecord:
    """Constructor for pack_emitter errors."""
    return _make_error(
        MODULE_PACK_EMITTER, message,
        rule_id=rule_id, plate_hash=plate_hash, plate_type=plate_type,
        field_path=field_path, context=context,
    )


# ---------------------------------------------------------------------------
# ErrorCollection — accumulates errors across a compiler pass.
# Modules append to an ErrorCollection, which is then checked for failures
# before the next stage proceeds.
# ---------------------------------------------------------------------------

class ErrorCollection:
    """
    Accumulates ErrorRecord instances during a compiler pass.

    Usage:
        errors = ErrorCollection()
        errors.add(seed_error("missing required plate type: WORLD_SNAPSHOT"))
        if errors.has_errors():
            return errors

    The collection is the sole source of truth for build pass/fail.
    A build fails if and only if errors.has_errors() is True.
    """

    def __init__(self) -> None:
        self._records: list[ErrorRecord] = []

    def add(self, record: ErrorRecord) -> None:
        """Add an error record to the collection."""
        self._records.append(record)

    def extend(self, records: list[ErrorRecord]) -> None:
        """Add multiple error records."""
        self._records.extend(records)

    def has_errors(self) -> bool:
        """True if any ERROR-severity records are present."""
        return bool(self._records)

    def records(self) -> list[ErrorRecord]:
        """Return all records, in insertion order."""
        return list(self._records)

    def by_plate(self) -> dict[str | None, list[ErrorRecord]]:
        """
        Group records by plate_hash.
        Records with plate_hash=None are grouped under the key None.
        Used to produce the per-plate breakdown in the build manifest.
        """
        groups: dict[str | None, list[ErrorRecord]] = {}
        for r in self._records:
            groups.setdefault(r.plate_hash, []).append(r)
        return groups

    def to_json_list(self) -> list[dict[str, Any]]:
        """Return a list of JSON-serializable dicts, one per record."""
        return [r.to_dict() for r in self._records]

    def __len__(self) -> int:
        return len(self._records)

    def __repr__(self) -> str:
        return f"ErrorCollection({len(self._records)} errors)"

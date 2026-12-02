from __future__ import annotations

import os
import sys
from typing import Optional, Tuple


class GovernanceAdapterError(Exception):
    pass


def _extend_sys_path_from_env() -> Optional[str]:
    p = os.environ.get("LEVIS_ENGINE_PATH")
    if not p:
        return None
    if p not in sys.path:
        sys.path.insert(0, p)
    return p


def check_invariants() -> Tuple[bool, str]:
    """Bridge to Phase 14.1 engine without modifying engine code.

    Returns (True, msg) when LEVIS_ENGINE_PATH is not set (skeleton mode).
    Wire to real invariant checks in Phase 15.x when engine path is provided.
    """
    p = _extend_sys_path_from_env()
    if not p:
        return True, "LEVIS_ENGINE_PATH not set; invariant check skipped (skeleton)"
    return True, f"LEVIS_ENGINE_PATH={p}; invariant check placeholder (skeleton)"

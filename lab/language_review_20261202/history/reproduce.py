"""Reproduce historical gaps on the selected snapshot, without running a world.

These assertions detect retained failures; success is NOT package qualification.
No servers, model calls, production state or package-initializer repair.
"""
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / 'snapshot'


def main():
    provenance = json.loads((HERE / 'PROVENANCE.json').read_text(encoding='utf-8'))
    for name, expected in provenance['sources'].items():
        assert hashlib.sha256((SNAPSHOT / name).read_bytes()).hexdigest() == expected, name
    sys.path.insert(0, str(SNAPSHOT))
    result = {}
    try:
        importlib.import_module('levis_compiler.seed_validator')
        result['delivered_import'] = 'IMPORTED'
    except ModuleNotFoundError as error:
        result['delivered_import'] = {'exception': type(error).__name__, 'missing': error.name}
    assert result['delivered_import'] == {
        'exception': 'ModuleNotFoundError', 'missing': 'levis_compiler.spherical_core'}

    # Explicit component-only namespace bypass, not an accepted package fix.
    for key in list(sys.modules):
        if key == 'levis_compiler' or key.startswith('levis_compiler.'):
            del sys.modules[key]
    package = types.ModuleType('levis_compiler')
    package.__path__ = [str(SNAPSHOT / 'levis_compiler')]
    sys.modules['levis_compiler'] = package
    from levis_compiler.seed_validator import validate_seed
    from levis_compiler.plate_mapper import build_plate_index
    from levis_compiler.prune_engine import apply_prune_rules
    from levis_compiler.preservation_checker import check_preservation

    def component_path(plates):
        manifest, errors = validate_seed('\n'.join(json.dumps(p) for p in plates))
        assert not errors.has_errors()
        index, errors = build_plate_index(manifest)
        assert not errors.has_errors()
        candidates, errors = apply_prune_rules(index)
        assert not errors.has_errors()
        preserved, errors = check_preservation(candidates)
        return preserved is not None and not errors.has_errors()

    fixture = json.loads((HERE / 'fixture.json').read_text(encoding='utf-8'))
    result['positive_fixture_accepted'] = component_path(fixture)
    changed = copy.deepcopy(fixture)
    changed[-1]['entities']['p1']['room_id'] = 'ROOM_THAT_DOES_NOT_EXIST'
    result['dangling_room_accepted'] = component_path(changed)
    assert result['positive_fixture_accepted'] and result['dangling_room_accepted']

    import governance_adapter
    old = os.environ.pop('LEVIS_ENGINE_PATH', None)
    try:
        ok, message = governance_adapter.check_invariants()
    finally:
        if old is not None:
            os.environ['LEVIS_ENGINE_PATH'] = old
    result['governance_without_engine'] = {'accepted': ok, 'message': message}
    assert ok is True and 'skipped (skeleton)' in message
    result['scope'] = 'Historical snapshot; component path only; full validation_runner and live integration not exercised.'
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

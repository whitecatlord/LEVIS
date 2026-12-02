"""Local mirror exchange v0.1. Standard library; packets are data, never commands."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import stat

SCHEMA = 'LEVIS_MIRROR_EXCHANGE_1'
VOCABULARY = {
    'volume': 'Repetition may reorder attention; it is not evidence.',
    'pull': 'Similarity may suggest relations; it is not evidence.',
    'support': 'Evidence with declared ancestry; agreement is not independence.',
    'crossing': 'A recorded transition through a check; no execution grant.',
    'elision': 'Skip work only when equivalence to full replay is established.',
}
STATES = {'MATCH', 'MISMATCH', 'MISSING'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def seal(kind, body):
    value = {'schema': SCHEMA, 'kind': kind, 'authority_effect': 'NONE',
             'created_utc': datetime.now(timezone.utc).isoformat(), **body}
    return {**value, 'id': digest(value)}


def validate(value, kind=None):
    if not isinstance(value, dict) or value.get('schema') != SCHEMA:
        raise ValueError('WRONG_SCHEMA')
    body = {k: v for k, v in value.items() if k != 'id'}
    if value.get('id') != digest(body):
        raise ValueError('CONTENT_CHANGED')
    if value.get('authority_effect') != 'NONE' or (kind and value.get('kind') != kind):
        raise ValueError('WRONG_KIND_OR_AUTHORITY')
    return value


def read(path, kind=None):
    return validate(json.loads(Path(path).read_text(encoding='utf-8')), kind)


def write(path, value):
    validate(value)
    # A previous exchange is never replaced. This is not an authenticated archive.
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
        stream.write('\n')


def anchored_path(root, relative):
    if not isinstance(relative, str) or '\\' in relative or ':' in relative:
        raise ValueError('INVALID_ANCHOR_PATH')
    rel = PurePosixPath(relative)
    if rel.is_absolute() or not rel.parts or any(x in ('.', '..') for x in relative.split('/')):
        raise ValueError('INVALID_ANCHOR_PATH')
    root = Path(root).resolve(strict=True)
    current = root
    for part in rel.parts:
        current = current / part
        if current.exists() or current.is_symlink():
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('ANCHOR_LINK_REFUSED')
    if not current.resolve().is_relative_to(root):
        raise ValueError('ANCHOR_OUTSIDE_ROOT')
    return current


def snapshot(root, side, anchors, direction, predictions, uncertainty, parent=None):
    if not isinstance(side, str) or not side.strip() or not isinstance(direction, str) or not direction.strip():
        raise ValueError('SIDE_AND_DIRECTION_REQUIRED')
    if not anchors or not isinstance(anchors, dict) or not isinstance(uncertainty, list) or not uncertainty:
        raise ValueError('ANCHORS_AND_EXPLICIT_UNCERTAINTY_REQUIRED')
    if not all(isinstance(x, str) and x.strip() for x in uncertainty):
        raise ValueError('INVALID_UNCERTAINTY')
    if set(predictions) != set(anchors):
        raise ValueError('ONE_PREDICTION_PER_ANCHOR_REQUIRED')
    position = {}
    for name, rel in anchors.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError('INVALID_ANCHOR_NAME')
        p = anchored_path(root, rel)
        if not p.is_file():
            raise ValueError('POSITION_ANCHOR_MISSING:' + name)
        pred = predictions[name]
        c = pred.get('confidence')
        if pred.get('expected') not in STATES or type(c) not in (int, float) or not math.isfinite(c) or not 0 <= c <= 1:
            raise ValueError('INVALID_PREDICTION:' + name)
        if not isinstance(pred.get('reason'), str) or not pred['reason'].strip():
            raise ValueError('PREDICTION_REASON_REQUIRED:' + name)
        position[name] = {'path': rel, 'sha256': file_hash(p)}
    if parent is not None:
        validate(parent, 'POSITION')
        if parent['side'] != side:
            raise ValueError('PARENT_SIDE_MISMATCH')
    return seal('POSITION', {'side': side, 'position': position, 'direction': direction,
                            'predictions': predictions, 'uncertainty': uncertainty,
                            'vocabulary_sha256': digest(VOCABULARY),
                            'parent_id': parent['id'] if parent else None,
                            'scope': 'File landmarks and predictions, not code correctness or identity authentication.'})


def compare(left, right):
    validate(left, 'POSITION'); validate(right, 'POSITION')
    residue, shared = [], []
    for name in sorted(set(left['position']) | set(right['position'])):
        a, b = left['position'].get(name), right['position'].get(name)
        if a is None or b is None:
            residue.append({'kind': 'MISSING_LANDMARK', 'anchor': name, 'left': a, 'right': b})
        elif a != b:
            residue.append({'kind': 'POSITION_MISMATCH', 'anchor': name, 'left': a, 'right': b})
        else:
            shared.append(name)
    if left['vocabulary_sha256'] != right['vocabulary_sha256']:
        residue.append({'kind': 'VOCABULARY_MISMATCH'})
    if left['direction'] != right['direction'] or left['predictions'] != right['predictions']:
        residue.append({'kind': 'PREDICTION_DIFFERENCE', 'left': left['predictions'],
                        'right': right['predictions'], 'directions': [left['direction'], right['direction']]})
    return seal('COMPARISON', {'parents': [left['id'], right['id']], 'shared_landmarks': shared,
                              'residue': residue,
                              'uncertainty': {left['id']: left['uncertainty'], right['id']: right['uncertainty']},
                              'context': 'DIFFERS' if residue else 'SHARED',
                              'truth': 'NOT_ESTABLISHED', 'independent_validation': 'NOT_ESTABLISHED'})


def observe(root, packet):
    validate(packet, 'POSITION')
    rows = []
    for name, anchor in sorted(packet['position'].items()):
        p = anchored_path(root, anchor['path'])
        actual = file_hash(p) if p.is_file() else None
        state = 'MISSING' if actual is None else ('MATCH' if actual == anchor['sha256'] else 'MISMATCH')
        pred = packet['predictions'][name]
        # One-v-rest Brier score for the explicitly predicted state. No probabilities for other states are inferred.
        hit = pred['expected'] == state
        rows.append({'anchor': name, 'expected_sha256': anchor['sha256'], 'observed_sha256': actual,
                     'state': state, 'prediction': pred, 'hit': hit,
                     'binary_brier': (pred['confidence'] - int(hit)) ** 2})
    return seal('OBSERVATION', {'parent_id': packet['id'], 'observer': 'deterministic file reader',
                               'rows': rows, 'hits': sum(r['hit'] for r in rows), 'total': len(rows),
                               'mean_binary_brier': sum(r['binary_brier'] for r in rows) / len(rows),
                               'scope': 'Bytes observed now. Not independent source ancestry, authenticity or correctness.'})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='action', required=True)
    p = sub.add_parser('snapshot'); p.add_argument('--root', required=True); p.add_argument('--spec', required=True)
    p.add_argument('--parent'); p.add_argument('--out', required=True)
    p = sub.add_parser('compare'); p.add_argument('left'); p.add_argument('right'); p.add_argument('--out', required=True)
    p = sub.add_parser('observe'); p.add_argument('--root', required=True); p.add_argument('--packet', required=True)
    p.add_argument('--out', required=True)
    p = sub.add_parser('verify'); p.add_argument('packet')
    args = ap.parse_args()
    if args.action == 'snapshot':
        spec = json.loads(Path(args.spec).read_text(encoding='utf-8'))
        result = snapshot(args.root, parent=read(args.parent, 'POSITION') if args.parent else None, **spec)
    elif args.action == 'compare':
        result = compare(read(args.left, 'POSITION'), read(args.right, 'POSITION'))
    elif args.action == 'observe':
        result = observe(args.root, read(args.packet, 'POSITION'))
    else:
        result = read(args.packet)
    if hasattr(args, 'out'):
        write(args.out, result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

"""Test the tests: plant small bugs in known-good functions and count how many the gate catches (LAB).

For every hole, each reference function is mutated one change at a time (flip a comparison, swap + and -, nudge a
number by one, flip True/False, swap and/or, drop a `not`, delete one statement). Each mutant is sent through the
same gate a model's answer goes through. A mutant the gate ACCEPTS is a planted bug that would have been kept:
that is the contract's false-accept rate. Some survivors are equivalent mutants (a different spelling of the same
behaviour); they are listed so a human can tell which is which. Nothing here is automatic promotion.

usage: python -m lab.code_core.spec_strength --spec lab/code_core/specs/game2048.json [--reference <file.py>]
"""
import argparse, ast, copy, json, sys
from pathlib import Path

from .contract import Program
from .gate import gate

CMP_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
            ast.In: ast.NotIn, ast.NotIn: ast.In}
BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Add, ast.FloorDiv: ast.Mult, ast.BitAnd: ast.BitOr}


def _sites(fn):
    """Every mutable spot in the function, as (kind, path-in-walk-order index)."""
    out = []
    for i, n in enumerate(ast.walk(fn)):
        if isinstance(n, ast.Compare):
            out += [('cmp', i, j) for j, op in enumerate(n.ops) if type(op) in CMP_SWAP]
        elif isinstance(n, ast.BinOp) and type(n.op) in BIN_SWAP:
            out.append(('bin', i, 0))
        elif isinstance(n, ast.Constant) and type(n.value) is int and abs(n.value) < 10**6:
            out += [('int+1', i, 0), ('int-1', i, 0)]
        elif isinstance(n, ast.Constant) and type(n.value) is bool:
            out.append(('bool', i, 0))
        elif isinstance(n, ast.BoolOp):
            out.append(('boolop', i, 0))
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            out.append(('not', i, 0))
        if hasattr(n, 'body') and isinstance(n.body, list) and len(n.body) > 1 and n is not fn:
            out += [('drop', i, j) for j in range(len(n.body))]
    return out


def mutate(fn, site):
    kind, i, j = site
    m = copy.deepcopy(fn)
    n = list(ast.walk(m))[i]
    if kind == 'cmp':
        n.ops[j] = CMP_SWAP[type(n.ops[j])]()
    elif kind == 'bin':
        n.op = BIN_SWAP[type(n.op)]()
    elif kind == 'int+1':
        n.value += 1
    elif kind == 'int-1':
        n.value -= 1
    elif kind == 'bool':
        n.value = not n.value
    elif kind == 'boolop':
        n.op = ast.Or() if isinstance(n.op, ast.And) else ast.And()
    elif kind == 'not':
        parent = [p for p in ast.walk(m) for f, v in ast.iter_fields(p)
                  if v is n or (isinstance(v, list) and any(x is n for x in v))][0]
        for f, v in ast.iter_fields(parent):
            if v is n:
                setattr(parent, f, n.operand)
            elif isinstance(v, list):
                for k, x in enumerate(v):
                    if x is n:
                        v[k] = n.operand
    elif kind == 'drop':
        del n.body[j]
    ast.fix_missing_locations(m)
    return ast.unparse(m)


def strength(program, reference_path, max_per_hole=80):
    src = Path(reference_path).read_text(encoding='utf-8')
    ref = {n.name: n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
    good = {name: ast.get_source_segment(src, n) + '\n' for name, n in ref.items()}
    rows = []
    for hole in program.holes:
        fn = ref[hole.name]
        deps = [good[d.name] for d in program.closure(hole)]
        v, _ = gate(f'```python\n{good[hole.name]}```', hole, deps)
        if not v.ok:
            rows.append({'hole': hole.name, 'error': f'reference itself fails: {v["message"]}'})
            continue
        killed, survivors, seen, n = 0, [], set(), 0
        for site in _sites(fn):
            try:
                code = mutate(fn, site)
            except Exception:
                continue
            if code in seen or code.strip() == ast.unparse(fn).strip():
                continue
            seen.add(code)
            n += 1
            if n > max_per_hole:
                break
            v, _ = gate(f'```python\n{code}\n```', hole, deps)
            if v.ok:
                survivors.append({'mutation': site[0], 'code': code})
            else:
                killed += 1
        total = killed + len(survivors)
        rows.append({'hole': hole.name, 'mutants': total, 'killed': killed, 'survived': len(survivors),
                     'kill_rate': round(killed / total, 3) if total else None, 'survivors': survivors})
    return rows


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', required=True)
    ap.add_argument('--reference', default=str(here / 'specs' / 'reference_2048.py'))
    ap.add_argument('--out')
    ap.add_argument('--max-per-hole', type=int, default=80)
    a = ap.parse_args(argv)
    rows = strength(Program.load(a.spec), a.reference, a.max_per_hole)
    for r in rows:
        print(f"{r['hole']:<12} " + (r['error'] if 'error' in r else
              f"killed {r['killed']}/{r['mutants']}  survived {r['survived']}"))
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=2), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())

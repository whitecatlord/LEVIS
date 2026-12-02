"""Hole contracts: the one unit of work the model ever sees (LAB, authority NONE).

A program is deterministic glue plus an ordered list of holes. A hole is ONE function:
    name, signature, docstring, shown examples, held checks, dependencies, allowed imports, purity.
The model fills a hole's body. Everything else (structure, imports, I/O, randomness, the order of work) is written
harness-side (for the 2048 fixture: by the Claude lane, not operator-reviewed), never by the model. That keeps every prompt small enough for a slow
local model, and keeps the part that must be right (the checks) out of the model's hands.

Example syntax (harness-side: written by the Claude lane for this fixture, never by the model; not operator-reviewed):
    {"call": "merge_line([0, 2, 0, 2])", "expect": "([4, 0, 0, 0], 4)"}
    {"call": "parse_board('2,0;0')", "raises": "ValueError"}
Calls must be one function call with literal arguments; values are Python literals, so tuple vs list is exact.
"""
import ast, hashlib, json
from pathlib import Path

SCHEMA = 'LEVIS_CODE_CORE_PROGRAM_1'
IMPORTABLE = {'math', 'itertools', 'functools', 'collections', 'string', 'random', 're', 'heapq', 'bisect', 'operator'}


class ContractError(ValueError):
    pass


def canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode('utf-8')).hexdigest()


def parse_signature(sig):
    """'def f(a, b=1):' -> the ast.FunctionDef of a stub, so a candidate's arguments can be compared exactly."""
    try:
        mod = ast.parse(sig.rstrip().rstrip(':') + ':\n    pass\n')
    except SyntaxError as e:
        raise ContractError(f'BAD_SIGNATURE:{sig!r}:{e.msg}') from None
    if len(mod.body) != 1 or not isinstance(mod.body[0], ast.FunctionDef):
        raise ContractError(f'BAD_SIGNATURE:{sig!r}')
    return mod.body[0]


def arg_shape(args):
    """The shape of a parameter list, ignoring names: how many of each kind, and the exact defaults.
    Every example and the glue call holes positionally, so `def merge_line(row)` is as good as `def merge_line(line)`;
    rejecting it would waste a slow model's attempt on a name."""
    return (len(args.posonlyargs), len(args.args), bool(args.vararg), len(args.kwonlyargs), bool(args.kwarg),
            tuple(ast.dump(d) for d in args.defaults), tuple(ast.dump(d) if d else None for d in args.kw_defaults))


def parse_call(call, known):
    """An example call must be name(literal, ...) with name a hole of this program. Returns (name, args, kwargs)."""
    try:
        node = ast.parse(call, mode='eval').body
    except SyntaxError as e:
        raise ContractError(f'BAD_EXAMPLE_CALL:{call!r}:{e.msg}') from None
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in known):
        raise ContractError(f'BAD_EXAMPLE_CALL:{call!r}: must call a hole of this program')
    try:
        args = [ast.literal_eval(a) for a in node.args]
        kwargs = {k.arg: ast.literal_eval(k.value) for k in node.keywords}
    except (ValueError, SyntaxError):
        raise ContractError(f'BAD_EXAMPLE_CALL:{call!r}: arguments must be literals') from None
    if any(k is None for k in kwargs):
        raise ContractError(f'BAD_EXAMPLE_CALL:{call!r}: no **kwargs')
    return node.func.id, args, kwargs


class Hole:
    def __init__(self, d, known):
        self.raw = d
        self.name = d['name']
        self.signature = d['signature'].strip()
        self.doc = d.get('doc', '').strip()
        self.examples = list(d.get('examples', []))
        self.held = list(d.get('held', []))
        self.deps = list(d.get('deps', []))
        self.pure = bool(d.get('pure', True))
        self.imports = sorted(d.get('imports', []))
        self.max_lines = int(d.get('max_lines', 60))
        stub = parse_signature(self.signature)
        if stub.name != self.name:
            raise ContractError(f'SIGNATURE_NAME_MISMATCH:{self.name}')
        self.args_shape = arg_shape(stub.args)
        if not self.examples:
            raise ContractError(f'NO_EXAMPLES:{self.name}')
        bad = set(self.imports) - IMPORTABLE
        if bad:
            raise ContractError(f'IMPORT_NOT_IMPORTABLE:{self.name}:{sorted(bad)}')
        for case in self.examples + self.held:
            if ('expect' in case) == ('raises' in case):
                raise ContractError(f'CASE_NEEDS_EXPECT_OR_RAISES:{self.name}:{case}')
            parse_call(case['call'], known)
            if 'expect' in case:
                try:
                    ast.literal_eval(case['expect'])
                except (ValueError, SyntaxError):
                    raise ContractError(f'BAD_EXPECT:{self.name}:{case["expect"]!r}') from None

    @property
    def contract_sha(self):
        """Identity of what is asked: changing a docstring, example or held check is a different contract."""
        keep = {k: self.raw.get(k) for k in ('name', 'signature', 'doc', 'examples', 'held', 'deps', 'pure', 'imports')}
        return sha(canon(keep))

    def stub_text(self, indent='    '):
        doc = '\n'.join((indent + line) if line else '' for line in self.doc.splitlines())
        return f'{self.signature}\n{indent}"""\n{doc}\n{indent}"""\n'


class Program:
    def __init__(self, d, base=None):
        if d.get('schema') != SCHEMA:
            raise ContractError('WRONG_SCHEMA')
        self.raw = d
        self.name = d['name']
        self.prelude = d.get('prelude', '')
        glue = d.get('glue_file')
        self.glue = (Path(base) / glue).read_text(encoding='utf-8') if glue else d.get('glue', '')
        names = [h['name'] for h in d['holes']]
        if len(set(names)) != len(names):
            raise ContractError('DUPLICATE_HOLE_NAMES')
        self.holes = []
        for h in d['holes']:
            hole = Hole(h, set(names))
            seen = {x.name for x in self.holes}
            missing = [dep for dep in hole.deps if dep not in seen]
            if missing:   # holes are filled in order; a dependency must be earlier, so there are no cycles
                raise ContractError(f'DEPENDENCY_NOT_EARLIER:{hole.name}:{missing}')
            self.holes.append(hole)
        self.by_name = {h.name: h for h in self.holes}

    @classmethod
    def load(cls, path):
        path = Path(path)
        return cls(json.loads(path.read_text(encoding='utf-8')), base=path.parent)

    def closure(self, hole):
        """All holes this hole can reach through deps, in program order (what must exist for its checks to run)."""
        need, stack = set(), list(hole.deps)
        while stack:
            n = stack.pop()
            if n not in need:
                need.add(n)
                stack.extend(self.by_name[n].deps)
        return [h for h in self.holes if h.name in need]

    @property
    def sha(self):
        return sha(canon({'raw': self.raw, 'glue_sha': sha(self.glue)}))

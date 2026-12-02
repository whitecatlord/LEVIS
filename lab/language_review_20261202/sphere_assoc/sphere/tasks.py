"""Load a public repair task (the 11-28 benchmark text format) into the repairer's shape.

Only the public part is read: the requirement text, the buggy function and the
public examples. Gold code and private cases are never needed or opened.
"""
import ast
import importlib.util
import json
import re
from pathlib import Path


class TaskError(ValueError):
    """A task file the repairer will not guess about. The message is a refusal code."""


def parse(text, task_id=None):
    m = re.search(r'Repair (\w+)\(', text)
    if not m:
        raise TaskError('TASK_HAS_NO_FUNCTION_NAME')
    name = m.group(1)
    if 'Buggy function:\n' not in text:
        raise TaskError('TASK_HAS_NO_BUGGY_FUNCTION')
    if 'Public examples:\n' not in text:
        raise TaskError('TASK_HAS_NO_PUBLIC_EXAMPLES')
    src = text.split('Buggy function:\n', 1)[1].split('\nPublic examples:', 1)[0].rstrip() + '\n'
    try:
        raw = json.loads(text.split('Public examples:\n', 1)[1].strip())
    except ValueError:
        raise TaskError('PUBLIC_EXAMPLES_NOT_JSON')
    try:
        fn = ast.parse(src).body[0]
    except (SyntaxError, IndexError):
        raise TaskError('BUGGY_SOURCE_DOES_NOT_PARSE')
    if not isinstance(fn, ast.FunctionDef) or fn.name != name:
        raise TaskError('BUGGY_SOURCE_IS_NOT_THE_NAMED_FUNCTION')
    if not isinstance(raw, list) or not raw:
        raise TaskError('TASK_HAS_NO_PUBLIC_EXAMPLES')
    params = [x.arg for x in fn.args.posonlyargs + fn.args.args]
    required = len(params) - len(fn.args.defaults)
    examples = []
    for ex in raw:
        if not isinstance(ex, dict) or not isinstance(ex.get('input'), dict) or not isinstance(ex.get('expected'), dict):
            raise TaskError('EXAMPLE_IS_MALFORMED')
        examples.append({'args': _positional(ex['input'], params, required), 'expected': ex['expected']})
    requirement = text.split('Buggy function:\n', 1)[0]
    return {'id': task_id, 'name': name, 'source': src, 'examples': examples, 'text': requirement}


def _positional(inp, params, required):
    """Arguments in the task's own order. The format is positional: Codex's 11-28 tasks name inputs
    differently from parameters (R02 'direction' for d, R03 'spawn' for spawn_mode), so a call by name
    could not work and the order is the contract (v1.1 behaviour, kept).

    v1.2 refuses only the self-contradicting case: an input named after a parameter but placed at
    another parameter's position. Order says one thing, the name says another; guessing either is wrong."""
    keys = list(inp)
    if not required <= len(keys) <= len(params):
        raise TaskError('EXAMPLE_ARGUMENT_COUNT_DOES_NOT_FIT')
    for i, k in enumerate(keys):
        if k in params and params.index(k) != i:
            raise TaskError('EXAMPLE_INPUT_ORDER_CONFLICTS_WITH_NAMES')
    return list(inp.values())


def project_globals(project_dir, name):
    """Namespace of the read-only module that defines `name`, so helpers like merge_line resolve.

    The module's own version of `name` is removed from the copy, so the candidate
    never silently falls back to it.
    """
    if not project_dir:
        return {}
    project_dir = Path(project_dir)
    import sys
    sys.path.insert(0, str(project_dir))
    try:
        for mod in ('game_logic', 'game'):
            path = project_dir / f'{mod}.py'
            if not path.exists():
                continue
            spec = importlib.util.spec_from_file_location(mod, path)
            m = importlib.util.module_from_spec(spec)
            sys.modules[mod] = m
            spec.loader.exec_module(m)
            if hasattr(m, name):
                ns = dict(vars(m))
                ns.pop(name, None)
                return ns
    finally:
        sys.path.remove(str(project_dir))
    return {}


def load(path, project_dir=None):
    path = Path(path)
    task = parse(path.read_text(encoding='utf-8'), path.stem)
    task['globals'] = project_globals(project_dir, task['name'])
    return task

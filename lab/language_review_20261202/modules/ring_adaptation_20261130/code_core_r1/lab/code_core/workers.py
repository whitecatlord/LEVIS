"""Workers: whatever proposes text. A worker never runs anything and is never trusted.

    complete(system, user, options) -> (text, meta)

LevisRuntimeWorker   LEVIS's own in-process llama.cpp runtime (lab/model_runtime, no Ollama), pinned by SHA-256
ReferenceWorker      replies with known-good functions from a reference file: proves the harness end to end
ScriptedWorker       replies from a list or a function: for tests
"""
import ast, hashlib, json, sys, threading
from pathlib import Path

# Code sampling defaults. repeat_penalty must be 1.0 for code: code repeats tokens on purpose (indentation, names),
# and the build loop's 1.05 pushes a small model away from writing the same variable name twice.
CODE_OPTIONS = dict(top_p=0.95, top_k=40, min_p=0.05, repeat_penalty=1.0, num_predict=384)


class ScriptedWorker:
    def __init__(self, replies):
        self.replies, self.calls = replies, []
        self.identity = {'kind': 'scripted'}

    def complete(self, system, user, options):
        self.calls.append({'system': system, 'user': user, 'options': dict(options)})
        if callable(self.replies):
            return self.replies(user, len(self.calls)), {'scripted': True}
        if not self.replies:
            return '', {'scripted': True, 'exhausted': True}
        return self.replies.pop(0), {'scripted': True}


class ReferenceWorker:
    """Answers each hole with the function of the same name from a reference .py file (harness-side, Claude lane;
    not operator-reviewed). Its answers are an answer key: they are never stored in the verified library (F5)."""

    def __init__(self, path):
        src = Path(path).read_text(encoding='utf-8')
        self.functions = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
        self.identity = {'kind': 'reference', 'file_sha256': hashlib.sha256(src.encode()).hexdigest()}

    def complete(self, system, user, options):
        for name, body in self.functions.items():
            if f'# Write this one:\ndef {name}(' in user or user.split('```python\n', 1)[-1].startswith(f'def {name}('):
                return f'```python\n{body}\n```', {'reference': name}
        return '', {'reference': None}


class LevisRuntimeWorker:
    """LEVIS's pinned local model, loaded in-process (no server, no network)."""

    def __init__(self, runtime_root, pin=None, ledger=None):
        root = Path(runtime_root).resolve()
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))   # lab/ is a namespace package: this adds lab.model_runtime beside lab.code_core
        from lab.model_runtime.runtime import LevisLocalRuntime, ReplyRefused
        self.ReplyRefused = ReplyRefused
        pin = Path(pin) if pin else root / 'app' / 'runtime' / 'LEVIS_MODEL_PIN.json'
        if not pin.is_file():
            raise FileNotFoundError(f'NO_MODEL_PIN: {pin} (run SETUP_LEVIS_RUNTIME.cmd in {root} first)')
        self.runtime = LevisLocalRuntime(pin, ledger_path=ledger)
        self.identity = None

    def prepare(self):
        self.runtime._load()   # hashes the weights before and after reading them into memory
        self.identity = dict(self.runtime.identity)
        return self.identity

    def complete(self, system, user, options):
        if self.identity is None:
            self.prepare()
        try:
            text, truncated, meta = self.runtime.chat(system, [{'role': 'user', 'content': user}], options, threading.Event())
        except self.ReplyRefused as e:
            return '', {'reply_refused': str(e)}
        return text, {'truncated': truncated, **(meta or {})}


def identity_sha(worker):
    return hashlib.sha256(json.dumps(getattr(worker, 'identity', None) or {}, sort_keys=True, default=str).encode()).hexdigest()

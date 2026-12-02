"""Append-only, hash-chained JSONL ledger. Any edit, deletion or reordering of a line is detected on load."""
import hashlib, json, os, time
from pathlib import Path


def canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


class LedgerTampered(ValueError):
    pass


class Ledger:
    def __init__(self, path):
        self.path, self.prev, self.seq, self.events = Path(path), '0' * 64, 0, []
        if self.path.exists():
            for n, line in enumerate(self.path.read_bytes().splitlines(), 1):
                try:
                    ev = json.loads(line)
                    body = {k: ev[k] for k in ('seq', 'prev', 'kind', 'data')}
                except (ValueError, KeyError):
                    raise LedgerTampered(f'LEDGER_TAMPERED:{self.path.name}:line {n}') from None
                if ev['seq'] != n or ev['prev'] != self.prev or hashlib.sha256(canon(body)).hexdigest() != ev['sha256']:
                    raise LedgerTampered(f'LEDGER_TAMPERED:{self.path.name}:line {n}')
                self.prev, self.seq = ev['sha256'], n
                self.events.append(ev)

    def add(self, kind, data):
        self.seq += 1
        body = {'seq': self.seq, 'prev': self.prev, 'kind': kind, 'data': data}
        ev = {**body, 'sha256': hashlib.sha256(canon(body)).hexdigest(), 'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('ab') as fh:
            fh.write(canon(ev) + b'\n')
            fh.flush()
            os.fsync(fh.fileno())
        self.prev = ev['sha256']
        self.events.append(ev)
        return ev

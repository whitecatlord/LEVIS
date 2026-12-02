"""Controller-side attempt budget across rounds. This stores history; it does not train weights."""
import hashlib
import json
from pathlib import Path


class Deferred(ValueError):pass


class FailureMemory:
    def __init__(self,path,limit=3):
        if type(limit) is not int or not 1<=limit<=3:raise ValueError('INVALID_BUDGET')
        self.path=Path(path);self.limit=limit

    def reserve(self,contract_sha,buggy):
        # Persist BEFORE calling the model: a crash does not refund a possibly dispatched attempt.
        key=hashlib.sha256((contract_sha+'\n'+buggy).encode()).hexdigest()
        self.path.parent.mkdir(parents=True,exist_ok=True)
        lock=self.path.with_suffix(self.path.suffix+'.lock')
        handle=lock.open('x')
        try:
            with handle:
                records=json.loads(self.path.read_text()) if self.path.exists() else []
                if not isinstance(records,list):raise ValueError('INVALID_MEMORY')
                used=sum(r['key']==key for r in records)
                if used>=self.limit:raise Deferred('DEFER_NO_NEW_EVIDENCE')
                records.append({'key':key,'ordinal':used+1,'state':'DISPATCH_RESERVED','authority_effect':'NONE'})
                tmp=self.path.with_suffix(self.path.suffix+'.pending')
                with tmp.open('x',encoding='utf-8') as stream:json.dump(records,stream,indent=2)
                tmp.replace(self.path)
        finally:
            lock.unlink()
        return key


class BudgetedWorker:
    """Drop-in complete-style worker, scoped to one frozen contract + source version."""
    def __init__(self,worker,memory,contract_sha,buggy):
        self.worker,self.memory,self.contract_sha,self.buggy=worker,memory,contract_sha,buggy
    def complete(self,system,user,options):
        self.memory.reserve(self.contract_sha,self.buggy)
        return self.worker.complete(system,user,options)

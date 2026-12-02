from pathlib import Path
import tempfile
import unittest
from failure_memory import FailureMemory,BudgetedWorker,Deferred


class Worker:
    def __init__(self):self.calls=0
    def complete(self,*args):self.calls+=1;return 'body',{}


class MemoryTests(unittest.TestCase):
    def test_restarting_round_cannot_refund_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'attempts.json';w=Worker()
            for _ in range(3):BudgetedWorker(w,FailureMemory(path),'contract','source').complete('s','u',{})
            with self.assertRaises(Deferred):BudgetedWorker(w,FailureMemory(path),'contract','source').complete('s','u',{})
            self.assertEqual(w.calls,3)
            FailureMemory(path).reserve('different contract','source')

    def test_changed_contract_or_source_starts_explicit_new_epoch(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=FailureMemory(Path(tmp)/'a.json',1)
            m.reserve('contract','source');m.reserve('new contract','source');m.reserve('contract','new source')

    def test_failed_model_call_still_costs_one_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=FailureMemory(Path(tmp)/'a.json',1)
            class Broken:
                def complete(self,*args):raise RuntimeError('request outcome uncertain')
            with self.assertRaises(RuntimeError):BudgetedWorker(Broken(),m,'c','s').complete('s','u',{})
            with self.assertRaises(Deferred):m.reserve('c','s')


if __name__=='__main__':unittest.main(verbosity=2)

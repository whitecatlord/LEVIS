import hashlib
import unittest
import compact_loop as L


class Worker:
    def __init__(self,replies):self.replies=list(replies);self.prompts=[]
    def complete(self,system,user,options):
        self.prompts.append(user);return self.replies.pop(0),{}


class CompactTests(unittest.TestCase):
    def setUp(self):
        self.bug='def f(x):\n    return x-1\n'
        self.h=L.C.make_hole('f',self.bug,[{'input':{'x':1},'expected':{'value':2}},
                            {'input':{'x':2},'expected':{'value':3}}],'Return x plus one.')

    def test_malformed_body_and_exact_error_survive_into_retry(self):
        w=Worker(['return BROKEN_SENTINEL (','return x+1'])
        r=L.propose(self.h,self.bug,w)
        self.assertEqual(r['status'],'PROPOSED');self.assertEqual(r['attempts'],2)
        self.assertIn('BROKEN_SENTINEL',w.prompts[1]);self.assertIn('SyntaxError',w.prompts[1])

    def test_one_counterexample_returned_without_full_test_dump(self):
        w=Worker(['return x-1','return x+1']);L.propose(self.h,self.bug,w)
        self.assertIn('One public refusal:',w.prompts[1]);self.assertNotIn('Traceback',w.prompts[1])

    def test_public_overfit_is_not_certified(self):
        w=Worker(['return {1:2,2:3}.get(x,0)']);r=L.propose(self.h,self.bug,w)
        self.assertEqual(r['status'],'PROPOSED');self.assertEqual(r['private_validation'],'NOT_EVALUATED')

    def test_duplicate_rejected_body_not_executed_twice(self):
        w=Worker(['return x-1','return x - 1','return x+1']);r=L.propose(self.h,self.bug,w)
        self.assertIn('DUPLICATE_REJECTED_BODY',r['trail'][1]['message']);self.assertEqual(r['status'],'PROPOSED')

    def test_controller_splices_one_function_without_model_search_strings(self):
        original='# header\n'+self.bug+'\ndef g():\n    return 99\n'
        h=hashlib.sha256(original.encode()).hexdigest()
        preview=L.proposal_diff(original,'f','def f(x):\n    return x+1\n',h)
        self.assertIn('def g():\n    return 99',preview['source']);self.assertIn('# header',preview['source'])
        self.assertEqual(preview['authority_effect'],'NONE')

    def test_stale_target_or_signature_change_refused(self):
        h=hashlib.sha256(self.bug.encode()).hexdigest()
        with self.assertRaises(ValueError):L.proposal_diff(self.bug+'\n','f','def f(x): return x+1',h)
        with self.assertRaises(ValueError):L.proposal_diff(self.bug,'f','def f(x,y): return x+y',h)

    def test_no_unbounded_retry(self):
        w=Worker(['return 0']*3);r=L.propose(self.h,self.bug,w)
        self.assertEqual(r['status'],'UNRESOLVED');self.assertEqual(r['attempts'],3)
        with self.assertRaises(ValueError):L.propose(self.h,self.bug,w,4)


if __name__=='__main__':unittest.main(verbosity=2)

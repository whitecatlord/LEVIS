import unittest
from controller import make_hole
from levis_adapter import propose


class Worker:
    def __init__(self,reply):self.reply=reply;self.calls=[]
    def complete(self,system,user,options):
        self.calls.append((system,user,options));return self.reply,{}


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.h=make_hole('f','def f(x):\n return x-1\n',[{'input':{'x':1},'expected':{'value':2}}],'Add one.')
        self.good={'rank':1,'source':'def f(x):\n return x+1\n'}

    def test_single_is_proposal_without_model_or_private_certification(self):
        w=Worker('bad');r=propose(self.h,'public',{'verdict':'SINGLE','candidates':[self.good]},w)
        self.assertEqual(w.calls,[]);self.assertEqual(r['status'],'PROPOSED')
        self.assertEqual(r['private_validation'],'NOT_EVALUATED');self.assertEqual(r['authority_effect'],'NONE')

    def test_existing_worker_complete_interface_can_choose(self):
        w=Worker('1');r=propose(self.h,'public',{'verdict':'AMBIGUOUS','candidates':[self.good,{'rank':2,'source':'def f(x): return 0'}]},w)
        self.assertEqual(r['status'],'PROPOSED');self.assertEqual(len(w.calls),1)

    def test_none_routes_to_body_then_public_gate(self):
        w=Worker('return x+1');r=propose(self.h,'public',{'verdict':'NONE','candidates':[]},w)
        self.assertEqual(r['status'],'PROPOSED');self.assertEqual(len(w.calls),1)

    def test_invalid_choice_stays_unresolved(self):
        w=Worker('99');r=propose(self.h,'public',{'verdict':'AMBIGUOUS','candidates':[self.good,self.good]},w)
        self.assertEqual(r['status'],'UNRESOLVED');self.assertIsNone(r['source'])

    def test_inconsistent_ring_metadata_refused(self):
        with self.assertRaises(ValueError):propose(self.h,'public',{'verdict':'SINGLE','candidates':[]},Worker('1'))


if __name__=='__main__':unittest.main(verbosity=2)

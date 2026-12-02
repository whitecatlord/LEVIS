import unittest
import controller as C


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.h=C.make_hole('f','def f(x):\n    return x-1\n',[
            {'input':{'x':1},'expected':{'value':2,'unchanged':True}},
            {'input':{'x':2},'expected':{'value':3,'unchanged':True}}],'Return x plus one.')

    def test_choice_is_bounded_and_never_executes_text(self):
        self.assertEqual(C.choice(' 2\n',3),1)
        for text in ['0','-1','4','1 or 2','1\nprint(2)','True','```1```']:
            with self.subTest(text=text),self.assertRaises(ValueError):C.choice(text,3)

    def test_body_wraps_under_controller_signature_and_passes(self):
        code=C.wrap_body('    return x + 1',self.h)
        self.assertTrue(C.public_gate(code,self.h)[0]['ok'])

    def test_body_cannot_override_structure_or_reach_files(self):
        for body in ['def f(x):\n return 2','import os\nreturn 2','return open("file").read()','return x.__class__','']:
            with self.subTest(body=body),self.assertRaises((ValueError,SyntaxError)):C.wrap_body(body,self.h)

    def test_public_pass_is_not_private_grade(self):
        code=C.wrap_body('return {1:2,2:3}.get(x,0)',self.h)
        self.assertTrue(C.public_gate(code,self.h)[0]['ok'])
        self.assertFalse(C.private_grade(code,self.h,[{'input':{'x':10},'expected':{'value':11}}])['pass'])

    def test_private_score_has_no_case_contents(self):
        grade=C.private_grade('def f(x):\n    return x-1\n',self.h,[{'input':{'x':918273},'expected':{'value':918274}}])
        self.assertEqual(grade['first_failing_category'],'VALUE')
        self.assertNotIn('918273',str(grade));self.assertNotIn('918274',str(grade))

    def test_prompts_receive_public_material_only(self):
        self.assertNotIn('held',C.body_prompt(self.h))
        p=C.chooser_prompt('PUBLIC TASK',[{'source':'def f(x): return x+1'},{'source':'def f(x): return x-1'}])
        self.assertIn('Candidate 2:',p)
        with self.assertRaises(ValueError):C.chooser_prompt('task',[{'source':'x'}]*6)


if __name__=='__main__':unittest.main(verbosity=2)

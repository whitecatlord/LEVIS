import copy
import json
from pathlib import Path
import tempfile
import unittest
import mirror as M


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root/'core.txt').write_text('reference v1')

    def packet(self, side='Codex', expected='MATCH', confidence=0.9, **kw):
        args = dict(root=self.root, side=side, anchors={'core': 'core.txt'}, direction='Recheck the current reference.',
                    predictions={'core': {'expected': expected, 'confidence': confidence, 'reason': 'Expected unchanged.'}},
                    uncertainty=['Shared bytes do not prove correct behavior.'])
        args.update(kw)
        return M.snapshot(**args)

    def test_agreement_never_establishes_truth_or_independence(self):
        p = self.packet()
        r = M.compare(p, p)
        self.assertEqual(r['context'], 'SHARED')
        self.assertEqual(r['truth'], 'NOT_ESTABLISHED')
        self.assertEqual(r['independent_validation'], 'NOT_ESTABLISHED')
        self.assertEqual(r['authority_effect'], 'NONE')

    def test_same_stale_references_still_fail_observation(self):
        a, b = self.packet(), self.packet('LEVIS')
        (self.root/'core.txt').write_text('changed')
        self.assertEqual(M.compare(a,b)['context'], 'SHARED')
        observation = M.observe(self.root, a)
        self.assertEqual(observation['hits'], 0)
        self.assertEqual(observation['rows'][0]['state'], 'MISMATCH')

    def test_mismatch_and_missing_landmark_are_retained(self):
        a = self.packet()
        (self.root/'core.txt').write_text('v2')
        b = self.packet('LEVIS')
        self.assertEqual(M.compare(a,b)['residue'][0]['kind'], 'POSITION_MISMATCH')
        (self.root/'other.txt').write_text('extra')
        c = self.packet('LEVIS', anchors={'other':'other.txt'}, predictions={'other':b['predictions']['core']})
        self.assertEqual(sum(x['kind']=='MISSING_LANDMARK' for x in M.compare(a,c)['residue']),2)

    def test_lost_file_is_not_a_successful_match(self):
        p = self.packet()
        (self.root/'core.txt').unlink()
        r = M.observe(self.root,p)
        self.assertEqual(r['rows'][0]['state'],'MISSING')
        self.assertEqual(r['hits'],0)
        with self.assertRaises(ValueError): self.packet()

    def test_confident_wrong_forecast_scores_worse_than_cautious_wrong(self):
        sure, cautious = self.packet(confidence=1), self.packet(confidence=0.2)
        (self.root/'core.txt').write_text('changed')
        self.assertGreater(M.observe(self.root,sure)['mean_binary_brier'],M.observe(self.root,cautious)['mean_binary_brier'])

    def test_forecast_difference_is_not_silently_averaged(self):
        r = M.compare(self.packet(),self.packet('LEVIS',expected='MISSING'))
        self.assertIn('PREDICTION_DIFFERENCE',[x['kind'] for x in r['residue']])

    def test_packet_tamper_and_authority_escalation_refused(self):
        a = self.packet(); a['position']['core']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'CONTENT_CHANGED'): M.observe(self.root,a)
        a = self.packet(); a['authority_effect']='EXECUTE'; a['id']=M.digest({k:v for k,v in a.items() if k!='id'})
        with self.assertRaisesRegex(ValueError,'AUTHORITY'): M.validate(a)

    def test_prediction_and_uncertainty_validation(self):
        for c in [True,-0.1,1.1,float('nan'),float('inf')]:
            with self.subTest(c=c),self.assertRaises(ValueError): self.packet(confidence=c)
        with self.assertRaises(ValueError): self.packet(uncertainty=[])
        with self.assertRaises(ValueError): self.packet(predictions={})

    def test_path_traversal_absolute_and_windows_paths_refused(self):
        for rel in ['../core.txt','/core.txt','C:/core.txt','a\\core.txt','./core.txt']:
            with self.subTest(rel=rel),self.assertRaises(ValueError): M.anchored_path(self.root,rel)

    def test_symlink_refused_when_creation_is_available(self):
        try: (self.root/'alias').symlink_to(self.root/'core.txt')
        except OSError as e: self.skipTest('Windows symlink privilege unavailable: '+str(e))
        with self.assertRaisesRegex(ValueError,'LINK'): M.anchored_path(self.root,'alias')

    def test_revision_retains_parent_and_does_not_replace_history(self):
        a=self.packet(); M.write(self.root/'first.json',a)
        b=self.packet(parent=a)
        self.assertEqual(b['parent_id'],a['id'])
        with self.assertRaises(FileExistsError): M.write(self.root/'first.json',b)
        self.assertEqual(M.read(self.root/'first.json'),a)
        with self.assertRaises(ValueError): self.packet('Other',parent=a)

    def test_text_in_packets_remains_inert(self):
        marker=self.root/'executed'
        attack=f'__import__("pathlib").Path({str(marker)!r}).touch()'
        p=self.packet(direction=attack,uncertainty=[attack])
        M.write(self.root/'packet.json',p)
        M.compare(M.read(self.root/'packet.json'),p); M.observe(self.root,p)
        self.assertFalse(marker.exists())


if __name__=='__main__': unittest.main(verbosity=2)

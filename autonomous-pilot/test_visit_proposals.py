import copy,tempfile,unittest,hashlib
from pathlib import Path
from private_registry import PrivateRegistry,timestamp
from private_evidence import PrivateEvidence
from visit_proposals import propose
from test_private_registry import fixture
from test_private_evidence import event,package

class VisitProposals(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.r=PrivateRegistry(p/'r.sqlite');self.m=fixture();self.v=self.m['visits'][0];self.m['visits']=[self.v];self.r.append(self.m);self.e=PrivateEvidence(p/'e.sqlite',self.r);self.scope={self.v['id']}
    def tearDown(self):self.tmp.cleanup()
    def runplan(self,now='2027-06-13T00:00:00Z',cadence=7,horizon=14,fields=('DEMO-A',)):
        return propose(self.r,self.e,2027,now,cadence,horizon,fields)
    def complete(self,review=True):
        for i,s in enumerate(self.v['sites']):
            ids=[]
            for j,t in enumerate(s['tasks']):
                x=event(self.m,self.v,f'P{i}-{j}',site=i,task=t);self.e.ingest(package(x),'technician',self.scope);ids.append(x['id'])
            if review:
                x=event(self.m,self.v,f'R{i}',kind='review',site=i)|{'note':'Synthetic professional review','evidenceIds':ids};self.e.ingest(package(x),'owner',self.scope)
    def test_incomplete_not_replaced(self):
        self.assertEqual(self.runplan()['rows'][0]['state'],'review_existing_visit');self.assertIsNone(self.runplan()['draft_snapshot'])
    def test_future_not_duplicated(self):
        self.assertEqual(self.runplan(now='2027-06-11T00:00:00Z')['rows'][0]['state'],'existing_future_visit')
    def test_complete_but_unreviewed(self):
        self.complete(False);self.assertEqual(self.runplan()['rows'][0]['state'],'review_evidence')
    def test_draft_clearance_and_determinism(self):
        self.complete();a=self.runplan();self.assertEqual(a,self.runplan());self.assertEqual(a['rows'][0]['state'],'proposed_hold')
        v=a['draft_snapshot']['visits'][0];self.assertFalse(v['safe']);self.assertIsNone(v['clearanceSource']);self.assertIsNone(v['entryValidUntil']);self.assertEqual(v['sites'],self.v['sites']);self.assertEqual(v['due'],'2027-06-19T12:00:00+00:00')
        self.assertEqual(self.r.verify()['visits'],1)
        self.assertEqual(len(a['draft_snapshot']['fields']),3)
    def test_does_not_modify_any_source(self):
        self.complete();before=[p.read_bytes() for p in (self.r.path,self.e.path)];self.runplan();self.assertEqual(before,[p.read_bytes() for p in (self.r.path,self.e.path)])
    def test_horizon(self):
        self.complete();self.assertEqual(self.runplan(horizon=1)['rows'][0]['state'],'outside_horizon')
    def test_open_help_blocks_next_visit(self):
        self.complete();self.e.ingest(package(event(self.m,self.v,'H1',kind='help')),'technician',self.scope);self.assertEqual(self.runplan()['rows'][0]['state'],'review_existing_visit')
    def test_new_geometry_does_not_copy_old_sites(self):
        self.complete();m=fixture();m['snapshotId']='NEW';m['fields'][0]['geometryVersion']='new';m['visits']=[];self.r.append(m);self.assertEqual(self.runplan()['rows'][0]['state'],'needs_sampling_plan')
    def test_unknown_or_wrong_year_rejected(self):
        with self.assertRaises(ValueError):self.runplan(fields=('unknown',))
        with self.assertRaises(ValueError):self.runplan(cadence=0)
    def test_year_rollover_requires_review(self):
        self.complete();self.assertEqual(self.runplan(now='2028-01-01T00:00:00Z')['rows'][0]['state'],'needs_crop_year_review')
if __name__=='__main__':unittest.main(verbosity=2)

import copy,datetime,tempfile,unittest
from pathlib import Path
from private_registry import PrivateRegistry,timestamp
from private_evidence import PrivateEvidence,EvidenceError
from private_recovery import recover,LOCAL
from private_backup import create,verify
from visit_proposals import propose
from test_private_registry import fixture
from test_private_evidence import event,package

class NoTarget(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.r=PrivateRegistry(self.dir/'r.sqlite');self.m=fixture();self.v=self.m['visits'][0];self.v['sites']=self.v['sites'][:1];self.m['visits']=[self.v];self.r.append(self.m);self.a=PrivateEvidence(self.dir/'a.sqlite',self.r);self.scope={self.v['id']};self.p=event(self.m,self.v,'P1');self.n=event(self.m,self.v,'N1');self.n={k:v for k,v in self.n.items() if k not in ('task','photo','quality')};self.n.update(type='no_target',groundId='P1',reason='no_distinct_target_visible');self.review=event(self.m,self.v,'R1',kind='review')|{'note':'Reviewed ground image and operator report; no field-wide conclusion','evidenceIds':['P1','N1']}
    def tearDown(self):self.tmp.cleanup()
    def put(self,e,role='technician',scope=None):return self.a.ingest(package(e),role,self.scope if scope is None else scope)
    def pages(self,role):
        out=[];q={}
        for _ in range(20):
            r=self.a.page(role,self.scope,**q);out+=r['events']
            if r['done']:return out
            q={k:r[k] for k in ('phase','after','upper')}
        self.fail('nonterminating replay')
    def test_complete_no_subject_outcome_and_owner_review(self):
        self.put(self.p);self.assertEqual(self.put(self.n),1);self.assertEqual(self.put(self.n),0)
        with self.assertRaises(EvidenceError):self.put(self.review)
        self.put(self.review,'owner');self.assertEqual(self.pages('technician'),[self.p,self.n]);self.assertEqual(self.pages('owner'),[self.p,self.n,self.review]);self.assertEqual(self.a.verify(),{'events':3,'photos':1})
        plan=propose(self.r,self.a,2027,'2027-06-13T00:00:00Z',7,14,['DEMO-A']);self.assertEqual(plan['rows'][0]['state'],'proposed_hold')
    def test_missing_or_invalid_ground_rejected(self):
        with self.assertRaises(EvidenceError):self.put(self.n)
        self.put(self.p)
        with self.assertRaises(EvidenceError):self.put({**self.n,'groundId':'wrong'})
        with self.assertRaises(EvidenceError):self.put({**self.n,'reason':'weed_free'})
        with self.assertRaises(EvidenceError):self.put(self.n,scope=set())
    def test_current_location_and_recency_required(self):
        self.put(self.p)
        with self.assertRaises(EvidenceError):self.put({**self.n,'location':{**self.n['location'],'accuracy':40}})
        with self.assertRaises(EvidenceError):self.put({**self.n,'at':'2027-06-12T13:00:00Z','location':{**self.n['location'],'timestamp':timestamp('2027-06-12T13:00:00Z')*1000}})
    def test_duplicate_and_later_photo_preserved(self):
        self.put(self.p);self.put(self.n)
        with self.assertRaises(EvidenceError):self.put({**self.n,'id':'N2'})
        other=event(self.m,self.v,'P2',task='whole');self.put(other);self.assertEqual(self.a.verify(),{'events':3,'photos':2})
        self.assertIn(self.n,self.pages('technician'));self.assertIn(other,self.pages('technician'))
    def test_review_must_include_ground(self):
        self.put(self.p);self.put(self.n)
        with self.assertRaises(EvidenceError):self.put({**self.review,'evidenceIds':['N1']},'owner')
        self.put(self.review,'owner')
    def test_unsorted_device_recovery_and_backup(self):
        before=self.a.path.read_bytes();scopes={'owner':list(self.scope),'technician':list(self.scope)};history={x['visit']['id']:x for x in self.r.assignment_bundle(self.scope)['assignments']};x={'format':LOCAL,'profile':{'id':'profile','role':'technician','instanceId':self.r.identity(),'active':list(self.scope),'history':history},'events':[self.n,self.p]}
        p=self.dir/'recovered.sqlite';out=recover(self.r,self.a,x,p,scopes);self.assertEqual(out['counts'],{'events':2,'photos':1});self.assertEqual(before,self.a.path.read_bytes());b=self.dir/'backup';self.assertEqual(create(self.r,PrivateEvidence(p,self.r),b),verify(b))
if __name__=='__main__':unittest.main(verbosity=2)

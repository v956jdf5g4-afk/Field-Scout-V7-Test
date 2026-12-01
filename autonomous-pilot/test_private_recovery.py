import copy,tempfile,unittest
from pathlib import Path
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence,EvidenceError
from private_recovery import recover,LOCAL
from private_backup import create,verify
from private_monitor import PrivateMonitor
from test_private_registry import fixture
from test_private_evidence import event,package
from test_private_monitor import pairs
class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=PrivateRegistry(self.root/'registry.sqlite');self.m=fixture();self.r.append(self.m);self.a=PrivateEvidence(self.root/'evidence.sqlite',self.r);self.v=self.m['visits'][0];self.scopes={'owner':[v['id'] for v in self.m['visits']],'technician':[self.v['id']]};hist={x['visit']['id']:x for x in self.r.assignment_bundle(self.scopes['technician'])['assignments']};self.export={'format':LOCAL,'profile':{'id':'profile','role':'technician','instanceId':self.r.identity(),'active':self.scopes['technician'],'history':hist},'events':[event(self.m),event(self.m,ident='H1',kind='help')]}
    def tearDown(self):self.tmp.cleanup()
    def test_recovery_adds_unsynced_without_touching_original(self):
        self.a.ingest(package(self.export['events'][0]),'technician',set(self.scopes['technician']));before=self.a.path.read_bytes();dst=self.root/'recovered.sqlite';out=recover(self.r,self.a,self.export,dst,self.scopes);self.assertEqual((out['added'],out['already_archived'],out['counts']),(1,1,{'events':2,'photos':1}));self.assertEqual(self.a.path.read_bytes(),before)
        with self.assertRaises(EvidenceError):recover(self.r,self.a,self.export,dst,self.scopes)
    def test_reject_role_scope_and_changed_assignment(self):
        for change in ('role','scope','assignment'):
            x=copy.deepcopy(self.export);scope=copy.deepcopy(self.scopes)
            if change=='role':x['profile']['role']='technician';x['events'].append(event(self.m,ident='R1',kind='review')|{'note':'Fake','evidenceIds':['E1']})
            if change=='scope':scope['technician']=[]
            if change=='assignment':x['profile']['history'][self.v['id']]['visit']['crop']='Different'
            p=self.root/(change+'.sqlite')
            with self.assertRaises(EvidenceError):recover(self.r,self.a,x,p,scope)
            self.assertFalse(p.exists())
    def test_cached_resolution_not_elevated(self):
        z=event(self.m,ident='Z1',kind='resolved')|{'target':'H1'};x=copy.deepcopy(self.export);x['events'].append(z)
        with self.assertRaises(EvidenceError):recover(self.r,self.a,x,self.root/'incomplete.sqlite',self.scopes)
        self.assertEqual(self.a.verify(),{'events':0,'photos':0});self.a.ingest(package(x['events'][1]),'technician',set(self.scopes['technician']));self.a.ingest(package(z),'owner',set(self.scopes['owner']));out=recover(self.r,self.a,x,self.root/'complete.sqlite',self.scopes);self.assertEqual((out['added'],out['already_archived']),(1,2))
    def test_device_bound_recovery_requires_explicit_scope(self):
        x=copy.deepcopy(self.export);x['profile']['deviceId']='D-TEST';dst=self.root/'device-recovered.sqlite'
        with self.assertRaises(EvidenceError):recover(self.r,self.a,x,dst,self.scopes)
        with self.assertRaises(EvidenceError):recover(self.r,self.a,x,dst,self.scopes,device_scope=[])
        out=recover(self.r,self.a,x,dst,self.scopes,device_scope=[self.v['id']]);self.assertEqual(out['added'],2)
    def test_three_store_backup(self):
        key=pairs(self.a,self.m,self.v);mon=PrivateMonitor(self.a,self.root/'monitor.sqlite');mon.apply({'id':'R1','track':'T1','action':'register','pair':key,'marker':'M1','same_plant_views':True,'permission_and_placement':True},'technician',set(self.scopes['technician']));before=[x.read_bytes() for x in (self.r.path,self.a.path,mon.path)];dest=self.root/'bundle';result=create(self.r,self.a,dest,mon);self.assertEqual(result['counts']['monitor'],{'tracks':1,'events':1,'active':1});self.assertEqual(verify(dest),result);self.assertEqual([x.read_bytes() for x in (self.r.path,self.a.path,mon.path)],before)
        with (dest/'monitor.sqlite3').open('ab') as f:f.write(b'corrupt')
        with self.assertRaises(ValueError):verify(dest)
if __name__=='__main__':unittest.main(verbosity=2)

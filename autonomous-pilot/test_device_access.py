import json,tempfile,time,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from device_access import DeviceAccess
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from test_private_registry import fixture
from test_private_evidence import event,package
from test_private_monitor import pairs

class DeviceCredentials(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=PrivateRegistry(self.root/'r.sqlite');self.m=fixture();self.r.append(self.m);self.a=PrivateEvidence(self.root/'e.sqlite',self.r);self.mon=PrivateMonitor(self.a,self.root/'m.sqlite');self.d=DeviceAccess(self.root/'d.sqlite',self.r);self.v1,self.v2=self.m['visits'][:2];self.scopes={'owner':{v['id'] for v in self.m['visits']},'technician':{self.v1['id'],self.v2['id']}};self.now=time.time()
    def tearDown(self):self.tmp.cleanup()
    def issue(self,role='technician',visits=None,**kw):return self.d.issue(role,visits if visits is not None else [self.v1['id']],self.scopes[role],**kw)
    def test_secret_scope_expiry_and_reopen(self):
        x=self.issue(now=self.now,hours=1);token=x['token'];self.assertNotIn(token.encode(),self.d.path.read_bytes());self.assertNotIn(token,json.dumps(self.d.inventory()));d=DeviceAccess(self.d.path,self.r,read_only=True);self.assertEqual(d.authenticate(token,self.scopes,self.now),('technician',frozenset({self.v1['id']}),x['deviceId']));self.assertIsNone(d.authenticate(token,self.scopes,self.now+3600));self.assertIsNone(d.authenticate(token,self.scopes,self.now-1));self.assertEqual(d.verify(),{'credentials':1})
    def test_revocation_persists_and_ceiling(self):
        x=self.issue();y=self.issue(visits=[self.v2['id']]);d=DeviceAccess(self.d.path,self.r,read_only=True);self.assertEqual(d.authenticate(x['token'],{'owner':self.scopes['owner'],'technician':set()})[1],frozenset());self.d.revoke(x['deviceId']);self.d.revoke(x['deviceId']);self.assertIsNone(d.authenticate(x['token'],self.scopes));self.assertIsNotNone(d.authenticate(y['token'],self.scopes));self.assertTrue(self.d.inventory()[0]['revoked'])
    def test_renewal_retains_device_and_replaces_token(self):
        a=self.issue(now=self.now,hours=1);b=self.d.renew(a['deviceId'],self.scopes,hours=1,now=self.now+3601);self.assertEqual(a['deviceId'],b['deviceId']);self.assertNotEqual(a['token'],b['token']);self.assertIsNone(self.d.authenticate(a['token'],self.scopes,self.now+3601));self.assertEqual(self.d.authenticate(b['token'],self.scopes,self.now+3601)[2],a['deviceId']);self.assertEqual(self.d.verify(),{'credentials':2});self.d.revoke(a['deviceId']);self.assertIsNone(self.d.authenticate(b['token'],self.scopes,self.now+3601))
        with self.assertRaises(ValueError):self.d.renew(a['deviceId'],self.scopes,now=self.now+3602)
    def test_renewal_cannot_extend_scope(self):
        a=self.issue();withheld={'owner':self.scopes['owner'],'technician':set()}
        with self.assertRaises(ValueError):self.d.renew(a['deviceId'],withheld)
        self.assertIsNotNone(self.d.authenticate(a['token'],self.scopes))
    def test_explicit_scope_update_preserves_grant_history(self):
        a=self.issue();b=self.d.renew(a['deviceId'],self.scopes,visits=[self.v2['id']]);self.assertEqual(b['deviceId'],a['deviceId']);self.assertEqual(self.d.authenticate(b['token'],self.scopes)[1],{self.v2['id']});self.assertIsNone(self.d.authenticate(a['token'],self.scopes));self.assertEqual([x['visits'] for x in self.d.inventory()],[[self.v1['id']],[self.v2['id']]]);self.assertEqual(self.d.verify(),{'credentials':2})
        with self.assertRaises(ValueError):self.d.renew(a['deviceId'],self.scopes,visits=['unknown'])
    def test_invalid_grants(self):
        for kw in ({'visits':['unknown']},{'visits':[]},{'hours':0},{'hours':169},{'visits':[self.v1['id'],self.v1['id']]}):
            with self.assertRaises(ValueError):self.issue(**kw)
        self.assertIsNone(self.d.authenticate('shared-token',self.scopes))
    def test_registry_mismatch_and_preservation(self):
        other=PrivateRegistry(self.root/'other.sqlite');m=fixture();m['snapshotId']='OTHER';other.append(m);before=self.d.path.read_bytes()
        with self.assertRaises(ValueError):DeviceAccess(self.d.path,other,read_only=True)
        self.assertEqual(self.d.path.read_bytes(),before)
    def test_private_http_scope_and_revocation(self):
        tech1=self.issue();tech2=self.issue(visits=[self.v2['id']]);owner=self.issue('owner');self.a.ingest(package(event(self.m,self.v2,'OTHER-PHOTO')),'technician',{self.v2['id']});pair=pairs(self.a,self.m,self.v2);self.mon.apply({'id':'C1','track':'T1','action':'register','pair':pair,'marker':'M1','same_plant_views':True,'permission_and_placement':True},'technician',{self.v2['id']})
        s=make_server(None,'shared-owner','shared-tech',assignment_registry=self.r,assignment_scopes=self.scopes,private_evidence=self.a,private_monitor=self.mon,device_access=DeviceAccess(self.d.path,self.r,read_only=True));th=threading.Thread(target=s.serve_forever,daemon=True);th.start();base=f'http://127.0.0.1:{s.server_port}'
        def req(path,token,body=None):
            data=json.dumps(body).encode() if body is not None else None
            with urllib.request.urlopen(urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token},data=data),timeout=5) as res:return json.load(res)
        def denied(path,token,code,body=None):
            with self.assertRaises(urllib.error.HTTPError) as err:req(path,token,body)
            self.assertEqual(err.exception.code,code)
        try:
            for key in ('shared-owner','shared-tech'):denied('/api/assignments',key,401)
            x=req('/api/assignments',tech1['token']);self.assertEqual(x['deviceId'],tech1['deviceId']);self.assertEqual([a['visit']['id'] for a in x['assignments']],[self.v1['id']]);self.assertEqual(req('/api/private/page',tech1['token'])['events'],[]);self.assertEqual(req('/api/private/monitor',tech1['token'])['tracks'],[])
            denied('/api/private/monitor/photo/'+self.v2['id']+'-whole',tech1['token'],404)
            denied('/api/private/event',tech1['token'],400,package(event(self.m,self.v2,'FORGED')))
            denied('/api/private/sampling-draft?visit='+self.v2['id']+'&count=2&seed=SEED&due=2027-06-22T12%3A00%3A00Z',owner['token'],409)
            self.assertEqual(len(req('/api/private/monitor',tech2['token'])['tracks']),1)
            self.d.revoke(tech1['deviceId']);denied('/api/assignments',tech1['token'],401);denied('/api/private/event',tech1['token'],401,package(event(self.m,self.v1,'AFTER-REVOKE')));self.assertEqual(req('/api/assignments',tech2['token'])['deviceId'],tech2['deviceId'])
        finally:s.shutdown();s.server_close();th.join()
if __name__=='__main__':unittest.main(verbosity=2)

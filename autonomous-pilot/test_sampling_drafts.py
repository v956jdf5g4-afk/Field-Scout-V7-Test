import copy,json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from archive import make_server
from private_registry import PrivateRegistry,validate_manifest,FORMAT
from private_evidence import PrivateEvidence
from sampling_drafts import build_draft
from test_private_registry import fixture

class SamplingDrafts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name);self.r=PrivateRegistry(root/'registry.sqlite');self.m=fixture();self.r.append(self.m);self.e=PrivateEvidence(root/'evidence.sqlite',self.r);self.v=self.m['visits'][0];self.scope={self.v['id']}
    def tearDown(self):self.tmp.cleanup()
    def draft(self,**kw):
        args=dict(registry=self.r,allowed=self.scope,visit_id=self.v['id'],count=5,seed='PLAN1',due='2027-06-20T12:00:00Z');args.update(kw);return build_draft(**args)
    def test_complete_draft_is_held_read_only_reproducible(self):
        before=[p.read_bytes() for p in (self.r.path,self.e.path)];a=self.draft();self.assertEqual(a,self.draft());v=a['draft_visit'];self.assertIsNotNone(v);self.assertFalse(v['safe']);self.assertIsNone(v['clearanceSource']);self.assertIsNone(v['entryValidUntil']);self.assertEqual(v['geometryVersion'],self.v['geometryVersion']);self.assertEqual(len(v['sites']),5);self.assertNotIn('DEMO-B',json.dumps(a));self.assertEqual(before,[p.read_bytes() for p in (self.r.path,self.e.path)])
        self.assertEqual(self.r.verify()['visits'],len(self.m['visits']))
    def test_scope_and_settings(self):
        for kwargs in ({'allowed':set()},{'visit_id':self.m['visits'][1]['id']},{'count':31},{'seed':'bad seed'},{'due':'2028-06-20T12:00:00Z'}):
            with self.assertRaises(ValueError):self.draft(**kwargs)
    def test_old_geometry_rejected(self):
        m=copy.deepcopy(self.m);m['snapshotId']='NEW';m['fields'][0]['geometryVersion']='NEW';m['visits']=[];self.r.append(m)
        with self.assertRaises(ValueError):self.draft()
    def test_partial_layout_not_assignable(self):
        a=self.draft(count=30,spacing_m=1000);self.assertEqual(a['layout']['status'],'insufficient_eligible_points');self.assertIsNone(a['draft_visit'])
    def test_http_owner_only(self):
        s=make_server(None,'owner','tech',assignment_registry=self.r,assignment_scopes={'owner':self.scope,'technician':self.scope},private_evidence=self.e);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();base=f'http://127.0.0.1:{s.server_port}';url=base+'/api/private/sampling-draft?visit='+self.v['id']+'&count=3&seed=PLAN1&due=2027-06-20T12%3A00%3A00Z'
        def get(token=None,u=url):
            return urllib.request.urlopen(urllib.request.Request(u,headers={'Authorization':'Bearer '+token} if token else {}),timeout=10)
        try:
            for token,code in ((None,401),('tech',403)):
                with self.assertRaises(urllib.error.HTTPError) as x:get(token)
                self.assertEqual(x.exception.code,code)
            with get('owner') as r:
                a=json.load(r);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertFalse(a['draft_visit']['safe']);self.assertEqual(a['layout']['generated_count'],3)
            with self.assertRaises(urllib.error.HTTPError):get('owner',url.replace(self.v['id'],self.m['visits'][1]['id']))
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

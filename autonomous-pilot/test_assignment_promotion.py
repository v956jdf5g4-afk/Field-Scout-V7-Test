import copy, json, tempfile, unittest
from pathlib import Path
from assignment_promotion import prepare, ACK
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from private_backup import create, verify
from test_private_registry import fixture
from test_private_monitor import pairs
from sampling_drafts import build_draft
from backup_bundle import sha

class Promotion(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=PrivateRegistry(self.root/'r.sqlite');self.manifest=fixture();self.r.append(self.manifest);self.e=PrivateEvidence(self.root/'e.sqlite',self.r);self.m=PrivateMonitor(self.e,self.root/'m.sqlite');self.v=self.manifest['visits'][0];self.scope={'owner':[v['id'] for v in self.manifest['visits']],'technician':[self.v['id']]};key=pairs(self.e,self.manifest,self.v);self.m.apply({'id':'C1','track':'T1','action':'register','marker':'M1','pair':key,'same_plant_views':True,'permission_and_placement':True},'technician',{self.v['id']});self.backup=self.root/'backup';create(self.r,self.e,self.backup,self.m);self.draft=build_draft(self.r,set(self.scope['owner']),self.v['id'],3,'SEED','2027-06-25T12:00:00Z');self.dest=self.root/'new'
    def tearDown(self):self.tmp.cleanup()
    def runprep(self,**kw):
        args=dict(source=self.backup,scopes=self.scope,draft=self.draft,destination=self.dest,technician=True,now='2027-06-24T00:00:00Z',acknowledgment=ACK);args.update(kw);return prepare(**args)
    def test_held_preserves_history_and_sources(self):
        paths=list(self.backup.iterdir())+[self.r.path,self.e.path,self.m.path];before=[sha(p) for p in paths];x=self.runprep();self.assertTrue(x['held']);self.assertEqual(before,[sha(p) for p in paths]);self.assertEqual(x['counts']['monitor']['tracks'],1);r=PrivateRegistry(self.dest/'registry.sqlite3',read_only=True);sc=json.loads((self.dest/'scopes.json').read_text());self.assertIn(x['new_visit'],sc['technician']);self.assertFalse(r.resolve_visit(x['new_visit'])[1]['safe']);self.assertEqual(r.identity(),self.r.identity());self.assertEqual(r.resolve_visit(self.v['id']),self.r.resolve_visit(self.v['id']));self.assertEqual(len(sc['technician']),2)
    def test_synthetic_clearance_owner_only(self):
        x=self.runprep(technician=False,clearance_until='2027-06-26T12:00:00Z');self.assertFalse(x['held']);r=PrivateRegistry(self.dest/'registry.sqlite3',read_only=True);v=r.resolve_visit(x['new_visit'])[1];self.assertTrue(v['safe']);sc=json.loads((self.dest/'scopes.json').read_text());self.assertNotIn(x['new_visit'],sc['technician']);self.assertIn(x['new_visit'],sc['owner']);self.assertEqual(v['clearanceSource'],'synthetic:explicit-local-trial-review')
    def test_tampered_draft(self):
        d=copy.deepcopy(self.draft);d['draft_visit']['sites'][0]['longitude']+=.0001
        with self.assertRaises(ValueError):self.runprep(draft=d)
        self.assertFalse(self.dest.exists())
    def test_scope_and_confirmation(self):
        for kw in ({'scopes':{'owner':[],'technician':[]}},{'acknowledgment':'yes'},{'technician':1},{'now':'2027-06-26T00:00:00Z'},{'clearance_until':'2027-06-29T00:00:00Z'}):
            with self.assertRaises(ValueError):self.runprep(**kw)
        self.assertFalse(self.dest.exists())
    def test_no_overwrite(self):
        self.dest.mkdir();p=self.dest/'keep';p.write_text('keep')
        with self.assertRaises(ValueError):self.runprep()
        self.assertEqual(p.read_text(),'keep')
    def test_overlapping_window(self):
        d=build_draft(self.r,set(self.scope['owner']),self.v['id'],3,'SEED','2027-06-19T13:00:00Z')
        with self.assertRaises(ValueError):self.runprep(draft=d,now='2027-06-18T00:00:00Z',clearance_until='2027-06-20T00:00:00Z')
    def test_http_assignments_and_entry_gate(self):
        import threading, urllib.request, urllib.error
        from archive import make_server
        from test_private_evidence import event, package
        for cleared in (False, True):
            dest=self.root/('cleared' if cleared else 'held');receipt=self.runprep(destination=dest,clearance_until='2027-06-26T12:00:00Z' if cleared else None)
            r=PrivateRegistry(dest/'registry.sqlite3',read_only=True);a=PrivateEvidence(dest/'data/private-evidence-092.sqlite3',r);m=PrivateMonitor(a,dest/'data/private-monitor-093.sqlite3');scope=json.loads((dest/'scopes.json').read_text());manifest,v=r.resolve_visit(receipt['new_visit']);s=make_server(None,'owner','tech',assignment_registry=r,assignment_scopes=scope,private_evidence=a,private_monitor=m);th=threading.Thread(target=s.serve_forever,daemon=True);th.start();base=f'http://127.0.0.1:{s.server_port}'
            def request(path,token=None,body=None):
                headers={'Authorization':'Bearer '+token} if token else {};data=json.dumps(body).encode() if body is not None else None
                return urllib.request.urlopen(urllib.request.Request(base+path,headers=headers,data=data),timeout=5)
            try:
                with self.assertRaises(urllib.error.HTTPError) as err:request('/api/assignments')
                self.assertEqual(err.exception.code,401)
                with request('/api/assignments','tech') as res:bundle=json.load(res)
                self.assertEqual({x['visit']['id'] for x in bundle['assignments']},set(scope['technician']))
                e=event(manifest,v,'NEW-PHOTO')
                if cleared:
                    with request('/api/private/event','tech',package(e)) as res:self.assertEqual(json.load(res)['added'],1)
                    self.assertEqual(a.verify()['photos'],3)
                else:
                    with self.assertRaises(urllib.error.HTTPError):request('/api/private/event','tech',package(e))
                    self.assertEqual(a.verify()['photos'],2)
                self.assertEqual(m.verify()['tracks'],1)
            finally:s.shutdown();s.server_close();th.join()
    def test_corrupt_backup(self):
        with (self.backup/'monitor.sqlite3').open('ab') as f:f.write(b'bad')
        with self.assertRaises(ValueError):self.runprep()
        self.assertFalse(self.dest.exists())
if __name__=='__main__':unittest.main(verbosity=2)

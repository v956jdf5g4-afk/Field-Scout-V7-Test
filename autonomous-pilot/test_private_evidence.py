import base64,copy,io,sqlite3,tempfile,unittest
from pathlib import Path
from PIL import Image
from private_registry import PrivateRegistry,digest,timestamp
from private_evidence import PrivateEvidence,EvidenceError,FORMAT
from test_private_registry import fixture

def event(m,v=None,ident='E1',kind='photo',site=0,task='ground'):
    v=v or m['visits'][0];s=v['sites'][site];at=v['due'].replace('T00:','T12:');out={'id':ident,'type':kind,'visit':v['id'],'snapshotId':m['snapshotId'],'snapshotSha256':digest(m),'field':v['fieldId'],'year':v['year'],'geometryVersion':v['geometryVersion'],'site':s['id'],'at':at}
    if kind=='photo':
        b=io.BytesIO();Image.new('RGB',(640,480),(80,150,30)).save(b,format='PNG');out.update(task=task,fixture=False,quality={'state':'basic-pass'},location={'longitude':s['longitude'],'latitude':s['latitude'],'accuracy':4,'timestamp':timestamp(at)*1000,'source':'device-test'},photo='data:image/png;base64,'+base64.b64encode(b.getvalue()).decode())
    elif kind=='help':out.update(task=task,reason='Unsafe access reported from a safe location')
    return out

def package(e):return {'format':FORMAT,'event':e}
class PrivateEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=PrivateRegistry(self.root/'registry.sqlite');self.m=fixture();self.r.append(self.m);self.a=PrivateEvidence(self.root/'evidence.sqlite',self.r);self.scope={v['id'] for v in self.m['visits']}
    def tearDown(self):self.tmp.cleanup()
    def ingest(self,e,role='owner',scope=None):return self.a.ingest(package(e),role,self.scope if scope is None else scope)
    def pages(self,role='owner',scope=None):
        p={};out=[]
        for _ in range(100):
            r=self.a.page(role,self.scope if scope is None else scope,**p);out+=r['events']
            if r['done']:return out
            p={k:r[k] for k in ('phase','after','upper')}
        self.fail('Replay did not terminate')
    def test_image_roundtrip_and_replay(self):
        e=event(self.m);self.assertEqual(self.ingest(e,'technician'),1);self.assertEqual(self.ingest(e,'technician'),0);self.assertEqual(self.pages(),[e]);self.assertEqual(self.a.verify(),{'events':1,'photos':1})
    def test_wrong_snapshot_context_scope(self):
        e=event(self.m)
        for k,v in [('snapshotSha256','0'*64),('year',2028),('field','DEMO-B'),('geometryVersion','other')]:
            with self.assertRaises(EvidenceError):self.ingest({**e,k:v})
        with self.assertRaises(EvidenceError):self.ingest(e,'technician',set())
    def test_stale_or_uncertain_fix(self):
        e=event(self.m)
        for k,v in [('accuracy',26),('timestamp',0),('source','simulated')]:
            with self.assertRaises(EvidenceError):self.ingest({**e,'location':{**e['location'],k:v}})
    def test_invalid_image_and_duplicate_task(self):
        e=event(self.m)
        with self.assertRaises(ValueError):self.ingest({**e,'photo':'data:image/png;base64,YmFk'})
        self.ingest(e)
        with self.assertRaises(EvidenceError):self.ingest({**e,'id':'different'})
        self.assertEqual(self.a.verify()['events'],1)
    def test_safe_help_even_when_entry_blocked(self):
        v=next(v for v in self.m['visits'] if not v['safe']);h=event(self.m,v,kind='help');self.assertEqual(self.ingest(h,'technician'),1)
        with self.assertRaises(EvidenceError):self.ingest(event(self.m,v,'p2'))
    def test_review_resolution_roles_and_links(self):
        p=event(self.m);h=event(self.m,ident='H1',kind='help');r=event(self.m,ident='R1',kind='review')|{'note':'Owner review','evidenceIds':['E1']};z=event(self.m,ident='Z1',kind='resolved')|{'target':'H1'}
        with self.assertRaises(EvidenceError):self.ingest(r)
        self.ingest(p,'technician');self.ingest(h,'technician')
        with self.assertRaises(EvidenceError):self.ingest(r,'technician')
        with self.assertRaises(EvidenceError):self.ingest({**r,'site':'S2'})
        self.ingest(r);self.ingest(z);self.assertEqual(self.pages('technician'),[p,h,z]);self.assertEqual(self.pages(),[p,h,r,z]);self.assertEqual(self.a.verify()['events'],4)
    def test_visit_scope_not_field_scope(self):
        a=event(self.m);b=event(self.m,self.m['visits'][1],'E2');self.ingest(a);self.ingest(b);self.assertEqual(self.pages('technician',{a['visit']}),[a]);self.assertEqual(self.pages('technician',set()),[])
    def test_backup_and_source_integrity(self):
        self.ingest(event(self.m));before=self.a.path.read_bytes();p=self.root/'backup.sqlite';self.assertEqual(self.a.backup(p),{'events':1,'photos':1});self.assertEqual(self.a.path.read_bytes(),before)
        with self.assertRaises(EvidenceError):self.a.backup(p)
        with sqlite3.connect(p) as db:db.execute('UPDATE private_events SET original=?',(b'bad',))
        with self.assertRaises(EvidenceError):PrivateEvidence(p,self.r,read_only=True).verify()
    def test_registry_replacement_not_silent(self):
        e=event(self.m);self.ingest(e);other=PrivateRegistry(self.root/'other.sqlite');m=fixture();m['visits'][0]['clearanceSource']='synthetic:different';other.append(m)
        with self.assertRaises(EvidenceError):PrivateEvidence(self.a.path,other,read_only=True).verify()
if __name__=='__main__':unittest.main(verbosity=2)

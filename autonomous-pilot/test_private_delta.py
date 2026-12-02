"""Photo-only digest transfer: no schema changes, bounded bodies and exact metadata."""
import base64,hashlib,json,sqlite3,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence,EvidenceError,MANIFEST_FORMAT
from test_private_registry import fixture
from test_private_evidence import event,package

def describe(e):
    raw=base64.b64decode(e['photo'].split(',')[1]);return {**e,'photo':{'sha256':hashlib.sha256(raw).hexdigest(),'mime':e['photo'].split(';')[0][5:],'bytes':len(raw)}}

class Delta(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=PrivateRegistry(self.root/'r.sqlite');self.m=fixture();self.r.append(self.m);self.a=PrivateEvidence(self.root/'e.sqlite',self.r);self.v,self.other=self.m['visits'][:2];self.scope={self.v['id']};self.e=event(self.m);self.desc=describe(self.e)
    def tearDown(self):self.tmp.cleanup()
    def ingest(self):return self.a.ingest(package(self.e),'technician',self.scope)
    def test_probe_never_writes_and_missing_can_upload(self):
        before=self.a.path.read_bytes();self.assertEqual(self.a.photo_probe(self.desc,'technician',self.scope),{'present':False});self.assertEqual(self.a.path.read_bytes(),before)
        self.ingest();before=self.a.path.read_bytes();self.assertEqual(self.a.photo_probe(self.desc,'technician',self.scope),{'present':True});self.assertEqual(self.a.path.read_bytes(),before)
        other=PrivateEvidence(self.root/'fresh.sqlite',self.r);self.assertEqual(other.photo_probe(self.desc,'technician',self.scope),{'present':False});other.ingest(package(self.e),'technician',self.scope);self.assertEqual(other.original(self.e['id'],'owner',self.scope),self.a.original(self.e['id'],'owner',self.scope))
    def test_exact_context_and_metadata_conflicts(self):
        self.ingest()
        for change in ({'at':'2027-06-12T13:00:00Z'},{'site':'S2'},{'field':'OTHER'},{'photo':{**self.desc['photo'],'sha256':'0'*64}},{'photo':{**self.desc['photo'],'mime':'image/jpeg'}},{'photo':{**self.desc['photo'],'bytes':self.desc['photo']['bytes']+1}}):
            with self.assertRaises(EvidenceError):self.a.photo_probe({**self.desc,**change},'technician',self.scope)
        self.assertEqual(self.a.verify(),{'events':1,'photos':1})
    def test_numeric_json_roundtrip_not_bool(self):
        self.ingest();d={**self.desc,'location':{**self.desc['location'],'timestamp':int(self.desc['location']['timestamp'])}}
        self.assertEqual(self.a.photo_probe(d,'owner',self.scope),{'present':True})
        with self.assertRaises(EvidenceError):self.a.photo_probe({**d,'fixture':0},'owner',self.scope)
    def test_scope(self):
        self.ingest()
        with self.assertRaises(EvidenceError):self.a.photo_probe(self.desc,'technician',{self.other['id']})
        with self.assertRaises(EvidenceError):self.a.original(self.e['id'],'technician',{self.other['id']})
        self.assertEqual(self.a.page('technician',{self.other['id']},manifest=1)['events'],[])
    def test_corrupt_bytes_never_acknowledged(self):
        self.ingest()
        with sqlite3.connect(self.a.path) as db:db.execute('UPDATE private_events SET original=?',(b'bad',))
        for check in (lambda:self.a.photo_probe(self.desc,'technician',self.scope),lambda:self.a.original(self.e['id'],'owner',self.scope),lambda:self.a.page('owner',self.scope,manifest=1)):
            with self.assertRaises(EvidenceError):check()
    def test_manifest_legacy_and_dependency_order(self):
        self.ingest();review=event(self.m,ident='R1',kind='review')|{'note':'Synthetic','evidenceIds':[self.e['id']]};self.a.ingest(package(review),'owner',self.scope)
        p=self.a.page('owner',self.scope,manifest=1);self.assertEqual(p['format'],MANIFEST_FORMAT);self.assertEqual(p['events'],[self.desc]);self.assertEqual(self.a.page('owner',self.scope)['events'],[self.e]);self.assertEqual(self.a.page('owner',self.scope,phase=1,upper=p['upper'],manifest=1)['events'],[review]);self.assertEqual(self.a.page('technician',self.scope,phase=1,upper=p['upper'],manifest=1)['events'],[])
    def test_batch_probe_all_or_error(self):
        self.ingest();missing={**self.desc,'id':'MISSING'}
        before=self.a.path.read_bytes()
        self.assertEqual(self.a.photo_batch_probe([self.desc,missing],'owner',self.scope),{'receipts':[{'id':self.desc['id'],'present':True},{'id':'MISSING','present':False}]})
        for rows in ([],[self.desc]*17,[self.desc,self.desc],[self.desc,{**missing,'visit':self.other['id']}],[{**self.desc,'photo':{**self.desc['photo'],'sha256':'0'*64}}]):
            with self.assertRaises(EvidenceError):self.a.photo_batch_probe(rows,'owner',self.scope)
        self.assertEqual(self.a.path.read_bytes(),before)
    def test_batched_manifest_cursor_scope_and_legacy(self):
        self.ingest()
        second=event(self.m,ident='P2',site=1)
        self.a.ingest(package(second),'technician',self.scope)
        review=event(self.m,ident='R1',kind='review')|{'note':'Synthetic','evidenceIds':[self.e['id']]}
        self.a.ingest(package(review),'owner',self.scope)
        p=self.a.page('owner',self.scope,manifest=1,limit=16)
        self.assertEqual(p['events'],[self.desc,describe(second)])
        self.assertEqual(self.a.page('owner',self.scope,manifest=1)['events'],[self.desc])
        q=self.a.page('owner',self.scope,after=p['after'],upper=p['upper'],manifest=1,limit=16)
        self.assertEqual((q['phase'],q['after'],q['events']),(1,0,[]))
        self.assertEqual(self.a.page('owner',self.scope,phase=1,upper=p['upper'],manifest=1,limit=16)['events'],[review])
        self.assertEqual(self.a.page('technician',self.scope,phase=1,upper=p['upper'],manifest=1,limit=16)['events'],[])
        for kwargs in ({'limit':2},{'manifest':1,'limit':17},{'manifest':1,'limit':True}):
            with self.assertRaises(EvidenceError):self.a.page('owner',self.scope,**kwargs)
    def test_batch_highwater_and_count_bound(self):
        for i in range(19):
            self.a.ingest(package(event(self.m,ident=f'H{i}',kind='help')),'technician',self.scope)
        p=self.a.page('technician',self.scope,manifest=1,limit=16)
        self.assertEqual(len(p['events']),16)
        self.a.ingest(package(event(self.m,ident='LATER',kind='help')),'technician',self.scope)
        q=self.a.page('technician',self.scope,after=p['after'],upper=p['upper'],manifest=1,limit=16)
        self.assertEqual([x['id'] for x in p['events']+q['events']],[f'H{i}' for i in range(19)])
        self.assertEqual(len(q['events']),3)
        self.assertEqual(self.a.page('technician',self.scope,after=q['after'],upper=p['upper'],manifest=1,limit=16)['phase'],1)
        self.assertEqual(self.a.page('technician',self.scope,after=q['after'],manifest=1,limit=16)['events'][0]['id'],'LATER')
    def test_binary_http_and_probe_access(self):
        self.ingest();scopes={'owner':{v['id'] for v in self.m['visits']},'technician':{self.other['id']}};s=make_server(None,'owner','tech',assignment_registry=self.r,assignment_scopes=scopes,private_evidence=self.a);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}'
        def req(path,token=None,body=None):
            h={'Authorization':'Bearer '+token} if token else {};q=urllib.request.Request(url+path,headers=h,data=json.dumps(body).encode() if body is not None else None);return urllib.request.urlopen(q,timeout=5)
        try:
            probe='/api/private/photo-probe';original='/api/private/original/'+self.e['id'];manifest='/api/private/page?manifest=1'
            for path,body in ((probe,self.desc),(original,None),(manifest,None)):
                with self.assertRaises(urllib.error.HTTPError) as ex:req(path,body=body)
                self.assertEqual(ex.exception.code,401)
            with self.assertRaises(urllib.error.HTTPError):req(probe,'tech',self.desc)
            with self.assertRaises(urllib.error.HTTPError):req(original,'tech')
            with req(original,'owner') as r:
                self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertEqual(r.headers['Content-Type'],'image/png');self.assertEqual(hashlib.sha256(r.read()).hexdigest(),self.desc['photo']['sha256'])
            with req(probe,'owner',self.desc) as r:self.assertEqual(json.load(r),{'present':True})
            batch='/api/private/photo-batch-probe'
            with self.assertRaises(urllib.error.HTTPError) as ex:req(batch,body=[self.desc])
            self.assertEqual(ex.exception.code,401)
            with self.assertRaises(urllib.error.HTTPError):req(batch,'tech',[self.desc])
            with req(batch,'owner',[self.desc]) as r:self.assertEqual(json.load(r),{'receipts':[{'id':self.desc['id'],'present':True}]})
            with req(manifest+'&limit=16','owner') as r:self.assertEqual(json.load(r)['events'],[self.desc])
            with req(manifest,'owner') as r:self.assertEqual(json.load(r)['events'],[self.desc])
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

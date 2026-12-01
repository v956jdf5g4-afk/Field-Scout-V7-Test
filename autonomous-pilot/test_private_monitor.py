import base64,copy,io,json,sqlite3,tempfile,unittest,threading,urllib.request,urllib.error
from pathlib import Path
from PIL import Image
from private_registry import PrivateRegistry,digest
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from monitor import MonitorError
from test_private_registry import fixture
from test_private_evidence import event,package

def pairs(archive,m,v,offset=0):
    for i,t in enumerate(('whole','detail')):
        ident=f'{v["id"]}-{t}';e=event(m,v,ident=ident,task=t)
        b=io.BytesIO();Image.new('RGB',(640,480),(40+offset+i,120,40)).save(b,format='PNG');e['photo']='data:image/png;base64,'+base64.b64encode(b.getvalue()).decode();archive.ingest(package(e),'technician',{v['id']})
    return v['id']+'|S1'
class PrivateMonitoring(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.registry=PrivateRegistry(self.root/'registry.sqlite');self.m=fixture();self.registry.append(self.m);self.a=PrivateEvidence(self.root/'evidence.sqlite',self.registry);self.mon=PrivateMonitor(self.a,self.root/'monitor.sqlite');self.v1,self.v2=self.m['visits'][:2];self.scope={v['id'] for v in self.m['visits']};self.both={self.v1['id'],self.v2['id']};self.p1=pairs(self.a,self.m,self.v1);self.p2=pairs(self.a,self.m,self.v2,10)
        self.n=0
    def tearDown(self):self.tmp.cleanup()
    def command(self,action,role='owner',scope=None,**kw):
        self.n+=1;return self.mon.apply({'id':f'C{self.n}','track':'T1','action':action,**kw},role,self.scope if scope is None else scope)
    def start(self):self.command('register','technician',pair=self.p1,marker='P01',same_plant_views=True,permission_and_placement=True);self.command('initial_review',confirmed=True,label='Unknown',height_mm=50)
    def request(self):self.command('request',visit=self.v2['id'],deadline='2027-06-22')
    def test_complete_and_backup(self):
        before=self.a.verify();self.start();self.request();self.command('submit','technician',marker='P01',outcome='found',reference_checked=True);self.command('match',same=True,confirmed=True,height_mm=120);t=self.mon.view('owner',self.scope)['tracks'][0];self.assertEqual(t['observed_mm_per_day'],10);self.assertEqual(len(t['observations']),2);self.assertEqual(self.a.verify(),before);self.command('label',label='Kochia',confirmed=True);self.command('retrieve','technician',marker='P01',retrieved=True);self.command('retire',retrieved=True);self.assertEqual(self.mon.verify(),{'tracks':1,'events':8,'active':0});p=self.root/'backup.sqlite';self.assertEqual(self.mon.backup(p),self.mon.verify());self.assertEqual(PrivateMonitor(self.a,p,read_only=True).view('owner',self.scope),self.mon.view('owner',self.scope))
    def test_explicit_scopes_and_hidden_judgment(self):
        with self.assertRaises(MonitorError):self.command('register','technician',scope={self.v2['id']},pair=self.p1,marker='P01',same_plant_views=True,permission_and_placement=True)
        self.start();self.assertEqual(self.mon.view('owner',{self.v2['id']})['tracks'],[])
        with self.assertRaises(MonitorError):self.command('request',scope={self.v1['id']},visit=self.v2['id'],deadline='2027-06-22')
        self.request();self.assertEqual(self.mon.view('technician',{self.v2['id']})['tracks'],[]);self.assertEqual(self.mon.view('owner',{self.v1['id']})['history'],[])
        tech=self.mon.view('technician',self.both);self.assertEqual(len(tech['tracks']),1);self.assertNotIn('label',tech['tracks'][0]);self.assertNotIn('deadline',tech['tracks'][0]['request']);self.assertEqual(tech['history'],[])
        with self.assertRaises(MonitorError):self.mon.photo(self.v1['id']+'-whole','technician',{self.v2['id']})
        mime,raw=self.mon.photo(self.v1['id']+'-whole','technician',self.both);self.assertEqual(mime,'image/png');self.assertTrue(raw.startswith(b'\x89PNG'))
        with self.assertRaises(MonitorError):self.command('submit','technician',scope={self.v2['id']},marker='P01',outcome='found',reference_checked=True)
    def test_moved_site_rejected(self):
        self.start();m=copy.deepcopy(self.m);m['snapshotId']='S2';v=copy.deepcopy(self.v2);v['id']='MOVED';v['sites'][0]['longitude']+=.0001;m['visits']=[v];self.registry.append(m)
        with self.assertRaises(MonitorError):self.command('request',scope=self.scope|{'MOVED'},visit='MOVED',deadline='2027-06-22')
    def test_rejected_repeat_retained(self):
        self.start();self.request();self.command('submit','technician',marker='P01',outcome='found',reference_checked=True);self.command('match',same=False);self.assertEqual(len(self.mon.view('owner',self.scope)['tracks'][0]['observations']),1);self.assertEqual(self.mon.verify()['events'],5)
    def test_registry_binding(self):
        r=PrivateRegistry(self.root/'other.sqlite');m=fixture();m['snapshotId']='OTHER';r.append(m);a=PrivateEvidence(self.root/'other-evidence.sqlite',r)
        with self.assertRaises(MonitorError):PrivateMonitor(a,self.mon.path)
    def test_http_scope(self):
        from archive import make_server
        self.start();self.request();s=make_server(None,'owner-token','tech-token',assignment_registry=self.registry,assignment_scopes={'owner':self.scope,'technician':{self.v2['id']}},private_evidence=self.a,private_monitor=self.mon);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();base=f'http://127.0.0.1:{s.server_port}'
        def req(path,token=None,body=None):
            headers={'Authorization':'Bearer '+token} if token else {};data=json.dumps(body).encode() if body is not None else None
            return urllib.request.urlopen(urllib.request.Request(base+path,data=data,headers=headers),timeout=5)
        try:
            with self.assertRaises(urllib.error.HTTPError) as ex:req('/api/private/monitor')
            self.assertEqual(ex.exception.code,401)
            with req('/api/private/monitor','tech-token') as res:
                data=json.load(res);self.assertEqual(data['tracks'],[]);self.assertEqual(data['history'],[]);self.assertNotIn(self.p1,data['pairs']);self.assertEqual(res.headers['Cache-Control'],'no-store')
            with self.assertRaises(urllib.error.HTTPError) as ex:req('/api/private/monitor/photo/'+self.v1['id']+'-whole','tech-token')
            self.assertEqual(ex.exception.code,404)
            with req('/api/private/monitor/photo/'+self.v2['id']+'-whole','tech-token') as res:self.assertEqual(res.headers['Content-Type'],'image/png');self.assertTrue(res.read().startswith(b'\x89PNG'))
            with self.assertRaises(urllib.error.HTTPError):req('/api/private/monitor','tech-token',{'id':'FORGED','track':'T1','action':'submit','marker':'P01','outcome':'found','reference_checked':True})
            with self.assertRaises(urllib.error.HTTPError) as ex:req('/api/monitor','owner-token')
            self.assertEqual(ex.exception.code,404)
        finally:s.shutdown();s.server_close();t.join()
    def test_corrupt_scope_and_image(self):
        self.start();self.request();p=self.root/'copy.sqlite';self.mon.backup(p)
        with sqlite3.connect(p) as db:
            row=db.execute('SELECT payload FROM monitor_events WHERE seq=3').fetchone();e=json.loads(row[0]);e['visit_scope']=[self.v1['id']];db.execute('UPDATE monitor_events SET payload=? WHERE seq=3',(json.dumps(e),))
        with self.assertRaises(MonitorError):PrivateMonitor(self.a,p,read_only=True).verify()
if __name__=='__main__':unittest.main(verbosity=2)

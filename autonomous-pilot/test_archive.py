import tempfile,unittest,threading,json,base64,urllib.request,urllib.error
from pathlib import Path
from archive import Archive,Rejected,make_server,FORMAT

from mission_manifest import VISITS,stamp

def ctx(id,field='DEMO-A',year=2027,visit=1,site='S1'):
    v=VISITS[f'{field}-{year}-V{visit}'];at=v['due'].replace('T00:','T12:');return dict(id=id,field=field,year=year,visit=v['id'],site=site,geometryVersion=v['geometryVersion'],at=at,asOf=at)
def photo(id='p1',field='DEMO-A',task='ground',year=2027,visit=1,site='S1'):
    r=ctx(id,field,year,visit,site);point=next(s for s in VISITS[r['visit']]['sites'] if s['id']==site)
    return dict(**r,type='photo',task=task,photoKey=r['visit']+'|'+site+'|'+task,location={'longitude':point['longitude'],'latitude':point['latitude'],'accuracy':4,'timestamp':stamp(r['at'])*1000,'source':'simulated'},fixture=True,photo='data:image/svg+xml;base64,'+base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"/>').decode())
def help_row(id='h1'):return dict(**ctx(id),type='help',task='ground')
def review(id='r1'):return dict(**ctx(id),type='review',note='Sample judgment')
def pkg(*rows):return {'format':FORMAT,'events':list(rows)}
class TestArchive(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'archive.sqlite3';self.a=Archive(self.path);self.allowed={'DEMO-A','DEMO-B','DEMO-C'}
    def tearDown(self):self.tmp.cleanup()
    def test_durable_roundtrip(self):
        self.assertEqual(self.a.ingest(pkg(photo()),'technician',self.allowed),1);reopen=Archive(self.path);self.assertEqual(reopen.export(self.allowed)['events'],[photo()]);self.assertEqual(reopen.ingest(pkg(photo()),'technician',self.allowed),0)
    def test_conflicts_atomic(self):
        self.a.ingest(pkg(photo()),'owner',self.allowed)
        with self.assertRaises(Rejected):self.a.ingest(pkg(help_row(),{**photo(),'at':'2027-06-02T12:00:00Z'}),'owner',self.allowed)
        self.assertEqual(len(self.a.export(self.allowed)['events']),1)
        with self.assertRaises(Rejected):self.a.ingest(pkg(photo('p2')),'owner',self.allowed)
    def test_roles_and_assignment(self):
        with self.assertRaises(Rejected):self.a.ingest(pkg(review()),'technician',self.allowed)
        with self.assertRaises(Rejected):self.a.ingest(pkg(photo(field='DEMO-B')),'technician',{'DEMO-A'})
        self.a.ingest(pkg(review(),photo()),'owner',self.allowed);self.assertEqual(self.a.export(self.allowed,'technician')['events'],[photo()])
    def test_orphan_and_invalid_context(self):
        with self.assertRaises(Rejected):self.a.ingest(pkg({**review(),'id':'resolve','type':'resolved','target':'missing'}),'owner',self.allowed)
        for row in ({**photo(),'year':2026},{**photo(),'location':{'x':99,'y':50,'accuracy':10,'age':0}},{**photo(),'photo':'data:image/png;base64,INVALID'},{**photo(),'fixture':False}):
            with self.assertRaises(Rejected):self.a.ingest(pkg(row),'owner',self.allowed)
        self.assertEqual(self.a.export(self.allowed)['events'],[])
    def test_separate_visits_sites_years(self):
        rows=[photo('p1'),photo('p2',site='S2'),photo('p3',visit=2),photo('p4',year=2028)]
        self.assertEqual(self.a.ingest(pkg(*rows),'owner',self.allowed),4);self.assertEqual(self.a.export(self.allowed)['events'],rows)
        for bad in ({**photo('x'),'geometryVersion':'wrong'},{**photo('x'),'visit':'DEMO-A-2028-V1'},{**photo('x'),'asOf':'2027-07-01T12:00:00Z'},{**photo('x'),'location':{**photo()['location'],'latitude':.0015}},{**photo('x'),'location':{**photo()['location'],'timestamp':0}}):
            with self.assertRaises(Rejected):self.a.ingest(pkg(bad),'owner',self.allowed)
        self.assertEqual(len(self.a.export(self.allowed)['events']),4)
    def test_cross_site_resolution_rejected(self):
        self.a.ingest(pkg(help_row()),'owner',self.allowed)
        with self.assertRaises(Rejected):self.a.ingest(pkg({**review('r'),'type':'resolved','site':'S2','target':'h1'}),'owner',self.allowed)
        self.assertEqual(len(self.a.export(self.allowed)['events']),1)
    def test_old_schema_refused_without_data_change(self):
        import sqlite3
        old=Path(self.tmp.name)/'old.sqlite3'
        with sqlite3.connect(old) as db:db.execute('CREATE TABLE events(id TEXT)');db.execute("INSERT INTO events VALUES('preserved')")
        with self.assertRaises(Rejected):Archive(old)
        with sqlite3.connect(old) as db:self.assertEqual(db.execute('SELECT id FROM events').fetchall(),[('preserved',)]);self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],0)
    def test_backup(self):
        self.a.ingest(pkg(photo(),review()),'owner',self.allowed);target=Path(self.tmp.name)/'backup.sqlite3';self.a.backup(target);self.assertEqual(Archive(target).export(self.allowed),self.a.export(self.allowed));
        with self.assertRaises(Rejected):self.a.backup(target)
    def test_http(self):
        s=make_server(self.a,'owner-test','tech-test');t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}/api/archive'
        def request(token=None,data=None):
            headers={} if token is None else {'Authorization':'Bearer '+token};r=urllib.request.Request(url,headers=headers,data=json.dumps(data).encode() if data is not None else None);return json.load(urllib.request.urlopen(r,timeout=3))
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:request();self.assertEqual(e.exception.code,401)
            self.assertEqual(request('tech-test',pkg(photo()))['added'],1);self.assertEqual(request('owner-test')['events'],[photo()]);request('owner-test',pkg(review()));self.assertEqual(request('tech-test')['events'],[photo()]);request('tech-test',pkg(help_row()));resolution={**review('res1'),'type':'resolved','target':'h1'};request('owner-test',pkg(resolution));self.assertEqual(request('tech-test')['events'],[photo(),help_row(),resolution]);
            with self.assertRaises(urllib.error.HTTPError):request('tech-test',pkg(review('r2')))
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

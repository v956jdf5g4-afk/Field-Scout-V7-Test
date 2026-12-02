"""Bounded transfer tests; all records fictional and local."""
import json,tempfile,threading,unittest,urllib.request,urllib.error,sqlite3
from pathlib import Path
from archive import Archive,make_server,Rejected,FORMAT
from test_archive import photo,pkg,review,help_row

ALL={'DEMO-A','DEMO-B','DEMO-C'}
class Replay(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.a=Archive(Path(self.tmp.name)/'a.sqlite')
    def tearDown(self):self.tmp.cleanup()
    def pages(self,role='owner',allowed=ALL,callback=None):
        params={};events=[];calls=0
        while True:
            page=self.a.page(allowed,role,**params);calls+=1
            self.assertLessEqual(len(page['events']),1);self.assertLessEqual(calls,100)
            events+=page['events']
            if callback:callback(calls,page)
            if page['done']:return events
            params={k:page[k] for k in ('upper','phase','after')}
    def test_stable_snapshot_and_late_inserts(self):
        self.a.ingest(pkg(photo(),help_row()),'owner',ALL)
        def insert(n,p):
            if n==1:self.a.ingest(pkg(review()),'owner',ALL)
        self.assertEqual(self.pages(callback=insert),[photo(),help_row()])
        self.assertEqual(self.pages(),[photo(),help_row(),review()])
    def test_resolution_after_dependency_even_if_inserted_first(self):
        resolution={**review('res1'),'type':'resolved','target':'h1'}
        self.a.ingest(pkg(resolution,help_row(),review()),'owner',ALL)
        self.assertEqual(self.pages('technician'),[help_row(),resolution])
    def test_role_and_field_scope(self):
        self.a.ingest(pkg(photo(),photo('p2',field='DEMO-B'),review()),'owner',ALL)
        self.assertEqual(self.pages('technician',{'DEMO-A'}),[photo()])
        self.assertEqual(self.pages('owner',{'DEMO-B'}),[photo('p2',field='DEMO-B')])
    def test_invalid_cursor(self):
        for args in ({'phase':2},{'after':-1},{'upper':3},{'after':1,'upper':0},{'phase':True}):
            with self.assertRaises(Rejected):self.a.page(ALL,'owner',**args)
    def test_corrupt_original(self):
        self.a.ingest(pkg(photo()),'owner',ALL)
        with sqlite3.connect(self.a.path) as db:db.execute('UPDATE events SET original=?',(b'bad',))
        with self.assertRaises(Rejected):self.pages()
    def test_resume_idempotently_and_conflicts(self):
        rows=[photo(),help_row(),review()]
        for e in rows:self.a.ingest(pkg(e),'owner',ALL)
        b=Archive(Path(self.tmp.name)/'b.sqlite');b.ingest(pkg(rows[0]),'owner',ALL)
        self.assertEqual(sum(b.ingest(pkg(e),'owner',ALL) for e in self.pages()),2)
        self.assertEqual(sum(b.ingest(pkg(e),'owner',ALL) for e in self.pages()),0)
        with self.assertRaises(Rejected):b.ingest(pkg({**rows[2],'note':'changed'}),'owner',ALL)
        self.assertEqual(b.export(ALL),self.a.export(ALL))
    def test_http(self):
        s=make_server(self.a,'owner-token','tech-token');t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}'
        def request(path,token='tech-token',data=None):
            headers={'Authorization':'Bearer '+token} if token else {}
            r=urllib.request.Request(url+path,headers=headers,data=json.dumps(data).encode() if data is not None else None)
            with urllib.request.urlopen(r,timeout=5) as res:
                self.assertEqual(res.headers['Cache-Control'],'no-store');return json.load(res)
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:request('/api/archive/page',None)
            self.assertEqual(e.exception.code,401)
            with self.assertRaises(urllib.error.HTTPError):request('/api/archive/event',data=pkg(photo(),help_row()))
            self.assertEqual(request('/api/archive/event',data=pkg(photo()))['added'],1)
            self.assertEqual(request('/api/archive/event',data=pkg(photo()))['added'],0)
            with self.assertRaises(urllib.error.HTTPError):request('/api/archive/event',data=pkg(review()))
            for q in ('phase=0&phase=1','phase=9','upper=-1','unknown=1','after=99'):
                with self.assertRaises(urllib.error.HTTPError):request('/api/archive/page?'+q)
            p=request('/api/archive/page');self.assertEqual(p['events'],[photo()])
            self.assertEqual(self.a.export(ALL)['events'],[photo()])
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

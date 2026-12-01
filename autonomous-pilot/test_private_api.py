"""Actual private API isolation and visit-level authorization."""
import tempfile,threading,json,unittest,urllib.request,urllib.error
from pathlib import Path
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from test_private_registry import fixture
from test_private_evidence import event,package
class PrivateAPI(unittest.TestCase):
    def test_scoped_ingest_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=PrivateRegistry(root/'r.sqlite');m=fixture();r.append(m);a=PrivateEvidence(root/'e.sqlite',r);v=m['visits'][0];other=m['visits'][1];scopes={'owner':{x['id'] for x in m['visits']},'technician':{v['id']}}
            s=make_server(None,'owner','tech',assignment_registry=r,assignment_scopes=scopes,private_evidence=a);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}'
            def request(path,token=None,body=None):
                h={'Authorization':'Bearer '+token} if token else {};q=urllib.request.Request(url+path,headers=h,data=json.dumps(body).encode() if body is not None else None)
                with urllib.request.urlopen(q,timeout=5) as res:return res.read(),res.headers
            try:
                shell,_=request('/private/');self.assertNotIn(b'DEMO-A',shell)
                for path in ('/api/assignments','/api/private/page','/api/private/plan?year=2027&cadence=7&horizon=14'):
                    with self.assertRaises(urllib.error.HTTPError) as ex:request(path)
                    self.assertEqual(ex.exception.code,401)
                raw,h=request('/api/assignments','tech');b=json.loads(raw);self.assertEqual(b['role'],'technician');self.assertEqual(b['instanceId'],r.identity());self.assertEqual(len(b['assignments']),1);self.assertEqual(h['Cache-Control'],'no-store')
                e=event(m,v);self.assertEqual(json.loads(request('/api/private/event','tech',package(e))[0])['added'],1);self.assertEqual(json.loads(request('/api/private/event','tech',package(e))[0])['added'],0)
                with self.assertRaises(urllib.error.HTTPError):request('/api/private/event','tech',package(event(m,other,'other')))
                self.assertEqual(json.loads(request('/api/private/page','tech')[0])['events'],[e])
                for path in ('/api/archive','/api/vision','/monitor.html','/index.html'):
                    with self.assertRaises(urllib.error.HTTPError) as ex:request(path,'owner')
                    self.assertEqual(ex.exception.code,404)
                plan='/api/private/plan?year=2027&cadence=7&horizon=14'
                with self.assertRaises(urllib.error.HTTPError) as ex:request(plan,'tech')
                self.assertEqual(ex.exception.code,403)
                raw,h=request(plan,'owner');out=json.loads(raw);self.assertEqual(out['format'],'field-scout-scoped-plan-v1');self.assertNotIn('draft_snapshot',out);self.assertEqual(h['Cache-Control'],'no-store');self.assertTrue(out['rows'])
                with self.assertRaises(urllib.error.HTTPError):request('/api/private/plan?year=2027&cadence=0&horizon=14','owner')
                self.assertEqual(a.verify(),{'events':1,'photos':1})
            finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

"""Authenticated assignment delivery against a separate synthetic registry."""
import tempfile,threading,json,unittest,urllib.request,urllib.error
from pathlib import Path
from archive import Archive,make_server
from private_registry import PrivateRegistry
from test_private_registry import fixture
class AssignmentAccess(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name);self.archive=Archive(root/'evidence.sqlite');self.registry=PrivateRegistry(root/'registry.sqlite')
        self.m=fixture()
        # Private sentinel ID is not embedded in the public collector shell.
        f=self.m['fields'][0];old=f['id'];f['id']='PRIVATE-SYNTHETIC-ONLY'
        for v in self.m['visits']:
            if v['fieldId']==old and v['year']==f['year']:v['fieldId']=f['id']
        self.registry.append(self.m);self.scopes={'owner':{v['id'] for v in self.m['visits']},'technician':{self.m['visits'][0]['id']}}
    def tearDown(self):self.tmp.cleanup()
    def test_bad_scope(self):
        for kw in ({'assignment_registry':self.registry},{'assignment_registry':self.registry,'assignment_scopes':{'owner':[],'technician':list(self.scopes['technician'])}},{'assignment_registry':self.registry,'assignment_scopes':{'owner':['unknown'],'technician':[]}}):
            with self.assertRaises(ValueError):make_server(self.archive,'owner','tech',**kw)
    def test_auth_scope_and_static_shell(self):
        s=make_server(self.archive,'owner','tech',assignment_registry=self.registry,assignment_scopes=self.scopes)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}'
        def get(path,token=None):
            h={'Authorization':'Bearer '+token} if token else {}
            with urllib.request.urlopen(urllib.request.Request(url+path,headers=h),timeout=5) as r:return r.read(),r.headers
        try:
            shell,_=get('/');self.assertNotIn(b'PRIVATE-SYNTHETIC-ONLY',shell)
            with self.assertRaises(urllib.error.HTTPError) as e:get('/api/assignments')
            self.assertEqual(e.exception.code,401)
            raw,h=get('/api/assignments','tech');data=json.loads(raw);self.assertEqual(h['Cache-Control'],'no-store');self.assertEqual(len(data['assignments']),1);self.assertEqual(data['assignments'][0]['field']['id'],'PRIVATE-SYNTHETIC-ONLY')
            self.assertNotIn(b'DEMO-B',raw);self.assertNotIn(b'DEMO-C',raw)
            raw,_=get('/api/assignments','owner');self.assertEqual(len(json.loads(raw)['assignments']),5)
            with self.assertRaises(urllib.error.HTTPError) as e:get('/api/assignments?visit=DEMO-C-2027-V1','tech')
            self.assertEqual(e.exception.code,404)
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)

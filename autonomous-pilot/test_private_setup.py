import datetime,json,tempfile,unittest,subprocess,sys,urllib.request
from pathlib import Path
from setup_private_trial import create_trial
from private_registry import PrivateRegistry
class TrialSetup(unittest.TestCase):
    def test_new_and_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'trial';now=datetime.datetime(2027,6,2,tzinfo=datetime.timezone.utc);out=create_trial(p,now);self.assertEqual(out['registry'],{'snapshots':1,'geometry_versions':3,'visits':4});self.assertEqual(out['scope_counts'],{'owner':4,'technician':3})
            r=PrivateRegistry(p/'registry.sqlite3',read_only=True);s=json.loads((p/'scopes.json').read_text());b=r.assignment_bundle(s['technician']);self.assertNotIn('TRIAL-OWNER',json.dumps(b));self.assertTrue(any(not a['visit']['safe'] for a in b['assignments']));self.assertTrue(all(a['visit']['year']==2027 for a in b['assignments']))
            before={x.name:x.read_bytes() for x in p.iterdir()}
            with self.assertRaises(FileExistsError):create_trial(p,now)
            self.assertEqual(before,{x.name:x.read_bytes() for x in p.iterdir()})
    def test_explicit_test_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'trial';point=(45.0,-100.0)
            with self.assertRaises(ValueError):create_trial(p,test_center=point)
            self.assertFalse(p.exists());create_trial(p,test_center=point,confirm_noncustomer_permitted=True);r=PrivateRegistry(p/'registry.sqlite3',read_only=True);s=json.loads((p/'scopes.json').read_text());b=r.assignment_bundle(s['technician']);self.assertEqual(len(b['assignments']),2)
            self.assertTrue(all(a['visit']['sites'][0]['latitude']==point[0] and a['visit']['sites'][0]['longitude']==point[1] for a in b['assignments']))
    def test_private_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'trial';create_trial(p);data=p/'data'
            proc=subprocess.Popen([sys.executable,'launch.py','--no-browser','--port','0','--data-dir',str(data),'--registry',str(p/'registry.sqlite3'),'--assignment-scopes',str(p/'scopes.json')],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            try:
                url=proc.stdout.readline().strip().split('Local synthetic test only: ')[1];token=proc.stdout.readline().strip().split('Owner token: ')[1];self.assertTrue(url.endswith('/private/'));base=url[:-len('private/')]
                with urllib.request.urlopen(url,timeout=5) as res:self.assertIn(b'Private trial',res.read())
                for route in ('api/assignments','api/private/monitor'):
                    with urllib.request.urlopen(urllib.request.Request(base+route,headers={'Authorization':'Bearer '+token}),timeout=5) as res:self.assertEqual(json.load(res)['role'],'owner')
                self.assertEqual({x.name for x in data.iterdir()},{'private-evidence-092.sqlite3','private-monitor-093.sqlite3'})
            finally:proc.terminate();proc.communicate(timeout=5)
if __name__=='__main__':unittest.main(verbosity=2)

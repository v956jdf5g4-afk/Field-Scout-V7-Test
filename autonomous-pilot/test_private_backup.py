import tempfile,unittest
from pathlib import Path
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from private_backup import create,verify
from test_private_registry import fixture
from test_private_evidence import event,package
from backup_bundle import sha
class PrivateBackup(unittest.TestCase):
    def test_complete_recovery_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=PrivateRegistry(root/'registry.sqlite');m=fixture();r.append(m);e=PrivateEvidence(root/'evidence.sqlite',r);p=event(m);e.ingest(package(p),'technician',{p['visit']})
            before=[sha(r.path),sha(e.path)];target=root/'backup';result=create(r,e,target);self.assertEqual(result['counts']['evidence'],{'events':1,'photos':1});self.assertEqual([sha(r.path),sha(e.path)],before)
            self.assertEqual(verify(target),result);rr=PrivateRegistry(target/'registry.sqlite3',read_only=True);ee=PrivateEvidence(target/'evidence.sqlite3',rr,read_only=True);self.assertEqual(ee.page('owner',{p['visit']})['events'],[p])
            with self.assertRaises(FileExistsError):create(r,e,target)
            with (target/'registry.sqlite3').open('ab') as f:f.write(b'bad')
            with self.assertRaises(ValueError):verify(target)
if __name__=='__main__':unittest.main(verbosity=2)

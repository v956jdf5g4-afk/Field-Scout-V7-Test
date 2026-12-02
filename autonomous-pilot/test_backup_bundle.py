import tempfile,unittest
from pathlib import Path
from archive import Archive
from monitor import Monitor,MonitorError
from test_monitor import pair,KEY,ALLOWED
from test_archive import pkg
from backup_bundle import create,verify,sha
class BackupBundle(unittest.TestCase):
    def test_verified_readonly_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=Archive(root/"a.sqlite");a.ingest(pkg(*pair("first")),"owner",ALLOWED)
            m=Monitor(a.path,root/"m.sqlite");m.apply({"id":"start1","track":"T1","action":"start","pair":KEY,"marker":"FS-001","label":"Unknown","same_plant_views":True,"height_mm":10},"owner",ALLOWED)
            before=[sha(p) for p in (a.path,m.path)];dst=root/"bundle"
            info=create(a.path,m.path,dst);self.assertEqual(info["counts"],{"tracks":1,"monitor_events":1})
            self.assertEqual(before,[sha(p) for p in (a.path,m.path)])
            old=[sha(dst/p) for p in info["files"]];self.assertEqual(verify(dst),info);self.assertEqual(old,[sha(dst/p) for p in info["files"]])
            restored=Monitor(dst/"evidence.sqlite3",dst/"monitor.sqlite3",read_only=True)
            self.assertEqual(restored.view("owner",ALLOWED)["tracks"],m.view("owner",ALLOWED)["tracks"])
            with self.assertRaises(MonitorError):restored.apply({},"owner",ALLOWED)
            with self.assertRaises(FileExistsError):create(a.path,m.path,dst)
            with (dst/"evidence.sqlite3").open("ab") as f:f.write(b"corrupt")
            with self.assertRaises(ValueError):verify(dst)
if __name__=="__main__":unittest.main(verbosity=2)

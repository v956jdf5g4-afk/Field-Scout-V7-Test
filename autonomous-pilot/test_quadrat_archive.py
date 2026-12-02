import base64, hashlib, sqlite3, tempfile, unittest
from pathlib import Path
from archive import Archive
from quadrat_archive import report
from test_quadrat import frame,image_bytes
from test_archive import photo,pkg

class ReadOnlyReport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"archive.sqlite3";self.a=Archive(self.path)
    def tearDown(self):self.tmp.cleanup()
    def ingest(self,*rows):self.a.ingest(pkg(*rows),"owner",{"DEMO-A"})
    def captured(self,id="ground1",site="S1",missing=None,task="ground"):
        raw=image_bytes(frame(missing=missing));r=photo(id,site=site,task=task)
        return dict(r,fixture=False,photo="data:image/png;base64,"+base64.b64encode(raw).decode())
    def test_read_only_provenance_and_retake(self):
        self.ingest(self.captured(),self.captured("ground2",site="S2",missing=1),self.captured("whole",task="whole"))
        before=self.path.read_bytes();r=report(self.path)
        self.assertEqual(self.path.read_bytes(),before);self.assertEqual(len(r["results"]),2)
        first,second=r["results"]
        self.assertEqual(first["status"],"geometry_candidate_only");self.assertEqual(first["photo_event_id"],"ground1");self.assertEqual(first["year"],2027)
        self.assertEqual(first["image_sha256"],hashlib.sha256(image_bytes(frame())).hexdigest())
        self.assertEqual(second["status"],"retake_or_review")
    def test_fixture_skipped(self):
        self.ingest(photo());self.assertEqual(report(self.path)["results"][0]["status"],"skipped_fixture")
    def test_corruption_refused(self):
        self.ingest(self.captured())
        with sqlite3.connect(self.path) as db:db.execute("UPDATE events SET original=?",(b"bad",))
        with self.assertRaises(ValueError):report(self.path)
    def test_unknown_archive_not_created(self):
        missing=Path(self.tmp.name)/"missing.sqlite3"
        with self.assertRaises(FileNotFoundError):report(missing)
        self.assertFalse(missing.exists())
if __name__=="__main__":unittest.main(verbosity=2)

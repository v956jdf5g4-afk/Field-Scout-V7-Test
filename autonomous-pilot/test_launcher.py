import json,subprocess,sys,tempfile,unittest,urllib.request
from pathlib import Path
class Launcher(unittest.TestCase):
    def test_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc=subprocess.Popen([sys.executable,"launch.py","--no-browser","--port","0","--data-dir",tmp],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            try:
                url=proc.stdout.readline().strip().split("Local synthetic test only: ")[1]
                token=proc.stdout.readline().strip().split("Owner token: ")[1]
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                with urllib.request.urlopen(url,timeout=5) as r:self.assertIn(b"Field Scout",r.read())
                req=urllib.request.Request(url+"api/monitor",headers={"Authorization":"Bearer "+token})
                with urllib.request.urlopen(req,timeout=5) as r:self.assertEqual(json.load(r)["tracks"],[])
                self.assertTrue((Path(tmp)/"synthetic-archive-05.sqlite3").is_file())
                self.assertTrue((Path(tmp)/"synthetic-monitor-071.sqlite3").is_file())
            finally:proc.terminate();proc.communicate(timeout=5)
if __name__=="__main__":unittest.main(verbosity=2)

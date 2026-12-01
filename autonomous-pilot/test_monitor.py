import base64,io,json,sqlite3,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from PIL import Image,PngImagePlugin
from archive import Archive,make_server
from monitor import Monitor,MonitorError
from test_archive import photo,pkg
from mission_manifest import VISITS,stamp

ALLOWED={"DEMO-A","DEMO-B","DEMO-C"}
KEY="DEMO-A-2027-V1|S1"
NEXT="DEMO-A-2027-V2|S1"
def pair(prefix,visit=1,site="S1",field="DEMO-A",year=2027):
    rows=[]
    for task,c in [("whole",(20,100,30)),("detail",(30,140,40))]:
        b=io.BytesIO();meta=PngImagePlugin.PngInfo();meta.add_text("synthetic_fixture",prefix+"-"+task);Image.new("RGB",(600,600),c).save(b,format="PNG",pnginfo=meta)
        r=photo(prefix+"-"+task,field=field,year=year,visit=visit,site=site,task=task)
        r.update(fixture=False,photo="data:image/png;base64,"+base64.b64encode(b.getvalue()).decode())
        rows.append(r)
    return rows
class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.a=Archive(self.dir/"archive.sqlite");self.a.ingest(pkg(*pair("first"),*pair("second",2),*pair("other",field="DEMO-B"),*pair("future",year=2028)),"owner",ALLOWED);self.m=Monitor(self.a.path,self.dir/"ledger.sqlite")
    def tearDown(self):self.tmp.cleanup()
    def apply(self,action,role="owner",allowed=ALLOWED,track="T1",**kwargs):
        return self.m.apply({"id":kwargs.pop("id",action+"-1"),"track":track,"action":action,**kwargs},role,allowed)
    def start(self,**kwargs):return self.apply("start",**({"pair":KEY,"marker":"FS-001","label":"Unknown","height_mm":10,"same_plant_views":True}|kwargs))
    def request(self,**kwargs):return self.apply("request",**({"visit":"DEMO-A-2027-V2","deadline":"2027-06-19"}|kwargs))
    def submit(self,**kwargs):return self.apply("submit","technician",**({"marker":"FS-001","outcome":"found","reference_checked":True}|kwargs))
    def track(self):return self.m.view("owner",ALLOWED)["tracks"][0]
    def test_complete_workflow(self):
        self.start();self.request();self.submit();self.apply("match",same=True,confirmed=True,height_mm=45);self.apply("label",label="Kochia",confirmed=True)
        t=self.track();self.assertEqual(t["label"],"Kochia");self.assertEqual(len(t["observations"]),2);self.assertEqual(t["observed_mm_per_day"],5);self.assertEqual(t["observations"][0]["height_mm"],10)
        self.assertEqual(self.m.view("owner",ALLOWED)["history"][0]["label"],"Unknown")
        self.assertEqual(self.m.view("technician",ALLOWED)["tracks"],[])
    def test_original_unchanged(self):
        before=self.a.path.read_bytes();self.start();self.request();self.submit();self.apply("match",same=True,confirmed=True,height_mm=20);self.assertEqual(self.a.path.read_bytes(),before)
    def test_idempotency_and_conflict(self):
        self.assertEqual(self.start(),{"added":1});self.assertEqual(self.start(),{"added":0})
        with self.assertRaises(MonitorError):self.start(label="Different")
        self.assertEqual(len(self.m.view("owner",ALLOWED)["history"]),1)
    def test_reject_cross_year_and_field(self):
        self.start()
        for v in ("DEMO-A-2028-V1","DEMO-B-2027-V1","DEMO-C-2027-V1"):
            with self.assertRaises(MonitorError):self.request(visit=v,deadline="2028-12-31")
        self.assertIsNone(self.track()["request"])
    def test_deadline_and_duplicate_marker(self):
        self.start()
        with self.assertRaises(MonitorError):self.request(deadline="2027-06-18")
        with self.assertRaises(MonitorError):self.start(track="T2",id="start-2",pair="DEMO-B-2027-V1|S1")
    def test_tech_permissions(self):
        self.start();self.request()
        t=self.m.view("technician",{"DEMO-A"});self.assertEqual(len(t["tracks"]),1);self.assertNotIn("label",t["tracks"][0]);self.assertNotIn("deadline",t["tracks"][0]["request"]);self.assertEqual(t["history"],[]);self.assertEqual(set(t["pairs"]),{NEXT,"DEMO-A-2028-V1|S1"});self.assertEqual(t["station_candidates"],["DEMO-A-2028-V1|S1"])
        self.assertEqual(self.m.view("technician",{"DEMO-B"})["tracks"],[])
        with self.assertRaises(MonitorError):self.apply("label","technician",label="Kochia",confirmed=True)
        with self.assertRaises(MonitorError):self.submit(allowed={"DEMO-B"})
    def test_marker_mismatch_and_uncertain(self):
        self.start();self.request()
        with self.assertRaises(MonitorError):self.submit(marker="FS-WRONG")
        with self.assertRaises(MonitorError):self.submit(reference_checked=False)
        self.submit(outcome="not_found")
        with self.assertRaises(MonitorError):self.apply("match",same=True,confirmed=True,height_mm=25)
        self.apply("match",same=False);self.assertEqual(len(self.track()["observations"]),1);self.assertIsNone(self.track()["observed_mm_per_day"])
    def test_reserved_pair(self):
        self.start();self.request()
        with self.assertRaises(MonitorError):self.start(track="T2",id="start-2",pair=NEXT,marker="FS-002")
        self.assertNotIn(NEXT,self.m.view("owner",ALLOWED)["unreviewed"])
    def test_same_plant_confirmation_required(self):
        with self.assertRaises(MonitorError):self.start(same_plant_views=False)
        self.start();self.request();self.submit()
        with self.assertRaises(MonitorError):self.apply("match",same=True,confirmed=False)
    def test_retirement_requires_retrieval(self):
        self.start()
        with self.assertRaises(MonitorError):self.apply("retire",retrieved=False)
        self.request()
        with self.assertRaises(MonitorError):self.apply("retire",retrieved=True)
        self.apply("cancel",reason="Treatment needed");self.apply("retire",retrieved=True);self.assertFalse(self.track()["active"])
    def test_backup_reopen(self):
        self.start();self.request();path=self.dir/"backup.sqlite";self.m.backup(path)
        self.assertEqual(Monitor(self.a.path,path).view("owner",ALLOWED),self.m.view("owner",ALLOWED))
        with self.assertRaises(MonitorError):self.m.backup(path)
    def test_corrupt_source_blocked(self):
        self.start()
        with sqlite3.connect(self.a.path) as db:db.execute("UPDATE events SET original=? WHERE id=?", (b"corrupt","first-whole"))
        with self.assertRaises(MonitorError):self.m.view("owner",ALLOWED)
    def register(self,**kwargs):return self.apply("register","technician",**({"pair":KEY,"marker":"FS-001","same_plant_views":True,"permission_and_placement":True}|kwargs))
    def test_registration_and_owner_review(self):
        with self.assertRaises(MonitorError):self.register(permission_and_placement=False)
        self.register();self.assertTrue(self.track()["initial_review_pending"]);self.assertEqual(self.track()["station_status"],"installed_reported")
        with self.assertRaises(MonitorError):self.request()
        with self.assertRaises(MonitorError):self.apply("label",label="Kochia",confirmed=True)
        with self.assertRaises(MonitorError):self.apply("initial_review",label="Unknown",confirmed=False,height_mm=10)
        self.apply("initial_review",label="Unknown",confirmed=True,height_mm=10);self.assertFalse(self.track()["initial_review_pending"])
        self.request();self.submit();self.apply("match",same=True,confirmed=True,height_mm=45);self.assertEqual(self.track()["observed_mm_per_day"],5)
    def test_registered_station_retrieval(self):
        self.register();self.apply("initial_review",label="Unknown",confirmed=True)
        with self.assertRaises(MonitorError):self.apply("retire",retrieved=True)
        self.request()
        with self.assertRaises(MonitorError):self.apply("retrieve","technician",marker="FS-001",retrieved=True)
        self.apply("cancel",reason="Treatment before next visit")
        with self.assertRaises(MonitorError):self.apply("retrieve","technician",marker="FS-002",retrieved=True)
        self.apply("retrieve","technician",marker="FS-001",retrieved=True);self.assertEqual(self.track()["station_status"],"retrieved_reported")
        with self.assertRaises(MonitorError):self.request(id="request-2")
        self.apply("retire",retrieved=True);self.assertFalse(self.track()["active"])
        self.assertEqual(self.m.view("technician",ALLOWED)["tracks"],[])
    def test_station_registration_permissions(self):
        with self.assertRaises(MonitorError):self.register(allowed={"DEMO-B"})
        with self.assertRaises(MonitorError):self.apply("register",pair=KEY,marker="FS-001",same_plant_views=True,permission_and_placement=True)
        self.register()
        with self.assertRaises(MonitorError):self.register(track="T2",id="register-2",marker="FS-002")
        self.assertNotIn(KEY,self.m.view("technician",ALLOWED)["station_candidates"])
        self.assertNotIn("label",self.m.view("technician",ALLOWED)["tracks"][0])
    def test_reused_prior_photo_rejected(self):
        import hashlib
        self.start();self.request()
        # Deliberately replace only fictional later test bytes with a copied earlier image.
        with sqlite3.connect(self.a.path) as db:
            raw=db.execute("SELECT original FROM events WHERE id=?",("first-whole",)).fetchone()[0]
            db.execute("UPDATE events SET original=?,sha256=? WHERE id=?",(raw,hashlib.sha256(raw).hexdigest(),"second-whole"))
        with self.assertRaises(MonitorError):self.submit()
        self.assertIsNone(self.track()["request"]["submitted"])
    def test_individual_image_scope(self):
        pair_meta=self.m.view("owner",ALLOWED)["pairs"][KEY]["photos"]["whole"]
        self.assertNotIn("image",pair_meta);self.assertTrue(pair_meta["image_available"])
        mime,raw=self.m.photo("first-whole","technician",{"DEMO-A"});self.assertEqual(mime,"image/png");self.assertTrue(raw.startswith(b"\x89PNG"))
        with self.assertRaises(MonitorError):self.m.photo("other-whole","technician",{"DEMO-A"})
        with self.assertRaises(MonitorError):self.m.photo("../archive.sqlite","owner",ALLOWED)
    def test_http(self):
        s=make_server(self.a,"owner","tech",monitor=self.m);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f"http://127.0.0.1:{s.server_port}"
        def get(token,path="/api/monitor",data=None):
            h={} if token is None else {"Authorization":"Bearer "+token}
            req=urllib.request.Request(url+path,headers=h,data=json.dumps(data).encode() if data else None)
            return urllib.request.urlopen(req,timeout=3)
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:get(None)
            self.assertEqual(e.exception.code,401)
            self.assertIn(b'src="monitor_app.js"',get(None,"/monitor.html").read());self.assertIn(b"Remote identification queue",get(None,"/monitor_app.js").read())
            self.assertEqual(json.load(get("owner"))["role"],"owner")
            with self.assertRaises(urllib.error.HTTPError) as e:get(None,"/api/monitor/photo/first-whole")
            self.assertEqual(e.exception.code,401)
            image=get("tech","/api/monitor/photo/first-whole");self.assertEqual(image.headers["Cache-Control"],"no-store");self.assertTrue(image.read().startswith(b"\x89PNG"))
            with self.assertRaises(urllib.error.HTTPError):get("tech",data={"id":"X","track":"T1","action":"start"})
        finally:s.shutdown();s.server_close();t.join()
if __name__=="__main__":unittest.main(verbosity=2)

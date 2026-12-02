import tempfile,unittest
from pathlib import Path
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from private_growth_report import report
from test_private_registry import fixture
from test_private_monitor import pairs
from test_noaa_weather import line,S

class GrowthReport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name);self.r=PrivateRegistry(root/'r.sqlite');self.m=fixture();self.r.append(self.m);self.e=PrivateEvidence(root/'e.sqlite',self.r);self.mon=PrivateMonitor(self.e,root/'m.sqlite');self.v1,self.v2=self.m['visits'][:2];self.scope={self.v1['id'],self.v2['id']};self.p1=pairs(self.e,self.m,self.v1);self.p2=pairs(self.e,self.m,self.v2,10);self.i=0
        vals=lambda x:{i:(x," "," ","0") for i in range(1,31)}
        self.raw=("\n".join([line("TMAX",vals(200)),line("TMIN",vals(100)),line("PRCP",vals(20))])).encode()
    def tearDown(self):self.tmp.cleanup()
    def cmd(self,act,role="owner",**kw):
        self.i+=1;return self.mon.apply({"id":"C"+str(self.i),"track":"T1","action":act,**kw},role,self.scope)
    def completed(self):
        self.cmd("register","technician",pair=self.p1,marker="P01",same_plant_views=True,permission_and_placement=True);self.cmd("initial_review",confirmed=True,label="Kochia",height_mm=50);self.cmd("request",visit=self.v2["id"],deadline="2027-06-22");self.cmd("submit","technician",marker="P01",outcome="found",reference_checked=True);self.cmd("match",same=True,confirmed=True,height_mm=120)
    def read(self):
        return report(self.mon,"T1",self.raw,S,"3.35","2027-06-30","America/Chicago",10)
    def test_linked_local_dates_and_originals(self):
        self.completed();before=[p.read_bytes() for p in (self.r.path,self.e.path,self.mon.path)]
        r=self.read();x=r["growth"]["intervals"][0]
        self.assertEqual((x["elapsed_days"],x["gdd_c_days"],x["rain_mm"],x["mm_per_day"]),(7,35,14,10));self.assertEqual(len(r["observation_provenance"]),2);self.assertEqual(r["label"],"Kochia")
        self.assertEqual(before,[p.read_bytes() for p in (self.r.path,self.e.path,self.mon.path)])
    def test_requires_linked_observations(self):
        with self.assertRaises(ValueError):self.read()
        self.cmd("register","technician",pair=self.p1,marker="P01",same_plant_views=True,permission_and_placement=True)
        with self.assertRaises(ValueError):self.read()
if __name__=="__main__":unittest.main(verbosity=2)

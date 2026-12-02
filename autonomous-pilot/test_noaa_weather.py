import unittest,datetime
from noaa_weather import load_dly
from growth_weather import summarize

S="USW00024133"
def line(element,values,year=2027,month=6,station=S):
    out=f"{station}{year:04}{month:02}{element}"
    for day in range(1,32):
        val,m,q,s=values.get(day,(-9999," "," "," "))
        out+=f"{val:5d}{m}{q}{s}"
    assert len(out)==269
    return out
def source(maxv=None,minv=None,rain=None):
    common={i:(200," "," ","0") for i in range(1,4)}
    mins={i:(100," "," ","0") for i in range(1,4)}
    rains={i:(25," "," ","0") for i in range(1,4)}
    return ("\n".join([line("TMAX",common if maxv is None else maxv),line("TMIN",mins if minv is None else minv),line("PRCP",rains if rain is None else rain)])+"\n").encode()
def load(raw,**kw):
    params=dict(station=S,field="DEMO-A",year=2027,start="2027-06-01",end="2027-06-03",version="3.35",accessed="2027-06-04",timezone="America/Chicago");params.update(kw)
    return load_dly(raw,**params)
class NOAA(unittest.TestCase):
    def test_units_and_provenance(self):
        import hashlib
        raw=source();r=load(raw);self.assertEqual(r["daily"][0],{"date":"2027-06-01","tmax_c":20,"tmin_c":10,"precip_mm":2.5});self.assertEqual(len(r["daily"]),3);self.assertEqual(r["source_sha256"],hashlib.sha256(raw).hexdigest());self.assertEqual(r["missing_or_flagged"],[])
    def test_missing_never_zero(self):
        r=load(source(rain={1:(0,"P"," ","0"),2:(0,"T"," ","0"),3:(0," "," ","0")}));self.assertEqual([d["date"] for d in r["daily"]],["2027-06-03"]);self.assertEqual(r["daily"][0]["precip_mm"],0);self.assertEqual(len(r["missing_or_flagged"]),2)
    def test_quality_and_partial(self):
        r=load(source(rain={1:(10," ","X","0"),2:(10,"A"," ","0"),3:(10," "," ","S")}));self.assertFalse(r["daily"]);self.assertEqual(len(r["missing_or_flagged"]),3)
    def test_impossible_temperature(self):
        r=load(source(maxv={1:(-300," "," ","0")}));self.assertFalse(r["daily"]);self.assertIn("minimum exceeds maximum",r["missing_or_flagged"][0]["reasons"])
    def test_station_and_duplicate(self):
        raw=source()
        with self.assertRaises(ValueError):load(raw+raw)
        with self.assertRaises(ValueError):load(raw,station="USW00000000")
        with self.assertRaises(ValueError):load(raw[:-9])
    def test_leap_day(self):
        values={29:(100," "," ","0")}
        raw=("\n".join(line(e,values,2028,2) for e in ("TMAX","TMIN","PRCP"))).encode()
        r=load(raw,year=2028,start="2028-02-29",end="2028-02-29",accessed="2028-03-01");self.assertEqual(r["daily"][0]["date"],"2028-02-29")
    def test_future_and_range_refused(self):
        with self.assertRaises(ValueError):load(source(),accessed="2027-06-02")
        with self.assertRaises(ValueError):load(source(),start="2020-01-01")
    def test_noaa_format_compatible_with_growth(self):
        t={"id":"T1","field":"DEMO-A","year":2027,"label":"Unknown","observations":[{"date":"2027-06-01","height_mm":10},{"date":"2027-06-03","height_mm":20}]}
        a=summarize(t,load(source()),10)["intervals"][0]
        self.assertEqual(a["gdd_c_days"],10);self.assertEqual(a["rain_mm"],5)
if __name__=="__main__":unittest.main(verbosity=2)

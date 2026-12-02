import unittest
from growth_weather import summarize
class Growth(unittest.TestCase):
    def setUp(self):
        self.t={"id":"T1","field":"DEMO-A","year":2027,"label":"Unknown","observations":[{"date":"2027-06-12","height_mm":10},{"date":"2027-06-14","height_mm":30}]}
        self.w={"field":"DEMO-A","year":2027,"source":"fictional","station_or_grid":"demo","dataset_version":"v1","timezone":"UTC","data_kind":"synthetic_fixture","daily":[{"date":"2027-06-12","tmin_c":10,"tmax_c":20,"precip_mm":2},{"date":"2027-06-13","tmin_c":15,"tmax_c":25,"precip_mm":3}]}
    def test_link(self):
        r=summarize(self.t,self.w,10);x=r["intervals"][0];self.assertEqual((x["gdd_c_days"],x["rain_mm"],x["mm_per_day"]),(15,5,10));self.assertAlmostEqual(x["mm_per_gdd"],20/15);self.assertEqual(len(r["weather_sha256"]),64)
    def test_missing(self):
        self.w["daily"].pop();x=summarize(self.t,self.w,10)["intervals"][0];self.assertIsNone(x["gdd_c_days"]);self.assertIsNone(x["rain_mm"]);self.assertEqual(x["missing_weather_days"],["2027-06-13"]);self.assertEqual(x["mm_per_day"],10)
    def test_unmeasured(self):
        self.t["observations"][0]["height_mm"]=None;self.assertIsNone(summarize(self.t,self.w,10)["intervals"][0]["mm_per_day"])
    def test_zero_heat(self):
        x=summarize(self.t,self.w,25)["intervals"][0];self.assertEqual(x["gdd_c_days"],0);self.assertIsNone(x["mm_per_gdd"])
    def test_wrong_field(self):
        self.w["field"]="DEMO-B"
        with self.assertRaises(ValueError):summarize(self.t,self.w,10)
    def test_duplicate(self):
        self.w["daily"].append(self.w["daily"][0])
        with self.assertRaises(ValueError):summarize(self.t,self.w,10)
    def test_bad_measurement(self):
        self.t["observations"][1]["height_mm"]=True
        with self.assertRaises(ValueError):summarize(self.t,self.w,10)
    def test_negative_precip(self):
        self.w["daily"][0]["precip_mm"]=-1
        with self.assertRaises(ValueError):summarize(self.t,self.w,10)
if __name__=="__main__":unittest.main(verbosity=2)

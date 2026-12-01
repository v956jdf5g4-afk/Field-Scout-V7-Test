import hashlib, unittest
from sampling_protocol import summarize, required_independent_draws

class Sampling(unittest.TestCase):
    def setUp(self):
        self.plan={"field_id":"SYNTHETIC","crop_year":2027,"visit_id":"V1","geometry_version":"G1","plan_version":"P1","species":["kochia","waterhemp"],"sites":[{"site_id":"A","kind":"representative","area_m2":.25},{"site_id":"B","kind":"representative","area_m2":.25},{"site_id":"T","kind":"targeted","area_m2":.25}]}
    def row(self,site,k,w,**changes):
        r={key:self.plan[key] for key in ("field_id","crop_year","visit_id","geometry_version","plan_version")}
        r.update(site_id=site,area_m2=.25,counts={"kochia":k,"waterhemp":w},image_sha256=hashlib.sha256(site.encode()).hexdigest(),coverage_verified=True,identity_verified=True,uncertain_plant_ids=[],review_source="qualified_human")
        r.update(changes);return r
    def test_targeted_excluded(self):
        d=summarize(self.plan,[self.row("A",1,2),self.row("B",3,0),self.row("T",100,100)])
        self.assertEqual(d["representative_sample_density_m2"],{"kochia":8.0,"waterhemp":4.0});self.assertFalse(d["field_wide_clearance"]);self.assertEqual(len(d["targeted_findings"]),1)
    def test_missing_never_zero(self):
        d=summarize(self.plan,[self.row("A",0,0)])
        self.assertIsNone(d["representative_sample_density_m2"]);self.assertEqual(d["missing_or_unverified"],["B"])
    def test_unknown_identity(self):
        d=summarize(self.plan,[self.row("A",0,0),self.row("B",0,0,identity_verified=False)])
        self.assertEqual(d["status"],"more_evidence_required")
    def test_missing_species(self):
        d=summarize(self.plan,[self.row("A",0,0),self.row("B",0,0,counts={"kochia":0})]);self.assertIsNone(d["representative_sample_density_m2"])
    def test_unverified_model(self):
        d=summarize(self.plan,[self.row("A",0,0),self.row("B",0,0,review_source="unvalidated_AI")]);self.assertEqual(d["eligible_representative"],1)
    def test_uncertainty(self):
        d=summarize(self.plan,[self.row("A",0,0),self.row("B",0,0,uncertain_plant_ids=["plant1"])]);self.assertIsNone(d["representative_sample_density_m2"])
    def test_no_field_clearance(self):
        d=summarize(self.plan,[self.row("A",0,0),self.row("B",0,0)]);self.assertEqual(d["representative_sample_density_m2"],{"kochia":0.0,"waterhemp":0.0});self.assertFalse(d["field_wide_clearance"])
    def test_other_year(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0,crop_year=2028)])
    def test_other_geometry(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0,geometry_version="G2")])
    def test_duplicate_site(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0),self.row("A",1,0)])
    def test_duplicate_image(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0),self.row("B",0,0,image_sha256=self.row("A",0,0)["image_sha256"])])
    def test_wrong_area(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0,area_m2=1)])
    def test_bad_counts(self):
        with self.assertRaises(ValueError):summarize(self.plan,[self.row("A",0,0,counts={"kochia":True})])
    def test_draws(self):
        self.assertEqual(required_independent_draws(.1,.95),29)
        with self.assertRaises(ValueError):required_independent_draws(0,.95)
if __name__=="__main__":unittest.main(verbosity=2)

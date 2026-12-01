import hashlib,unittest
from field_validation import evaluate,wilson

class FieldValidation(unittest.TestCase):
    def setUp(self):self.protocol={"protocol_id":"demo","provider":"fake","model_version":"v1","dataset_version":"d1","score_threshold":.9}
    def t(self,i,label="bassia scoparia",field="F1",split="holdout",plant=None,**changes):
        r={"sample_id":str(i),"label":label,"field_group":field,"session_id":"S","season":2027,"plant_id":str(i) if plant is None else plant,"label_source":"fixture","label_verified":True,"split":split,"views":{v:hashlib.sha256(f"{i}-{v}".encode()).hexdigest() for v in ("whole","detail")}}
        r.update(changes);return r
    def p(self,t,label="bassia scoparia",score=.95,other=None,**changes):
        r={"sample_id":t["sample_id"],"provider":"fake","model_version":"v1","views":t["views"],"predictions":{"whole":{"label":label,"score":score},"detail":{"label":other or label,"score":score}}};r.update(changes);return r
    def test_negative_and_missing(self):
        a,b,c=self.t(1),self.t(2,"crop"),self.t(3,"amaranthus tuberculatus")
        r=evaluate(self.protocol,[a,b,c],[self.p(a),self.p(b)])
        self.assertEqual((r["accepted"],r["correct"],r["crop_false_weeds"]),(2,1,1))
        self.assertEqual(r["per_species"]["amaranthus tuberculatus"]["recall_including_abstentions"],0)
        self.assertEqual(r["status"],"evidence_for_review_only")
    def test_disagreement_and_low_score(self):
        a,b=self.t(1),self.t(2)
        r=evaluate(self.protocol,[a,b],[self.p(a,other="amaranthus retroflexus"),self.p(b,score=.5)])
        self.assertEqual(r["accepted"],0);self.assertIsNone(r["accepted_precision"])
    def test_field_leak(self):
        with self.assertRaises(ValueError):evaluate(self.protocol,[self.t(1,split="calibration"),self.t(2)],[])
    def test_repeated_plant(self):
        with self.assertRaises(ValueError):evaluate(self.protocol,[self.t(1),self.t(2,plant="1",session_id="S2")],[])
    def test_duplicate_views(self):
        a,b=self.t(1),self.t(2);b["views"]["whole"]=a["views"]["detail"]
        with self.assertRaises(ValueError):evaluate(self.protocol,[a,b],[])
    def test_mixed_model(self):
        a=self.t(1)
        with self.assertRaises(ValueError):evaluate(self.protocol,[a],[self.p(a,model_version="v2")])
    def test_hash_mismatch(self):
        a=self.t(1)
        with self.assertRaises(ValueError):evaluate(self.protocol,[a],[self.p(a,views=self.t(2)["views"])])
    def test_label_unverified(self):
        with self.assertRaises(ValueError):evaluate(self.protocol,[self.t(1,label_verified=False)],[])
    def test_calibration_prediction_not_holdout(self):
        a,b=self.t(1,split="calibration"),self.t(2,field="F2")
        with self.assertRaises(ValueError):evaluate(self.protocol,[a,b],[self.p(a)])
    def test_small_sample_not_certainty(self):
        low,high=wilson(3,3);self.assertLess(low,.5);self.assertGreater(high,.99)
if __name__=="__main__":unittest.main(verbosity=2)

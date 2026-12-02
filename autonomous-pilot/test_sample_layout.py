import copy,math,unittest
from sample_layout import candidates
from private_registry import validate_manifest,FORMAT
from test_private_registry import fixture
from geometry import project
class Layout(unittest.TestCase):
    def setUp(self):self.m=fixture();self.f=self.m['fields'][0];self.fields=self.m['fields']
    def test_reproducible_and_spaced(self):
        a=candidates(self.f,self.fields,5,'SEED',radius_m=10,minimum_spacing_m=30);b=candidates(self.f,self.fields,5,'SEED',radius_m=10,minimum_spacing_m=30);self.assertEqual(a,b);self.assertEqual(a['generated_count'],5);self.assertEqual(a['status'],'candidate_only');self.assertLess(a['approx_eligible_interior_fraction'],1)
        for i,p in enumerate(a['candidate_sites']):
            for q in a['candidate_sites'][:i]:self.assertGreaterEqual(math.hypot(*project([p['longitude'],p['latitude']],[q['longitude'],q['latitude']])),29.99)
        m=copy.deepcopy(self.m);m['snapshotId']='DRAFT';v=m['visits'][0];v['id']='PLAN';v['safe']=False;v['entryValidUntil']=None;v['clearanceSource']=None;v['sites']=a['candidate_sites'];m['visits']=[v];validate_manifest(m)
    def test_hole_not_sampled(self):
        m=copy.deepcopy(self.m);f=m['fields'][0];x,y=f['geometry']['coordinates'][0][0];hole=[[x+.0007,y+.0007],[x+.0013,y+.0007],[x+.0013,y+.0013],[x+.0007,y+.0013],[x+.0007,y+.0007]];f['geometry']['coordinates'].append(hole)
        a=candidates(f,m['fields'],6,'H',radius_m=8,minimum_spacing_m=25)
        for p in a['candidate_sites']:self.assertFalse(x+.0007<=p['longitude']<=x+.0013 and y+.0007<=p['latitude']<=y+.0013)
        self.assertEqual(a['generated_count'],6)
    def test_narrow_field_fails(self):
        f=copy.deepcopy(self.f);x,y=f['geometry']['coordinates'][0][0];f['geometry']['coordinates']=[[[x,y],[x+.0001,y],[x+.0001,y+.002],[x,y+.002],[x,y]]]
        with self.assertRaises(ValueError):candidates(f,[f],1,'N')
    def test_invalid_input(self):
        with self.assertRaises(ValueError):candidates(self.f,self.fields,31,'S')
        with self.assertRaises(ValueError):candidates(self.f,self.fields,1,'S',radius_m=25,minimum_spacing_m=50)
if __name__=='__main__':unittest.main(verbosity=2)

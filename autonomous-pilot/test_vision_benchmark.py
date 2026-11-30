import unittest
from vision_benchmark import metrics

def truth(i,species,group=None,split='holdout'):return {'sample_id':str(i),'species':species,'group_id':group or str(i),'image_sha256':f'{i:064x}','split':split}
def pred(t,species,score=.99):return {'sample_id':t['sample_id'],'species':species,'score':score,'image_sha256':t['image_sha256'],'provider':'synthetic-test','model_version':'v1'}
A='bassia scoparia';B='amaranthus tuberculatus'
class Tests(unittest.TestCase):
 def test_coverage_and_misses(self):
  t=[truth(1,A),truth(2,B),truth(3,B),truth(4,'zea mays')];r=metrics(t,[pred(t[0],'kochia scoparia'),pred(t[1],A),pred(t[2],B,.1)]);self.assertEqual(r['accepted'],2);self.assertEqual(r['accepted_precision'],.5);self.assertEqual(r['coverage'],.5);self.assertEqual(r['per_species'][B]['recall_including_abstentions'],0)
 def test_abstention_digest(self):
  t=[truth(1,A)];p={**pred(t[0],A),'image_sha256':'0'*64};self.assertEqual(metrics(t,[p])['accepted'],0)
 def test_group_leakage(self):
  with self.assertRaises(ValueError):metrics([truth(1,A,'a','calibration'),truth(2,A,'a','holdout')],[])
 def test_duplicate_digest(self):
  t=truth(1,A);other={**t,'sample_id':'2'}
  with self.assertRaises(ValueError):metrics([t,other],[])
 def test_unsupported_species(self):
  t=[truth(1,'zea mays')];self.assertEqual(metrics(t,[pred(t[0],'zea mays')])['accepted'],0)
if __name__=='__main__':unittest.main(verbosity=2)

import unittest
from public_vision_smoke import class_names,candidates,label
class TestPublicSmoke(unittest.TestCase):
 def test_schema(self):
  p={'features':[{'name':'objects','type':{'bbox':{'feature':{'feature':{'dtype':'float64'}}},'category':{'feature':{'names':['Kochia','Corn'],'_type':'ClassLabel'}}}}]};self.assertEqual(class_names(p),['Kochia','Corn']);self.assertEqual(candidates({'objects':{'bbox':[[0,0,120,150],[0,0,20,20]],'category':[0,1]}},class_names(p)),[('bassia scoparia',0,[0,0,120,150])])
 def test_refuses_unknown_class(self):
  with self.assertRaises(ValueError):class_names({'features':[]})
  with self.assertRaises(ValueError):candidates({'objects':{'bbox':[[0,0,120,150]],'category':[2]}},['Kochia'])
 def test_alias(self):self.assertEqual(label('Water Hemp'),'amaranthus tuberculatus')
if __name__=='__main__':unittest.main(verbosity=2)

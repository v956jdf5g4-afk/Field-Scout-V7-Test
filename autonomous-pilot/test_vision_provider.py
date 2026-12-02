import unittest,tempfile,base64,threading,json,urllib.request,urllib.error
from pathlib import Path
from archive import Archive,make_server
from test_archive import photo,pkg
from vision_provider import interpret_pair
class Model:
 provider='mock-provider';version='mock-version'
 def __init__(self,disagree=False):self.disagree=disagree;self.calls=0
 def predict(self,raw):self.calls+=1;return [{'species':'Amaranthus tuberculatus' if self.disagree and self.calls%2==0 else 'Bassia scoparia','score':.99}]
def real(task,site='S1',visit=1):return {**photo('p-'+task+'-'+site+str(visit),task=task,site=site,visit=visit),'fixture':False,'photo':'data:image/png;base64,'+base64.b64encode(b'test bytes '+task.encode()).decode(),'quality':{'state':'basic-pass'}}
class Tests(unittest.TestCase):
 def test_agreement_stays_review(self):self.assertEqual(interpret_pair(Model(),{'whole':b'a','detail':b'b'})['status'],'review_required')
 def test_disagreement(self):self.assertIn('different',interpret_pair(Model(True),{'whole':b'a','detail':b'b'})['reason'])
 def test_persistent_automatic_analysis(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'db.sqlite3';a=Archive(path);m=Model();a.ingest(pkg(real('whole')),'technician',{'DEMO-A'});self.assertEqual(a.analyze_pending(m)['created'],0);a.ingest(pkg(real('detail')),'technician',{'DEMO-A'});self.assertEqual(a.analyze_pending(m)['created'],1);self.assertEqual(a.analyze_pending(m)['created'],0);self.assertEqual(m.calls,2);rows=Archive(path).export_vision();self.assertEqual(len(rows),1);self.assertEqual(rows[0]['evidence']['whole']['id'],'p-whole-S11');self.assertEqual(rows[0]['status'],'review_required');backup=Path(d)/'backup.sqlite3';a.backup(backup);self.assertEqual(Archive(backup).export_vision(),rows)
 def test_fixture_never_runs(self):
  with tempfile.TemporaryDirectory() as d:
   a=Archive(Path(d)/'db');a.ingest(pkg(photo('p1',task='whole'),photo('p2',task='detail')),'owner',{'DEMO-A'});m=Model();self.assertEqual(a.analyze_pending(m)['created'],0);self.assertEqual(m.calls,0)
 def test_provider_failure_preserves_evidence(self):
  class Failing(Model):
   def predict(self,raw):raise RuntimeError('test failure')
  with tempfile.TemporaryDirectory() as d:
   a=Archive(Path(d)/'db');a.ingest(pkg(real('whole'),real('detail')),'owner',{'DEMO-A'});self.assertEqual(a.analyze_pending(Failing())['errors'],1);self.assertEqual(len(a.export({'DEMO-A'})['events']),2);self.assertEqual(a.export_vision(),[]);self.assertEqual(a.analyze_pending(Model())['created'],1)
 def test_no_cross_site_or_visit_pair(self):
  with tempfile.TemporaryDirectory() as d:
   a=Archive(Path(d)/'db');a.ingest(pkg(real('whole'),real('detail',site='S2'),real('detail',visit=2)),'owner',{'DEMO-A'});m=Model();self.assertEqual(a.analyze_pending(m)['created'],0);self.assertEqual(m.calls,0);a.ingest(pkg(real('detail')),'owner',{'DEMO-A'});self.assertEqual(a.analyze_pending(m)['created'],1);self.assertEqual(a.export_vision()[0]['site'],'S1')
 def test_permission(self):
  with tempfile.TemporaryDirectory() as d:
   a=Archive(Path(d)/'db');s=make_server(a,'owner','tech',provider=Model());threading.Thread(target=s.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{s.server_port}'
   def request(path,token,data=None):return json.load(urllib.request.urlopen(urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token},data=None if data is None else json.dumps(data).encode()),timeout=3))
   try:
    request('/api/archive','tech',pkg(real('whole'),real('detail')));self.assertEqual(len(request('/api/vision','owner')['results']),1)
    with self.assertRaises(urllib.error.HTTPError) as e:request('/api/vision','tech')
    self.assertEqual(e.exception.code,403)
   finally:s.shutdown();s.server_close()
if __name__=='__main__':unittest.main(verbosity=2)

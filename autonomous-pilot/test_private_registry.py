import copy,json,sqlite3,tempfile,unittest
from pathlib import Path
from private_registry import PrivateRegistry,RegistryError,validate_manifest,FORMAT,timestamp
from mission_manifest import MANIFEST

def fixture():
    return {'format':FORMAT,'snapshotId':'S1','mode':'synthetic-only','fields':copy.deepcopy(MANIFEST['fields']),'visits':[ {k:copy.deepcopy(v[k]) for k in ('id','fieldId','year','geometryVersion','crop','due','safe','entryValidUntil','sites')}|{'clearanceSource':'synthetic:fixture' if v['safe'] else None} for v in MANIFEST['visits']]}
class Registry(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'registry.sqlite';self.r=PrivateRegistry(self.path);self.m=fixture()
    def tearDown(self):self.tmp.cleanup()
    def test_round_trip_and_idempotency(self):
        self.assertEqual(self.r.append(self.m),1);self.assertEqual(self.r.append(self.m),0);self.assertEqual(self.r.snapshot('S1'),self.m);self.assertEqual(self.r.verify(),{'snapshots':1,'geometry_versions':4,'visits':5})
    def test_snapshot_conflict(self):
        self.r.append(self.m);m=fixture();m['visits'][0]['clearanceSource']='synthetic:other'
        with self.assertRaises(RegistryError):self.r.append(m)
        self.assertEqual(self.r.snapshot('S1'),self.m)
    def test_version_immutable_and_rollback(self):
        self.r.append(self.m);m=fixture();m['snapshotId']='S2';m['visits']=[];m['fields'][0]['crop']='different crop'
        with self.assertRaises(RegistryError):self.r.append(m)
        self.assertEqual(self.r.verify()['snapshots'],1)
    def test_new_snapshot_preserves_old_visit_geometry(self):
        self.r.append(self.m);m=fixture();m['snapshotId']='S2';m['fields'][0]['geometryVersion']='revised';v=m['visits'][0];v['geometryVersion']='revised';v['id']='NEW-VISIT';m['visits']=[v];self.r.append(m)
        self.assertEqual(self.r.resolve_visit(self.m['visits'][0]['id'])[0]['snapshotId'],'S1');self.assertEqual(self.r.resolve_visit('NEW-VISIT')[1]['geometryVersion'],'revised');self.assertEqual(self.r.verify(),{'snapshots':2,'geometry_versions':5,'visits':6})
    def test_duplicate_visit_refused(self):
        self.r.append(self.m);m=fixture();m['snapshotId']='S2'
        with self.assertRaises(RegistryError):self.r.append(m)
        self.assertEqual(self.r.verify()['snapshots'],1)
    def test_scoped_bundle(self):
        self.r.append(self.m);vid=self.m['visits'][0]['id'];b=self.r.assignment_bundle({vid});self.assertEqual(len(b['assignments']),1);self.assertEqual(b['assignments'][0]['field']['id'],'DEMO-A');self.assertNotIn('DEMO-B',json.dumps(b));self.assertNotIn('DEMO-C',json.dumps(b));self.assertEqual(self.r.assignment_bundle(set())['assignments'],[])
        with self.assertRaises(RegistryError):self.r.assignment_bundle({'unknown'})
    def test_topology_and_overlaps(self):
        m=fixture();ring=m['fields'][0]['geometry']['coordinates'][0];ring[1],ring[2]=ring[2],ring[1]
        with self.assertRaises(RegistryError):validate_manifest(m)
        m=fixture();m['fields'][1]['geometry']=copy.deepcopy(m['fields'][0]['geometry'])
        with self.assertRaises(RegistryError):validate_manifest(m)
    def test_bad_sample_geometry_and_tasks(self):
        for key,value in [('longitude',0),('radiusM',26),('tasks',['ground','ground']),('tasks',['unapproved'])]:
            m=fixture();m['visits'][0]['sites'][0][key]=value
            with self.assertRaises(RegistryError):validate_manifest(m)
        m=fixture();m['visits'][0]['sites'][1]['longitude']=m['visits'][0]['sites'][0]['longitude'];m['visits'][0]['sites'][1]['latitude']=m['visits'][0]['sites'][0]['latitude']
        with self.assertRaises(RegistryError):validate_manifest(m)
    def test_clearance_and_schema(self):
        for key,value in [('clearanceSource',None),('entryValidUntil','2020-01-01T00:00:00Z'),('safe',False),('year',2026)]:
            m=fixture();m['visits'][0][key]=value
            with self.assertRaises(RegistryError):validate_manifest(m)
        m=fixture();m['fields'][0]['farmer']='not allowed'
        with self.assertRaises(RegistryError):validate_manifest(m)
    def test_position_checks(self):
        self.r.append(self.m);v=self.m['visits'][0];s=v['sites'][0];t=timestamp(v['due'])*1000;p={'longitude':s['longitude'],'latitude':s['latitude'],'accuracy':4,'timestamp':t}
        self.assertTrue(self.r.verify_position(v['id'],s['id'],p,t));self.assertFalse(self.r.verify_position(v['id'],'other',p,t));self.assertFalse(self.r.verify_position(v['id'],s['id'],p,t+31000));self.assertFalse(self.r.verify_position(v['id'],s['id'],{**p,'accuracy':26},t));self.assertFalse(self.r.verify_position(v['id'],s['id'],p,t-1))
    def test_backup_and_corruption(self):
        self.r.append(self.m);target=Path(self.tmp.name)/'backup.sqlite';before=self.path.read_bytes();self.assertEqual(self.r.backup(target),self.r.verify());self.assertEqual(self.path.read_bytes(),before)
        with self.assertRaises(RegistryError):self.r.backup(target)
        r=PrivateRegistry(target,read_only=True);self.assertEqual(r.snapshot('S1'),self.m)
        with self.assertRaises(RegistryError):r.append(self.m)
        with sqlite3.connect(target) as db:db.execute("UPDATE visits SET payload='{}'")
        with self.assertRaises(RegistryError):r.verify()
    def test_existing_unrelated_db_preserved(self):
        p=Path(self.tmp.name)/'unrelated.sqlite'
        with sqlite3.connect(p) as db:db.execute('CREATE TABLE keep(value TEXT)');db.execute("INSERT INTO keep VALUES('untouched')")
        before=p.read_bytes()
        with self.assertRaises(RegistryError):PrivateRegistry(p)
        self.assertEqual(p.read_bytes(),before)
if __name__=='__main__':unittest.main(verbosity=2)

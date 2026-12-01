"""Cross-language parity and conservative server-only checks using fictional polygons."""
import json,random,subprocess,unittest
from geometry import assign_fix
from mission_manifest import MANIFEST,VISITS,verify_location
from test_archive import photo
NOW=1800000000000
YEAR=2027
X,Y=-100,45
def ring(x0,y0,x1,y1):return [[x0,y0],[x1,y0],[x1,y1],[x0,y1],[x0,y0]]
def field(id,coords,kind='Polygon',year=YEAR):return dict(id=id,year=year,geometryVersion='fictional-v1',geometry={'type':kind,'coordinates':coords})
A=field('A',[ring(X,Y,X+.004,Y+.004)])
B=field('B',[ring(X+.004,Y,X+.008,Y+.004)])
HOLE=field('H',[ring(X,Y,X+.004,Y+.004),ring(X+.001,Y+.001,X+.003,Y+.003)])
CONCAVE=field('C',[[[X,Y],[X+.004,Y],[X+.004,Y+.001],[X+.001,Y+.001],[X+.001,Y+.004],[X,Y+.004],[X,Y]]])
MULTI=field('M',[[ring(X,Y,X+.004,Y+.004)],[ring(X+.02,Y,X+.024,Y+.004)]],'MultiPolygon')
def fix(x=X+.002,y=Y+.002,a=4,t=NOW):return dict(longitude=x,latitude=y,accuracy=a,timestamp=t)
class Geo(unittest.TestCase):
    def test_irregular_not_bbox(self):
        self.assertEqual(assign_fix(fix(),[CONCAVE],YEAR,NOW)['state'],'uncertain')
        self.assertEqual(assign_fix(fix(X+.0005,Y+.002),[CONCAVE],YEAR,NOW)['fieldId'],'C')
    def test_holes(self):
        self.assertEqual(assign_fix(fix(),[HOLE],YEAR,NOW)['state'],'uncertain')
        self.assertEqual(assign_fix(fix(X+.0005,Y+.002),[HOLE],YEAR,NOW)['fieldId'],'H')
        self.assertEqual(assign_fix(fix(X+.001-0.00001,Y+.002),[HOLE],YEAR,NOW)['state'],'uncertain')
    def test_multipolygon(self):
        self.assertEqual(assign_fix(fix(X+.022,Y+.002),[MULTI],YEAR,NOW)['fieldId'],'M')
    def test_overlap_and_adjacent_uncertainty(self):
        self.assertEqual(assign_fix(fix(),[A,{**A,'id':'B'}],YEAR,NOW)['state'],'uncertain')
        self.assertEqual(assign_fix(fix(X+.004-.00001),[A,B],YEAR,NOW)['state'],'uncertain')
    def test_invalid_geometry(self):
        for g in (field('Z',[[[X,Y],[X,Y],[X,Y],[X,Y]]]),field('Z',[[[X,Y],[X+.001,Y],[X,Y+.001],[X+.002,Y]]])):
            self.assertEqual(assign_fix(fix(),[A,g],YEAR,NOW)['state'],'uncertain')
    def test_invalid_location(self):
        for p in (fix(a=True),fix(a=26),fix(a=0),fix(t=NOW+1),fix(t=NOW-30001)):
            self.assertEqual(assign_fix(p,[A],YEAR,NOW)['state'],'uncertain')
    def test_current_archive_integration(self):
        e=photo();v=VISITS[e['visit']];s=v['sites'][0];self.assertTrue(verify_location(e,v,s))
        self.assertFalse(verify_location({**e,'location':{**e['location'],'accuracy':26}},v,s))
    def test_browser_parity(self):
        r=random.Random(42);cases=[]
        for fields in ([A,B],[HOLE],[CONCAVE],[MULTI],[A,{**A,'id':'overlap'}]):
            for _ in range(200):
                p=fix(X+r.uniform(-.0004,.025),Y+r.uniform(-.0004,.0044),r.uniform(1,25))
                cases.append([p,fields,YEAR,NOW])
        # Add explicitly boundary-adjacent and in-hole samples.
        cases += [[fix(X+dx,Y+.002),fields,YEAR,NOW] for fields in ([A,B],[HOLE],[CONCAVE]) for dx in (.00099,.001,.00101,.002,.003,.00399,.004,.00401)]
        code="const E=require('./engine.js');let b='';process.stdin.on('data',x=>b+=x);process.stdin.on('end',()=>console.log(JSON.stringify(JSON.parse(b).map(a=>E.assignGPS(...a)))));"
        out=json.loads(subprocess.check_output(['node','-e',code],input=json.dumps(cases).encode()))
        for c,js in zip(cases,out):
            py=assign_fix(*c);self.assertEqual(py['state'],js['state'],c)
            if py['state']=='assigned':self.assertEqual(py,js,c)
        print('PASS: '+str(len(cases))+' browser/server geometry cases agree')
if __name__=='__main__':unittest.main(verbosity=2)

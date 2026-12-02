"""Private local immutable field/visit registry for synthetic development only.
Validated snapshots retain previous geometry and crop-year context. No network access,
real-field activation, migration, automatic entry clearance or chemical decisions.
Install Shapely 2.1.2 for strict topology preflight; missing dependency fails closed.
"""
import argparse, datetime, hashlib, json, math, re, sqlite3
from contextlib import closing,contextmanager
from pathlib import Path
from geometry import assign_fix,polygons,project

FORMAT='field-scout-private-snapshot-v1'
TASKS={'ground','whole','detail'}
ID=re.compile(r'[A-Za-z0-9_-]{1,100}\Z')
VERSION=91
class RegistryError(ValueError):pass

def reject(condition,message):
    if condition:raise RegistryError(message)
def valid_id(value):return isinstance(value,str) and bool(ID.fullmatch(value))
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def timestamp(value):
    reject(not isinstance(value,str),'Timestamp required')
    try:d=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError as e:raise RegistryError('Invalid timestamp') from e
    reject(d.tzinfo is None,'Explicit timezone required')
    return d.timestamp()
def finite(value):return type(value) in (int,float) and math.isfinite(value)
def exact(obj,keys,where):reject(not isinstance(obj,dict) or set(obj)!=set(keys),f'Unexpected or missing {where} properties')

def validate_manifest(manifest):
    """Reject invalid topology, overlap and ambiguous sample locations; never repair silently."""
    try:from shapely.geometry import shape
    except ImportError as e:raise RegistryError('Install pinned Shapely before geometry preflight') from e
    exact(manifest,('format','snapshotId','mode','fields','visits'),'snapshot')
    reject(manifest['format']!=FORMAT or manifest['mode']!='synthetic-only' or not valid_id(manifest['snapshotId']),'Synthetic-only snapshot identity required')
    fields=manifest['fields'];visits=manifest['visits']
    reject(not isinstance(fields,list) or not 1<=len(fields)<=1000 or not isinstance(visits,list) or len(visits)>10000,'Invalid or oversized snapshot')
    fieldmap={};shapes={}
    for f in fields:
        exact(f,('id','year','geometryVersion','crop','geometry'),'field')
        reject(not valid_id(f['id']) or type(f['year']) is not int or not 1900<=f['year']<=2200 or not valid_id(f['geometryVersion']) or not isinstance(f['crop'],str) or not 1<=len(f['crop'].strip())<=80,'Invalid field identity or crop year')
        key=(f['id'],f['year']);reject(key in fieldmap,'Duplicate field/crop-year snapshot')
        exact(f['geometry'],('type','coordinates'),'geometry')
        try:
            polys=polygons(f['geometry']);g=shape(f['geometry'])
        except Exception as e:raise RegistryError('Invalid or unsupported field geometry') from e
        reject(g.is_empty or not g.is_valid or g.area<=0 or g.bounds[1]<-70 or g.bounds[3]>70 or g.bounds[2]-g.bounds[0]>1 or g.bounds[3]-g.bounds[1]>1,'Invalid field topology or unsupported local projection')
        fieldmap[key]=f;shapes[key]=g
    # Same-year field interiors must not overlap. Touching boundaries are allowed,
    # but GPS acceptance must clear the accuracy buffer around every boundary.
    from shapely.strtree import STRtree
    for year in {f['year'] for f in fields}:
        keys=[k for k in shapes if k[1]==year];gs=[shapes[k] for k in keys];tree=STRtree(gs)
        for i,g in enumerate(gs):
            for j in tree.query(g,predicate='intersects'):
                if int(j)>i:reject(g.intersection(gs[int(j)]).area>0,'Overlapping same-year field interiors; resolve boundaries first')
    visit_ids=set()
    for v in visits:
        exact(v,('id','fieldId','year','geometryVersion','crop','due','safe','entryValidUntil','clearanceSource','sites'),'visit')
        reject(not valid_id(v['id']) or v['id'] in visit_ids or not valid_id(v['fieldId']) or type(v['year']) is not int or type(v['safe']) is not bool,'Invalid or duplicate visit identity')
        visit_ids.add(v['id']);f=fieldmap.get((v['fieldId'],v['year']))
        reject(not f or v['geometryVersion']!=f['geometryVersion'] or v['crop']!=f['crop'],'Visit field/year/version mismatch')
        due=timestamp(v['due'])
        if v['safe']:
            reject(not isinstance(v['clearanceSource'],str) or not v['clearanceSource'].startswith('synthetic:') or len(v['clearanceSource'])>500,'Explicit synthetic clearance provenance required')
            reject(timestamp(v['entryValidUntil'])<due,'Clearance expires before visit')
        else:reject(v['entryValidUntil'] is not None or v['clearanceSource'] is not None,'Blocked visit cannot carry active clearance')
        sites=v['sites'];reject(not isinstance(sites,list) or not 1<=len(sites)<=30,'Invalid sampling sites')
        ids=set();previous=[]
        for s in sites:
            exact(s,('id','longitude','latitude','radiusM','tasks'),'site')
            reject(not valid_id(s['id']) or s['id'] in ids or not all(finite(s[k]) for k in ('longitude','latitude','radiusM')) or not 5<=s['radiusM']<=25,'Invalid sampling site')
            ids.add(s['id']);tasks=s['tasks'];reject(not isinstance(tasks,list) or not tasks or not all(isinstance(t,str) and t in TASKS for t in tasks) or len(set(tasks))!=len(tasks),'Invalid sampling tasks')
            fix={'longitude':s['longitude'],'latitude':s['latitude'],'accuracy':s['radiusM'],'timestamp':due*1000}
            assigned=assign_fix(fix,fields,v['year'],due*1000)
            reject(assigned.get('fieldId')!=v['fieldId'] or assigned.get('geometryVersion')!=v['geometryVersion'],'Sampling site lacks safe geometric clearance')
            for p in previous:
                d=math.hypot(*project([s['longitude'],s['latitude']],[p['longitude'],p['latitude']]))
                reject(d<=s['radiusM']+p['radiusM']+2,'Overlapping sampling location tolerances')
            previous.append(s)
    return json.loads(canonical(manifest))

class PrivateRegistry:
    """An independent SQLite database. No source registry data served by static HTML."""
    def __init__(self,path,*,read_only=False):
        self.path=Path(path).resolve(strict=read_only);self.read_only=read_only
        with self.db() as db:
            ver=db.execute('PRAGMA user_version').fetchone()[0];tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            expected={'snapshots','geometries','visits'}
            reject(ver not in (0,VERSION) or tables and (ver!=VERSION or tables!=expected),'Unrecognized registry; preserve existing file')
            if read_only:reject(ver!=VERSION or tables!=expected,'Unrecognized read-only registry')
            else:db.executescript('''CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,digest TEXT NOT NULL,payload TEXT NOT NULL); CREATE TABLE IF NOT EXISTS geometries(field TEXT NOT NULL,year INTEGER NOT NULL,version TEXT NOT NULL,digest TEXT NOT NULL,PRIMARY KEY(field,year,version)); CREATE TABLE IF NOT EXISTS visits(id TEXT PRIMARY KEY,snapshot TEXT NOT NULL,payload TEXT NOT NULL); PRAGMA user_version=91;''')
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=10) if self.read_only else sqlite3.connect(self.path,timeout=10)) as db:
            db.row_factory=sqlite3.Row
            with db:yield db
    def append(self,manifest):
        reject(self.read_only,'Registry is read-only');data=validate_manifest(manifest);sid=data['snapshotId'];payload=canonical(data);h=digest(data)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT digest,payload FROM snapshots WHERE id=?',(sid,)).fetchone()
            if old:
                reject(old['digest']!=h or old['payload']!=payload,'Snapshot ID conflicts with immutable prior snapshot');return 0
            for f in data['fields']:
                key=(f['id'],f['year'],f['geometryVersion']);d=digest(f)
                prior=db.execute('SELECT digest FROM geometries WHERE field=? AND year=? AND version=?',key).fetchone()
                reject(prior and prior['digest']!=d,'Field/crop-year/geometry version already denotes different data; create a new version')
                db.execute('INSERT OR IGNORE INTO geometries VALUES(?,?,?,?)',(*key,d))
            for v in data['visits']:
                reject(db.execute('SELECT 1 FROM visits WHERE id=?',(v['id'],)).fetchone() is not None,'Visit ID already belongs to an immutable snapshot; use a new visit ID')
                db.execute('INSERT INTO visits VALUES(?,?,?)',(v['id'],sid,canonical(v)))
            db.execute('INSERT INTO snapshots VALUES(?,?,?)',(sid,h,payload));return 1
    def _snapshot(self,db,sid):
        r=db.execute('SELECT digest,payload FROM snapshots WHERE id=?',(sid,)).fetchone();reject(r is None,'Unknown snapshot')
        d=json.loads(r['payload']);reject(digest(d)!=r['digest'] or d['snapshotId']!=sid,'Snapshot integrity failure')
        return d
    def snapshot(self,sid):
        with self.db() as db:return self._snapshot(db,sid)
    def resolve_visit(self,visit_id):
        with self.db() as db:
            r=db.execute('SELECT snapshot,payload FROM visits WHERE id=?',(visit_id,)).fetchone();reject(r is None,'Unknown visit')
            manifest=self._snapshot(db,r['snapshot']);v=next((x for x in manifest['visits'] if x['id']==visit_id),None)
            reject(v is None or canonical(v)!=r['payload'],'Visit/snapshot integrity failure');return manifest,v
    def identity(self):
        # First immutable snapshot identifies this registry lineage, including restored copies.
        with self.db() as db:
            row=db.execute('SELECT id FROM snapshots ORDER BY rowid LIMIT 1').fetchone()
            reject(row is None,'Registry has no initial snapshot')
            return hashlib.sha256(('field-scout-registry-v1:'+digest(self._snapshot(db,row['id']))).encode()).hexdigest()
    def assignment_bundle(self,allowed_visits):
        """Server-side scope input only. Never let client choose this list as authorization."""
        reject(not isinstance(allowed_visits,(set,frozenset,list,tuple)) or len(allowed_visits)>10000 or not all(valid_id(v) for v in allowed_visits),'Invalid authorized visit scope')
        result=[]
        for vid in sorted(set(allowed_visits)):
            m,v=self.resolve_visit(vid)
            f=next(x for x in m['fields'] if x['id']==v['fieldId'] and x['year']==v['year'])
            # No unrelated fields/visits, farmer data, or full private snapshot contents.
            result.append({'snapshotId':m['snapshotId'],'snapshotSha256':digest(m),'visit':v,'field':f})
        return {'format':'field-scout-scoped-assignments-v1','mode':'synthetic-only','assignments':result}
    def verify_position(self,visit_id,site_id,fix,now_ms):
        m,v=self.resolve_visit(visit_id);s=next((x for x in v['sites'] if x['id']==site_id),None)
        if not s or not finite(now_ms) or not v['safe'] or not timestamp(v['due'])*1000<=now_ms<=timestamp(v['entryValidUntil'])*1000:return False
        assigned=assign_fix(fix,m['fields'],v['year'],now_ms)
        if assigned.get('fieldId')!=v['fieldId'] or assigned.get('geometryVersion')!=v['geometryVersion']:return False
        distance=math.hypot(*project([fix['longitude'],fix['latitude']],[s['longitude'],s['latitude']]))
        return distance+fix['accuracy']<=s['radiusM']
    def verify(self):
        with self.db() as db:
            reject(db.execute('PRAGMA integrity_check').fetchone()[0]!='ok','Registry integrity failure')
            snapshots=[self._snapshot(db,r['id']) for r in db.execute('SELECT id FROM snapshots ORDER BY id')]
            expected_visits={};expected_geometries={}
            for m in snapshots:
                validate_manifest(m)
                for f in m['fields']:
                    k=(f['id'],f['year'],f['geometryVersion']);d=digest(f);reject(k in expected_geometries and expected_geometries[k]!=d,'Historical geometry conflict');expected_geometries[k]=d
                for v in m['visits']:
                    reject(v['id'] in expected_visits,'Historical visit conflict');expected_visits[v['id']]=(m['snapshotId'],canonical(v))
            actual_visits={r['id']:(r['snapshot'],r['payload']) for r in db.execute('SELECT * FROM visits')}
            actual_geometries={(r['field'],r['year'],r['version']):r['digest'] for r in db.execute('SELECT * FROM geometries')}
            reject(actual_visits!=expected_visits or actual_geometries!=expected_geometries,'Registry index integrity failure')
            return {'snapshots':len(snapshots),'geometry_versions':len(expected_geometries),'visits':len(expected_visits)}
    def backup(self,destination):
        dest=Path(destination).resolve();reject(dest==self.path or dest.exists(),'Backup must be a new separate file')
        with dest.open('xb'):pass
        with self.db() as src,closing(sqlite3.connect(dest)) as dst:src.backup(dst)
        return PrivateRegistry(dest,read_only=True).verify()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('registry',type=Path);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('append');a.add_argument('manifest',type=Path);sub.add_parser('verify');b=sub.add_parser('backup');b.add_argument('destination',type=Path)
    args=p.parse_args();r=PrivateRegistry(args.registry,read_only=args.action!='append')
    if args.action=='append':result={'added':r.append(json.loads(args.manifest.read_text(encoding='utf-8'))),**r.verify()}
    elif args.action=='backup':result=r.backup(args.destination)
    else:result=r.verify()
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()

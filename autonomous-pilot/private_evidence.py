"""Separate synthetic-only evidence archive backed by immutable private assignment snapshots.
No migration of legacy archive; no network by itself; never use actual customer data yet.
Authorization is explicit visit scope provided by the server, not client-selected field IDs.
"""
import base64,hashlib,io,json,re,sqlite3,math,datetime
from pathlib import Path
from contextlib import closing,contextmanager
from private_registry import PrivateRegistry,RegistryError,digest,timestamp,valid_id,exact,reject,canonical
from archive import parse_photo,Rejected,SYNC_MAX,MAX_PHOTO

FORMAT='field-scout-private-evidence-v1'
MANIFEST_FORMAT='field-scout-private-evidence-manifest-v1'
VERSION=92
BATCH_LIMIT=16
BATCH_BYTES=256*1024
HEX=re.compile(r'[a-f0-9]{64}\Z')
BASE={'id','type','visit','snapshotId','snapshotSha256','field','year','geometryVersion','site','at'}
EXTRA={'photo':{'task','fixture','location','quality','photo'},'help':{'task','reason'},'no_target':{'groundId','reason','location','fixture'},'review':{'note','evidenceIds'},'resolved':{'target'}}
class EvidenceError(ValueError):pass

def require(condition,message):
    if not condition:raise EvidenceError(message)
def same_json(a,b):
    # JSON has one numeric type. Browser serialization turns 4.0 into 4.
    # Accept equal finite numbers, but never confuse booleans with numbers.
    if type(a) in (int,float) and type(b) in (int,float):return a==b
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(same_json(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(same_json(x,y) for x,y in zip(a,b))
    return a==b

def validate_raster(mime,raw):
    require(mime in ('image/jpeg','image/png','image/webp'),'Private trial supports original JPEG, PNG or WebP only; unsupported formats require a retake, never silently convert')
    try:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            require({'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}.get(im.format)==mime,'Image bytes do not match MIME type')
            require(320<=im.width and 240<=im.height and im.width*im.height<=50_000_000,'Image dimensions outside supported trial limits')
            im.verify()
    except EvidenceError:raise
    except Exception as e:raise EvidenceError('Cannot verify original raster image') from e

def validate_event(row,registry):
    require(isinstance(row,dict),'Event must be an object');typ=row.get('type');require(typ in EXTRA,'Unsupported event type')
    require(set(row)==BASE|EXTRA[typ],'Missing or unexpected event properties')
    require(all(valid_id(row.get(k)) for k in ('id','visit','snapshotId','field','geometryVersion','site')) and type(row['year']) is int and isinstance(row['snapshotSha256'],str) and HEX.fullmatch(row['snapshotSha256']) is not None,'Invalid event context identity')
    at=timestamp(row['at']);require(1900<=datetime.datetime.fromtimestamp(at,datetime.timezone.utc).year<=2200,'Invalid capture timestamp')
    m,v=registry.resolve_visit(row['visit']);require(row['snapshotId']==m['snapshotId'] and row['snapshotSha256']==digest(m) and row['field']==v['fieldId'] and row['year']==v['year'] and row['geometryVersion']==v['geometryVersion'],'Snapshot, field, crop year or geometry version mismatch')
    site=next((x for x in v['sites'] if x['id']==row['site']),None);require(site is not None,'Unknown sampling site')
    meta=dict(row);raw=mime=key=None
    if typ in ('photo','help'):require(row['task'] in site['tasks'],'Task not assigned at this site')
    if typ in ('photo','no_target'):
        require(type(row['fixture']) is bool and isinstance(row['location'],dict),'Explicit capture provenance required')
        loc=row['location'];require(set(loc)=={'longitude','latitude','accuracy','timestamp','source'},'Unexpected location data')
        require(loc['source']==('simulated' if row['fixture'] else 'device-test'),'Simulated and device evidence cannot be confused')
        require(registry.verify_position(row['visit'],row['site'],loc,at*1000),'Location uncertain, outside assignment, stale or clearance expired')
    if typ=='photo':
        q=row['quality'];require(isinstance(q,dict) and set(q)=={'state'} and q['state']==('fixture' if row['fixture'] else 'basic-pass'),'Explicit technical image screening status required')
        mime,raw=parse_photo(row);validate_raster(mime,raw);meta.pop('photo');key='|'.join((row['visit'],row['site'],row['task']))
    elif typ=='no_target':
        require('ground' in site['tasks'] and bool({'whole','detail'}&set(site['tasks'])) and valid_id(row['groundId']) and row['reason']=='no_distinct_target_visible','Explicit ground evidence and visible-target outcome required')
        key='outcome|'+row['visit']+'|'+row['site']+'|no_target'
    elif typ=='help':
        # Deliberately allowed when clearance is absent: an operator must be able to report
        # unsafe access without entering a field or fabricating a GPS position.
        require(isinstance(row['reason'],str) and 0<len(row['reason'].strip())<=1000,'Explicit help reason required')
    elif typ=='review':
        ids=row['evidenceIds'];require(isinstance(row['note'],str) and 0<len(row['note'].strip())<=10000 and isinstance(ids,list) and 1<=len(ids)<=90 and all(valid_id(x) for x in ids) and len(set(ids))==len(ids),'Explicit review evidence and judgment required')
    elif typ=='resolved':require(valid_id(row['target']),'Explicit help reference required')
    canonical(meta);return meta,mime,raw,key

class PrivateEvidence:
    def __init__(self,path,registry,*,read_only=False):
        self.path=Path(path).resolve(strict=read_only);self.registry=registry;self.read_only=read_only
        require(self.path!=registry.path,'Evidence and registry must be separate databases')
        with self.db() as db:
            ver=db.execute('PRAGMA user_version').fetchone()[0];tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            require(ver in (0,VERSION) and (not tables or ver==VERSION and tables=={'private_events'}),'Unrecognized evidence store; preserve existing file')
            if read_only:require(ver==VERSION and tables=={'private_events'},'Unrecognized read-only evidence store')
            else:db.executescript('''CREATE TABLE IF NOT EXISTS private_events(id TEXT PRIMARY KEY, visit TEXT NOT NULL, field TEXT NOT NULL, year INTEGER NOT NULL, snapshot TEXT NOT NULL, type TEXT NOT NULL, photo_key TEXT UNIQUE, metadata TEXT NOT NULL,mime TEXT, original BLOB, sha256 TEXT); CREATE INDEX IF NOT EXISTS private_visit_idx ON private_events(visit); PRAGMA user_version=92;''')
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=10) if self.read_only else sqlite3.connect(self.path,timeout=10)) as db:
            db.row_factory=sqlite3.Row
            with db:yield db
    @staticmethod
    def _links(db,meta):
        if meta['type']=='review':ids=meta['evidenceIds'];kinds={'photo','no_target'}
        elif meta['type']=='resolved':ids=[meta['target']];kinds={'help'}
        elif meta['type']=='no_target':ids=[meta['groundId']];kinds={'photo'}
        else:return
        for ident in ids:
            r=db.execute('SELECT metadata,original,sha256 FROM private_events WHERE id=?',(ident,)).fetchone();require(r is not None,'Referenced evidence is missing')
            m=json.loads(r['metadata']);require(m['type'] in kinds and all(m[k]==meta[k] for k in ('visit','site','snapshotId','snapshotSha256','field','year','geometryVersion')),'Referenced evidence belongs to another assignment or type')
            if m['type']=='photo':require(isinstance(r['original'],bytes) and hashlib.sha256(r['original']).hexdigest()==r['sha256'],'Referenced original image digest mismatch')
            if meta['type']=='no_target':
                require(m.get('task')=='ground' and m['fixture']==meta['fixture'] and 0<=timestamp(meta['at'])-timestamp(m['at'])<=1800,'Outcome requires original ground photo from same sampling point within 30 minutes')
            if meta['type']=='review' and m['type']=='no_target':
                require(m['groundId'] in ids,'Review of visible-target outcome must include its ground image')
                PrivateEvidence._links(db,m)
    def ingest(self,package,role,allowed_visits):
        require(not self.read_only and role in ('owner','technician'),'Access denied')
        require(isinstance(package,dict) and set(package)=={'format','event'} and package['format']==FORMAT,'Invalid private evidence package')
        row=package['event'];require(isinstance(row,dict) and row.get('visit') in allowed_visits,'Visit not authorized')
        require(role=='owner' or row.get('type') in ('photo','help','no_target'),'Technician cannot record consultant judgment or resolution')
        meta,mime,raw,key=validate_event(row,self.registry);val=canonical(meta);h=hashlib.sha256(raw).hexdigest() if raw is not None else None
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');prior=db.execute('SELECT metadata,mime,original,sha256 FROM private_events WHERE id=?',(meta['id'],)).fetchone()
            if prior:
                require((prior['metadata'],prior['mime'],prior['original'],prior['sha256'])==(val,mime,raw,h),'Conflicting immutable event ID');return 0
            self._links(db,meta)
            try:db.execute('INSERT INTO private_events VALUES(?,?,?,?,?,?,?,?,?,?,?)',(meta['id'],meta['visit'],meta['field'],meta['year'],meta['snapshotId'],meta['type'],key,val,mime,raw,h))
            except sqlite3.IntegrityError as e:raise EvidenceError('Conflicting photo task; retain original and resolve explicitly') from e
            return 1
    def _unpack(self,row,manifest=False):
        m=json.loads(row['metadata']);require((m['id'],m['visit'],m['field'],m['year'],m['snapshotId'],m['type'])==(row['id'],row['visit'],row['field'],row['year'],row['snapshot'],row['type']),'Evidence index integrity failure')
        # Registry digest binding survives registry replacement: no silently reassigning old images.
        snapshot,v=self.registry.resolve_visit(m['visit']);require(snapshot['snapshotId']==m['snapshotId'] and digest(snapshot)==m['snapshotSha256'] and (v['fieldId'],v['year'],v['geometryVersion'])==(m['field'],m['year'],m['geometryVersion']) and any(s['id']==m['site'] for s in v['sites']),'Evidence snapshot integrity failure')
        require((m['type']=='photo')==(row['original'] is not None),'Evidence type and original image mismatch')
        if row['original'] is not None:
            require(hashlib.sha256(row['original']).hexdigest()==row['sha256'],'Original image digest mismatch')
            require(row['mime'] in ('image/jpeg','image/png','image/webp') and 0<len(row['original'])<=MAX_PHOTO,'Original size or MIME invalid')
            m['photo']={'sha256':row['sha256'],'mime':row['mime'],'bytes':len(row['original'])} if manifest else 'data:'+row['mime']+';base64,'+base64.b64encode(row['original']).decode('ascii')
        return m
    def photo_probe(self,descriptor,role,allowed_visits):
        """Read-only exact metadata + actual-byte digest receipt; never inserts a row."""
        self._validate_probe(descriptor,role,allowed_visits)
        with self.db() as db:
            return {'present':self._probe_row(db,descriptor)}
    def _validate_probe(self,descriptor,role,allowed_visits):
        require(role in ('owner','technician') and isinstance(descriptor,dict) and descriptor.get('type')=='photo' and set(descriptor)==BASE|EXTRA['photo'],'Invalid photo probe')
        require(valid_id(descriptor.get('id')) and valid_id(descriptor.get('visit')) and descriptor['visit'] in allowed_visits,'Visit not authorized')
        ph=descriptor['photo'];require(isinstance(ph,dict) and set(ph)=={'sha256','mime','bytes'} and isinstance(ph['sha256'],str) and HEX.fullmatch(ph['sha256']) and ph['mime'] in ('image/jpeg','image/png','image/webp') and type(ph['bytes']) is int and 0<ph['bytes']<=MAX_PHOTO,'Invalid photo descriptor')
    def _probe_row(self,db,descriptor):
        row=db.execute("SELECT * FROM private_events WHERE id=? AND visit=?",(descriptor['id'],descriptor['visit'])).fetchone()
        if row is None:return False
        require(row['type']=='photo' and same_json(self._unpack(row,manifest=True),descriptor),'Conflicting immutable photo ID or original bytes')
        return True
    def photo_batch_probe(self,descriptors,role,allowed_visits):
        """Bounded read-only batch. Entire request fails on any invalid or conflicting item."""
        require(isinstance(descriptors,list) and 1<=len(descriptors)<=BATCH_LIMIT,'Invalid photo batch size')
        require(len(json.dumps(descriptors,allow_nan=False).encode())<=BATCH_BYTES,'Photo batch exceeds metadata limit')
        allowed_visits=set(allowed_visits)
        seen=set();receipts=[]
        for d in descriptors:
            self._validate_probe(d,role,allowed_visits)
            require(d['id'] not in seen,'Duplicate photo descriptor')
            seen.add(d['id'])
        with self.db() as db:
            db.execute('BEGIN')
            for d in descriptors:
                receipts.append({'id':d['id'],'present':self._probe_row(db,d)})
        return {'receipts':receipts}
    def original(self,ident,role,allowed_visits):
        require(role in ('owner','technician') and valid_id(ident),'Image unavailable')
        with self.db() as db:
            row=db.execute("SELECT * FROM private_events WHERE id=? AND type='photo'",(ident,)).fetchone()
            require(row is not None and row['visit'] in allowed_visits,'Image unavailable')
            self._unpack(row,manifest=True)
            return row['mime'],row['original']
    def page(self,role,allowed_visits,phase=0,after=0,upper=None,manifest=0,limit=1):
        require(role in ('owner','technician') and type(phase) is int and phase in (0,1) and type(after) is int and 0<=after<=2**53-1 and (upper is None or type(upper) is int and after<=upper<=2**53-1),'Invalid private replay cursor')
        require(type(manifest) is int and manifest in (0,1),'Invalid manifest mode')
        require(type(limit) is int and 1<=limit<=BATCH_LIMIT and (manifest or limit==1),'Invalid manifest batch size')
        visits=sorted(set(allowed_visits))
        with self.db() as db:
            db.execute('BEGIN');latest=db.execute('SELECT COALESCE(MAX(rowid),0) FROM private_events').fetchone()[0];ceiling=latest if upper is None else upper
            require(after<=ceiling<=latest,'Archive changed; restart replay');result={'format':MANIFEST_FORMAT if manifest else FORMAT,'events':[],'phase':phase,'after':after,'upper':ceiling,'done':False}
            if not visits:
                result.update(phase=1,after=0,done=True);return result
            sql='SELECT rowid,* FROM private_events WHERE rowid>? AND rowid<=? AND visit IN ('+','.join('?' for _ in visits)+')'
            if role=='technician':sql+=" AND type IN ('photo','help','no_target','resolved')"
            sql+=" AND type IN ('review','resolved')" if phase==1 else " AND type IN ('photo','help','no_target')"
            for row in db.execute(sql+' ORDER BY rowid LIMIT ?',(after,ceiling,*visits,limit)):
                m=self._unpack(row,manifest=bool(manifest))
                candidate={**result,'events':result['events']+[m],'after':row['rowid']}
                if len(json.dumps(candidate,allow_nan=False).encode())>(BATCH_BYTES if manifest and limit>1 else SYNC_MAX):
                    require(bool(result['events']),'Stored event exceeds bounded replay size')
                    break
                result=candidate
            if not result['events']:
                if phase==0:result.update(phase=1,after=0)
                else:result['done']=True
            return result
    def verify(self):
        with self.db() as db:
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','Evidence database integrity failure')
            count=photos=0
            for row in db.execute('SELECT * FROM private_events ORDER BY rowid'):
                m=self._unpack(row);meta,mime,raw,key=validate_event(m,self.registry)
                require((canonical(meta),mime,raw,key)==(row['metadata'],row['mime'],row['original'],row['photo_key']),'Evidence reconstruction mismatch');self._links(db,meta)
                count+=1;photos+=meta['type']=='photo'
            return {'events':count,'photos':photos}
    def backup(self,destination):
        dest=Path(destination).resolve();require(dest not in (self.path,self.registry.path) and not dest.exists(),'Backup must be a new separate file')
        with dest.open('xb'):pass
        with self.db() as src,closing(sqlite3.connect(dest)) as dst:src.backup(dst)
        return PrivateEvidence(dest,self.registry,read_only=True).verify()

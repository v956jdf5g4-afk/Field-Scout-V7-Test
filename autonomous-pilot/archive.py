"""Private local synthetic archive. No cloud, no charges, no production data.
Use only on loopback. Run with Python 3.10+; storage is additive SQLite.
"""
import argparse, base64, binascii, datetime, hashlib, hmac, json, os, re, secrets, sqlite3, threading
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import ipaddress, ssl
from contextlib import contextmanager,closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mission_manifest import MANIFEST,VISITS,FIELDS,context,verify_location,photo_key
FORMAT='field-scout-synthetic-v03'
MAX_PHOTO=20*1024*1024
MAX_REQUEST=100*1024*1024
SYNC_MAX=32*1024*1024
from vision_provider import interpret_pair
ID=re.compile(r'^[A-Za-z0-9_-]{1,100}$')
IMAGE=re.compile(r'^data:(image/(?:jpeg|png|webp|gif|heic|heif|svg\+xml));base64,([A-Za-z0-9+/=]+)$')

class Rejected(ValueError): pass

def canonical(row):return json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def ident(s):return isinstance(s,str) and bool(ID.fullmatch(s))
def time_ok(s):
    if not isinstance(s,str):return False
    try:return datetime.datetime.fromisoformat(s.replace('Z','+00:00')).tzinfo is not None
    except ValueError:return False

def finite(v):return type(v) in (int,float) and -1e12<v<1e12

def parse_photo(row):
    if not isinstance(row.get('photo'),str):raise Rejected('Missing original image')
    m=IMAGE.fullmatch(row['photo'])
    if not m:raise Rejected('Invalid image encoding')
    mime=m.group(1)
    try:raw=base64.b64decode(m.group(2),validate=True)
    except binascii.Error:raise Rejected('Invalid image bytes')
    if not raw or len(raw)>MAX_PHOTO:raise Rejected('Invalid image size')
    if mime=='image/svg+xml' and (not row.get('fixture') or len(raw)>50000):raise Rejected('SVG only permitted for synthetic examples')
    # Preserve bytes exactly; never render untrusted SVG on the server.
    return mime,raw

def normalize(row):
    if not isinstance(row,dict):raise Rejected('Invalid event')
    typ=row.get('type')
    if not ident(row.get('id')) or not time_ok(row.get('at')) or typ not in ('photo','help','resolved','review'):raise Rejected('Invalid event identity')
    try:v,site=context(row);canonical(row)
    except (ValueError,TypeError,OverflowError) as e:raise Rejected(str(e))
    meta=dict(row);raw=None;mime=None;key=None
    if typ=='photo':
        try:valid=verify_location(row,v,site)
        except (ValueError,TypeError,OverflowError):valid=False
        if row.get('photoKey')!=photo_key(row) or not valid or type(row.get('fixture')) is not bool:raise Rejected('Invalid photo context')
        mime,raw=parse_photo(row);meta.pop('photo');key=row['photoKey']
    elif typ=='resolved':
        if not ident(row.get('target')):raise Rejected('Invalid help reference')
    elif typ=='review':
        if not isinstance(row.get('note'),str) or not row['note'].strip() or len(row['note'])>10000:raise Rejected('Invalid judgment')
    return meta,mime,raw,key

class Archive:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            existing=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='events'").fetchone()
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if existing and version!=5:raise Rejected('Archive schema not 0.5; keep the earlier archive and use its matching prototype')
            db.executescript('''PRAGMA user_version=5; CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,field TEXT NOT NULL,type TEXT NOT NULL,photo_key TEXT UNIQUE,metadata TEXT NOT NULL,mime TEXT,original BLOB,sha256 TEXT); CREATE TABLE IF NOT EXISTS vision_results(id TEXT PRIMARY KEY,field TEXT NOT NULL,year INTEGER NOT NULL,model_version TEXT NOT NULL,result TEXT NOT NULL,created_at TEXT NOT NULL);''')
    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path,timeout=10)) as db:
            db.row_factory=sqlite3.Row
            with db:yield db
    def ingest(self,package,role,allowed):
        if role not in ('owner','technician'):raise Rejected('Unknown role')
        if not isinstance(package,dict) or package.get('format')!=FORMAT or not isinstance(package.get('events'),list) or len(package['events'])>1000:raise Rejected('Invalid backup format')
        prepared=[];seen=set()
        for row in package['events']:
            meta,mime,raw,key=normalize(row)
            if meta['id'] in seen:raise Rejected('Duplicate event ID in request')
            seen.add(meta['id'])
            if meta['field'] not in allowed or role=='technician' and meta['type'] not in ('photo','help'):raise Rejected('Role or assignment denied')
            prepared.append((meta,mime,raw,key))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');added=0
            for meta,mime,raw,key in prepared:
                val=canonical(meta);digest=hashlib.sha256(raw).hexdigest() if raw is not None else None
                old=db.execute('SELECT metadata,mime,original,sha256 FROM events WHERE id=?',(meta['id'],)).fetchone()
                if old:
                    if (old['metadata'],old['mime'],old['original'],old['sha256'])!=(val,mime,raw,digest):raise Rejected('Conflicting event ID')
                    continue
                try:db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?)',(meta['id'],meta['field'],meta['type'],key,val,mime,raw,digest))
                except sqlite3.IntegrityError:raise Rejected('Conflicting task photo')
                added+=1
            for meta,_,_,_ in prepared:
                if meta['type']=='resolved':
                    target=db.execute('SELECT field,type,metadata FROM events WHERE id=?',(meta['target'],)).fetchone()
                    if not target or target['type']!='help' or target['field']!=meta['field'] or json.loads(target['metadata']).get('visit')!=meta['visit'] or json.loads(target['metadata']).get('site')!=meta['site']:raise Rejected('Orphan help resolution')
            return added
    def export(self,allowed,role='owner'):
        with self.connect() as db:
            rows=[]
            for row in db.execute('SELECT * FROM events ORDER BY rowid'):
                if row['field'] not in allowed or role=='technician' and row['type'] not in ('photo','help','resolved'):continue
                event=json.loads(row['metadata'])
                if row['original'] is not None:
                    if hashlib.sha256(row['original']).hexdigest()!=row['sha256']:raise Rejected('Archive image integrity check failed')
                    event['photo']='data:'+row['mime']+';base64,'+base64.b64encode(row['original']).decode('ascii')
                rows.append(event)
            return {'format':FORMAT,'version':'0.5','events':rows}
    def page(self,allowed,role,phase=0,after=0,upper=None):
        """Bounded additive replay. Resolutions follow their prerequisite help records.
        An explicit upper rowid freezes the traversal against concurrent inserts.
        Cursors are not authorization; every query is scoped again.
        """
        if role not in ('owner','technician') or type(phase) is not int or phase not in (0,1) or type(after) is not int or after<0 or after>2**53-1 or upper is not None and (type(upper) is not int or upper<after or upper>2**53-1):raise Rejected('Invalid sync cursor')
        fields=sorted(allowed)
        with self.connect() as db:
            db.execute('BEGIN')
            latest=db.execute('SELECT COALESCE(MAX(rowid),0) FROM events').fetchone()[0]
            ceiling=latest if upper is None else upper
            if ceiling>latest or after>ceiling:raise Rejected('Archive changed; restart replay')
            result={'format':FORMAT,'version':'0.8','events':[],'upper':ceiling,'phase':phase,'after':after,'done':False}
            if not fields:
                result['done']=True;return result
            placeholders=','.join('?' for _ in fields)
            sql='SELECT rowid,* FROM events WHERE rowid>? AND rowid<=? AND field IN ('+placeholders+')'
            if role=='technician':sql+=" AND type IN ('photo','help','resolved')"
            sql+= " AND type='resolved'" if phase==1 else " AND type!='resolved'"
            row=db.execute(sql+' ORDER BY rowid LIMIT 1',(after,ceiling,*fields)).fetchone()
            if row is None:
                if phase==0:result.update(phase=1,after=0)
                else:result['done']=True
                return result
            event=json.loads(row['metadata'])
            if row['original'] is not None:
                raw=row['original']
                if len(raw)>MAX_PHOTO or hashlib.sha256(raw).hexdigest()!=row['sha256']:raise Rejected('Archive image integrity check failed')
                event['photo']='data:'+row['mime']+';base64,'+base64.b64encode(raw).decode('ascii')
            result.update(events=[event],after=row['rowid'])
            if len(json.dumps(result,allow_nan=False).encode())>SYNC_MAX:raise Rejected('Stored event exceeds bounded replay size; preserve archive for recovery')
            return result
    def analyze_pending(self,provider):
        if provider is None:return {'created':0,'errors':0,'status':'no-local-model-configured'}
        created=0;errors=0
        with self.connect() as db:
            rows=db.execute("SELECT id,metadata,original,sha256 FROM events WHERE type='photo'").fetchall()
        groups={}
        for row in rows:
            meta=json.loads(row['metadata']);task=meta.get('task');quality=meta.get('quality')
            if task not in ('whole','detail') or meta.get('fixture') or not isinstance(quality,dict) or quality.get('state')!='basic-pass':continue
            if hashlib.sha256(row['original']).hexdigest()!=row['sha256']:continue
            group=groups.setdefault((meta['visit'],meta['site']),{});group[task]=row
        for (visit,site),group in groups.items():
            if set(group)!= {'whole','detail'}:continue
            v=VISITS[visit];links={task:{'id':row['id'],'sha256':row['sha256']} for task,row in group.items()};images={task:row['original'] for task,row in group.items()}
            identity=hashlib.sha256(canonical({'visit':visit,'site':site,'evidence':links,'model':provider.version,'provider':provider.provider}).encode()).hexdigest()
            with self.connect() as db:
                if db.execute('SELECT 1 FROM vision_results WHERE id=?',(identity,)).fetchone():continue
            try:
                result=interpret_pair(provider,images);record={'id':identity,'field':v['fieldId'],'year':v['year'],'visit':visit,'site':site,'geometryVersion':v['geometryVersion'],'evidence':links,**result};stamp=datetime.datetime.now(datetime.timezone.utc).isoformat();record['created_at']=stamp
                with self.connect() as db:
                    cur=db.execute('INSERT OR IGNORE INTO vision_results VALUES(?,?,?,?,?,?)',(identity,v['fieldId'],v['year'],provider.version,canonical(record),stamp));created+=cur.rowcount
            except Exception:errors+=1
        return {'created':created,'errors':errors,'status':'review_required'}
    def export_vision(self):
        with self.connect() as db:return [json.loads(r['result']) for r in db.execute('SELECT result FROM vision_results ORDER BY rowid')]
    def backup(self,target):
        target=Path(target)
        if target.exists():raise Rejected('Backup destination already exists')
        # Exclusive creation prevents overwriting an existing backup.
        with target.open('xb'):pass
        with self.connect() as source,closing(sqlite3.connect(target)) as dest:source.backup(dest)


def make_server(archive,owner_token,tech_token,port=0,provider=None,monitor=None,*,bind_ip='127.0.0.1',tls_cert=None,tls_key=None,assignment_registry=None,assignment_scopes=None,private_evidence=None,private_monitor=None,device_access=None):
    if not owner_token or not tech_token or owner_token==tech_token:raise ValueError('Distinct tokens required')
    try:address=ipaddress.IPv4Address(bind_ip)
    except (ipaddress.AddressValueError,ValueError):raise ValueError('Explicit IPv4 bind address required')
    networks=[ipaddress.IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
    if bind_ip!='127.0.0.1' and not any(address in n for n in networks):raise ValueError('Only loopback or an explicit RFC1918 private LAN address is supported')
    if bool(tls_cert)!=bool(tls_key) or (bind_ip!='127.0.0.1' and not tls_cert):raise ValueError('Private LAN requires a TLS certificate and key; no plaintext network listener')
    tls=None
    if tls_cert:
        if min(len(owner_token),len(tech_token))<24:raise ValueError('TLS test mode requires strong temporary tokens')
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.minimum_version=ssl.TLSVersion.TLSv1_2;tls.load_cert_chain(str(tls_cert),str(tls_key))
    if (assignment_registry is None)!=(assignment_scopes is None):raise ValueError('Registry and explicit assignment scopes must be configured together')
    if archive is None and private_evidence is None:raise ValueError('Evidence store required')
    if private_evidence is not None and (assignment_registry is None or private_evidence.registry.path!=assignment_registry.path or archive is not None and private_evidence.path==archive.path):raise ValueError('Private evidence must use the configured separate registry and store')
    if private_monitor is not None and (private_evidence is None or private_monitor.source.path!=private_evidence.path or private_monitor.registry.path!=assignment_registry.path):raise ValueError("Private monitoring must use the configured evidence and registry")
    scopes=None
    if assignment_registry is not None:
        if not isinstance(assignment_scopes,dict) or set(assignment_scopes)!={'owner','technician'}:raise ValueError('Explicit owner and technician assignment scopes required')
        if any(not isinstance(v,(list,tuple,set,frozenset)) or any(not ident(x) for x in v) for v in assignment_scopes.values()):raise ValueError('Invalid assignment scope')
        scopes={role:frozenset(v) for role,v in assignment_scopes.items()}
        if not scopes['technician']<=scopes['owner']:raise ValueError('Technician scope must be contained in owner scope')
        assignment_registry.verify();instance_id=assignment_registry.identity()
        for allowed_visits in scopes.values():assignment_registry.assignment_bundle(allowed_visits)
        if private_evidence is not None:private_evidence.verify()
        if private_monitor is not None:private_monitor.verify()
    if device_access is not None:
        if private_evidence is None or device_access.registry.path!=assignment_registry.path or device_access.path in (private_evidence.path,assignment_registry.path) or private_monitor is not None and device_access.path==private_monitor.path:raise ValueError('Separate private device credentials required')
        device_access.verify()
    roles=[(owner_token,'owner',set(FIELDS)),(tech_token,'technician',{'DEMO-A','DEMO-B'})];vision_lock=threading.Lock()
    root=Path(__file__).resolve().parent
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass # never log bearer tokens or evidence
        def reply(self,status,obj):
            data=json.dumps(obj,allow_nan=False).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def auth(self):
            header=self.headers.get('Authorization','');token=header[7:] if header.startswith('Bearer ') else ''
            if device_access is not None:
                try:grant=device_access.authenticate(token,scopes)
                except (ValueError,TypeError,sqlite3.Error):self.reply(503,{'error':'Credential verification unavailable'});return None
                if grant is not None:return grant
            else:
                for expected,role,allowed in roles:
                    if hmac.compare_digest(token,expected):return role,scopes[role] if assignment_registry is not None and (self.path=='/api/assignments' or self.path.startswith('/api/private/')) else allowed
            self.reply(401,{'error':'Authentication required'});return None
        def trusted_request(self):
            hosts=self.server.allowed_hosts;origins=self.server.allowed_origins
            host=self.headers.get_all('Host',[]);origin=self.headers.get_all('Origin',[])
            if len(host)!=1 or host[0].lower() not in hosts or len(origin)>1 or origin and origin[0] not in origins:
                self.reply(403,{'error':'Unexpected host or origin'});return False
            return True
        def do_GET(self):
            if not self.trusted_request():return
            parsed=urlsplit(self.path)
            if private_evidence is not None and (self.path in ('/private/','/private/app.js','/private/engine.js','/private/planner.js','/private/sw.js') or private_monitor is not None and self.path in ('/private/monitor','/private/monitor_app.js')):
                assets={'/private/':'private.html','/private/app.js':'private_app.js','/private/engine.js':'engine.js','/private/planner.js':'private_planner.js','/private/sw.js':'private_sw.js','/private/monitor':'monitor.html','/private/monitor_app.js':'monitor_app.js'};name=assets[self.path];data=(root/name).read_bytes()
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8' if name.endswith('.html') else 'application/javascript');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src blob: data: 'self'; connect-src 'self' data:; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'");self.send_header('Permissions-Policy','geolocation=(self), camera=(self)');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
            if self.path=='/api/assignments' and assignment_registry is not None:
                auth=self.auth()
                if not auth:return
                try:self.reply(200,{**assignment_registry.assignment_bundle(auth[1]),'role':auth[0],'instanceId':instance_id,**({'deviceId':auth[2]} if len(auth)==3 else {})})
                except (ValueError,sqlite3.Error):self.reply(409,{'error':'Assigned snapshot unavailable or inconsistent'})
                return
            if parsed.path=='/api/private/sampling-draft' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                if auth[0]!='owner':self.reply(403,{'error':'Owner access required'});return
                try:
                    q=parse_qs(parsed.query,strict_parsing=True,keep_blank_values=True,max_num_fields=4)
                    if set(q)!={'visit','count','seed','due'} or any(len(v)!=1 for v in q.values()) or not re.fullmatch(r'[0-9]{1,2}',q['count'][0]):raise Rejected('Invalid draft settings')
                    from sampling_drafts import build_draft
                    self.reply(200,build_draft(assignment_registry,auth[1],q['visit'][0],int(q['count'][0]),q['seed'][0],q['due'][0]))
                except (ValueError,TypeError,sqlite3.Error):self.reply(409,{'error':'Draft unavailable; verify scope, geometry and settings'})
                return
            if parsed.path=='/api/private/plan' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                if auth[0]!='owner':self.reply(403,{'error':'Owner access required'});return
                try:
                    q=parse_qs(parsed.query,strict_parsing=True,keep_blank_values=True,max_num_fields=3)
                    if set(q)!={'year','cadence','horizon'} or any(len(v)!=1 or not re.fullmatch(r'[0-9]{1,4}',v[0]) for v in q.values()):raise Rejected('Invalid planning settings')
                    from visit_proposals import scoped_summary
                    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
                    self.reply(200,scoped_summary(assignment_registry,private_evidence,auth[1],int(q['year'][0]),now,int(q['cadence'][0]),int(q['horizon'][0])))
                except (ValueError,TypeError,sqlite3.Error):self.reply(409,{'error':'Planning unavailable; verify settings, source records and assignment scope'})
                return
            if private_evidence is not None and self.path.startswith('/api/private/original/'):
                auth=self.auth()
                if not auth:return
                try:mime,raw=private_evidence.original(self.path.rsplit('/',1)[-1],auth[0],auth[1])
                except (ValueError,TypeError,sqlite3.Error):self.reply(404,{'error':'Original unavailable'});return
                self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'none'; sandbox");self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if parsed.path=='/api/private/page' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                try:
                    query=parse_qs(parsed.query,strict_parsing=True,keep_blank_values=True,max_num_fields=5)
                    if set(query)-{'phase','after','upper','manifest','limit'} or any(len(v)!=1 or not re.fullmatch(r'[0-9]{1,16}',v[0]) for v in query.values()):raise Rejected('Invalid sync cursor')
                    params={k:int(v[0]) for k,v in query.items()};self.reply(200,private_evidence.page(auth[0],auth[1],**params))
                except (ValueError,TypeError):self.reply(400,{'error':'Invalid or unavailable private sync page; restart replay'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if private_monitor is not None and (self.path=='/api/private/monitor' or self.path.startswith('/api/private/monitor/photo/')):
                auth=self.auth()
                if not auth:return
                role=auth[0];allowed=auth[1]
                if self.path=='/api/private/monitor':
                    try:self.reply(200,private_monitor.view(role,allowed))
                    except (ValueError,sqlite3.Error):self.reply(409,{'error':'Monitoring evidence unavailable or inconsistent'})
                else:
                    try:mime,raw=private_monitor.photo(self.path.rsplit('/',1)[-1],role,allowed)
                    except (ValueError,sqlite3.Error):self.reply(404,{'error':'Image unavailable'});return
                    self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'none'; sandbox");self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                return
            if private_evidence is not None:
                if self.path=='/':self.send_response(302);self.send_header('Location','/private/');self.send_header('Cache-Control','no-store');self.end_headers()
                else:self.reply(404,{'error':'Not found in private trial mode'})
                return
            if parsed.path=='/api/archive/page':
                auth=self.auth()
                if not auth:return
                try:
                    query=parse_qs(parsed.query,strict_parsing=True,keep_blank_values=True,max_num_fields=3)
                    if set(query)-{'phase','after','upper'} or any(len(v)!=1 or not re.fullmatch(r'[0-9]{1,16}',v[0]) for v in query.values()):raise Rejected('Invalid sync cursor')
                    role,allowed=auth;params={k:int(v[0]) for k,v in query.items()}
                    self.reply(200,archive.page(allowed,role,**params))
                except (ValueError,TypeError):self.reply(400,{'error':'Invalid or unavailable sync page; restart replay'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if self.path in ('/','/index.html','/sw.js') or self.path in ('/monitor.html','/monitor_app.js') and monitor is not None:
                name='index.html' if self.path in ('/','/index.html') else self.path.lstrip('/');data=(root/name).read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8' if name.endswith('html') else 'application/javascript');self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data);return
            if self.path not in ('/api/archive','/api/session','/api/vision') and not (monitor is not None and (self.path=='/api/monitor' or self.path.startswith('/api/monitor/photo/'))):self.reply(404,{'error':'Not found'});return
            auth=self.auth()
            if not auth:return
            role,allowed=auth
            if self.path=='/api/session':self.reply(200,{'role':role,'fields':sorted(allowed),'transport':'synthetic-tls' if tls else 'synthetic-loopback'});return
            if self.path.startswith('/api/monitor/photo/'):
                try:mime,raw=monitor.photo(self.path.rsplit('/',1)[-1],role,allowed)
                except (ValueError,sqlite3.Error):self.reply(404,{'error':'Image unavailable'});return
                self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'none'; sandbox");self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if self.path=='/api/monitor':
                try:self.reply(200,monitor.view(role,allowed))
                except (ValueError,sqlite3.Error):self.reply(409,{'error':'Monitoring evidence unavailable or inconsistent'})
                return
            if self.path=='/api/vision':
                if role!='owner':self.reply(403,{'error':'Owner access required'});return
                self.reply(200,{'configured':provider is not None,'results':archive.export_vision()});return
            try:self.reply(200,archive.export(allowed,role))
            except Rejected as e:self.reply(409,{'error':str(e)})
        def do_POST(self):
            if not self.trusted_request():return
            if self.path=='/api/private/photo-batch-probe' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=256*1024:raise Rejected('Invalid photo batch size')
                    self.reply(200,private_evidence.photo_batch_probe(json.loads(self.rfile.read(size)),auth[0],auth[1]))
                except (ValueError,TypeError,KeyError):self.reply(400,{'error':'Photo batch rejected; check scope or immutable evidence conflict; keep originals'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if self.path=='/api/private/photo-probe' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=16384:raise Rejected('Invalid photo probe size')
                    self.reply(200,private_evidence.photo_probe(json.loads(self.rfile.read(size)),auth[0],auth[1]))
                except (ValueError,TypeError,KeyError):self.reply(400,{'error':'Photo probe rejected; check scope or immutable evidence conflict; keep original'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if self.path=='/api/private/event' and private_evidence is not None:
                auth=self.auth()
                if not auth:return
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=SYNC_MAX:raise Rejected('Invalid private request size')
                    data=json.loads(self.rfile.read(size));added=private_evidence.ingest(data,auth[0],auth[1])
                    self.reply(200,{'added':added,'role':auth[0]})
                except (ValueError,TypeError,KeyError):self.reply(400,{'error':'Private evidence rejected; keep original and check assignment, access and context'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if self.path=='/api/private/monitor' and private_monitor is not None:
                auth=self.auth()
                if not auth:return
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=16384:raise Rejected('Invalid monitoring command size')
                    self.reply(200,private_monitor.apply(json.loads(self.rfile.read(size)),auth[0],auth[1]))
                except (ValueError,TypeError,KeyError):self.reply(400,{'error':'Monitoring command rejected; check scope, evidence and current station state'})
                except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
                return
            if private_evidence is not None:self.reply(404,{'error':'Not found in private trial mode'});return
            if self.path not in ('/api/archive','/api/archive/event','/api/monitor') or self.path=='/api/monitor' and monitor is None:self.reply(404,{'error':'Not found'});return
            auth=self.auth()
            if not auth:return
            try:
                size=int(self.headers.get('Content-Length','0'))
                limit=SYNC_MAX if self.path=='/api/archive/event' else 16384 if self.path=='/api/monitor' else MAX_REQUEST
                if not 0<size<=limit:raise Rejected('Invalid request size')
                package=json.loads(self.rfile.read(size));role,allowed=auth
                if self.path=='/api/monitor':
                    if size>16384:raise Rejected('Monitoring command too large')
                    self.reply(200,monitor.apply(package,role,allowed));return
                if self.path=='/api/archive/event' and (not isinstance(package,dict) or not isinstance(package.get('events'),list) or len(package['events'])!=1):raise Rejected('Exactly one event required')
                added=archive.ingest(package,role,allowed)
                try:
                    with vision_lock:analysis=archive.analyze_pending(provider)
                except Exception:analysis={'status':'analysis-error-evidence-saved','created':0,'errors':1}
                self.reply(200,{'added':added,'role':role,'analysis':analysis if role=='owner' else {'status':'received'}})
            except (Rejected,ValueError,TypeError) as e:self.reply(400,{'error':str(e)})
            except sqlite3.Error:self.reply(503,{'error':'Storage unavailable; retry safely'})
    server=ThreadingHTTPServer((bind_ip,port),Handler)
    names=[bind_ip]+(['localhost'] if bind_ip=='127.0.0.1' and not tls else [])
    scheme='https' if tls else 'http';p=server.server_port;default=443 if tls else 80
    hosts={f'{name}:{p}' for name in names}
    if p==default:hosts.update(names)
    server.allowed_hosts=hosts;server.allowed_origins={scheme+'://'+(name if p==default else f'{name}:{p}') for name in names}
    if tls:
        try:server.socket=tls.wrap_socket(server.socket,server_side=True)
        except Exception:server.server_close();raise
    return server

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--db',default='synthetic-archive-05.sqlite3');parser.add_argument('--port',type=int,default=8765);parser.add_argument('--backup');parser.add_argument('--model-dir');parser.add_argument('--monitor-ledger',help='Separate synthetic review ledger');args=parser.parse_args();archive=Archive(args.db)
    if args.backup:archive.backup(args.backup);print('Independent SQLite backup created:',args.backup)
    else:
        provider=None
        if args.model_dir:
            from vision_provider import LocalPlantModel
            provider=LocalPlantModel(args.model_dir);print('Local research vision model configured; results require review.',flush=True)
        monitor=None
        if args.monitor_ledger:
            from monitor import Monitor
            monitor=Monitor(archive.path,args.monitor_ledger)
        owner=secrets.token_urlsafe(24);tech=secrets.token_urlsafe(24);server=make_server(archive,owner,tech,args.port,provider,monitor=monitor);print(f'Local synthetic prototype only: http://127.0.0.1:{server.server_port}\nOwner token: {owner}\nTechnician token: {tech}\nTokens expire when this server stops. No public sharing.',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:server.server_close()

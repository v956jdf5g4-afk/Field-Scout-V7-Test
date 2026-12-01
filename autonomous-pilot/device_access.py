"""Local, synthetic, individually revocable device bearer credentials.
Not production identity, remote deployment or offline device erasure. No token stored in plaintext.
The trusted local operator, not the web client, issues and revokes credentials.
"""
import argparse, datetime, hashlib, json, re, secrets, sqlite3, time
from contextlib import closing,contextmanager
from pathlib import Path
from private_registry import PrivateRegistry,canonical,valid_id,timestamp

VERSION=94
TOKEN=re.compile(r'fsd_[A-Za-z0-9_-]{43}\Z')
HEX=re.compile(r'[a-f0-9]{64}\Z')

def require(ok,message):
    if not ok:raise ValueError(message)
def token_hash(token):return hashlib.sha256(token.encode('ascii')).hexdigest()

class DeviceAccess:
    def __init__(self,path,registry,*,read_only=False):
        self.path=Path(path).resolve(strict=read_only);self.registry=registry;self.read_only=read_only
        require(self.path!=registry.path,'Separate credential ledger required')
        with self.db() as db:
            ver=db.execute('PRAGMA user_version').fetchone()[0];tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")};expected={'device_grants','device_revocations','device_meta'}
            require(ver in (0,VERSION) and (not tables or ver==VERSION and tables==expected),'Unrecognized credential ledger; preserve existing file')
            if ver==0:
                require(not read_only,'Read-only ledger does not exist')
                db.executescript('CREATE TABLE device_meta(registry_id TEXT NOT NULL); CREATE TABLE device_grants(id TEXT PRIMARY KEY, device TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, role TEXT NOT NULL, visits TEXT NOT NULL, issued REAL NOT NULL, expires REAL NOT NULL); CREATE TABLE device_revocations(id TEXT PRIMARY KEY, revoked REAL NOT NULL); PRAGMA user_version=94;')
                db.execute('INSERT INTO device_meta VALUES(?)',(registry.identity(),))
            require([tuple(r) for r in db.execute('SELECT registry_id FROM device_meta')]==[(registry.identity(),)],'Credential registry mismatch')
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=5) if self.read_only else sqlite3.connect(self.path,timeout=5)) as db:
            db.row_factory=sqlite3.Row
            with db:yield db
    def issue(self,role,visits,ceiling,hours=24,now=None):
        require(not self.read_only and role in ('owner','technician'),'Invalid role or read-only credentials')
        require(isinstance(visits,(list,set,tuple,frozenset)) and visits and all(valid_id(x) for x in visits) and len(set(visits))==len(visits) and set(visits)<=set(ceiling),'Explicit device scope must be within server role scope')
        require(type(hours) is int and 1<=hours<=168,'Credential validity must be 1–168 hours')
        self.registry.assignment_bundle(visits);now=time.time() if now is None else now
        require(type(now) in (float,int) and 0<now<7258118400,'Invalid credential issue time')
        token='fsd_'+secrets.token_urlsafe(32);ident='D-'+secrets.token_hex(16);grant='G-'+secrets.token_hex(16)
        with self.db() as db:db.execute('INSERT INTO device_grants VALUES(?,?,?,?,?,?,?)',(grant,ident,token_hash(token),role,canonical(sorted(visits)),now,now+hours*3600))
        return {'deviceId':ident,'token':token,'role':role,'expires_utc':datetime.datetime.fromtimestamp(now+hours*3600,datetime.timezone.utc).isoformat(),'visits':sorted(visits)}
    def revoke(self,ident,now=None):
        require(not self.read_only and valid_id(ident),'Invalid device ID or read-only credentials')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');require(db.execute('SELECT 1 FROM device_grants WHERE device=?',(ident,)).fetchone() is not None,'Unknown device credential');db.execute('INSERT OR IGNORE INTO device_revocations SELECT id,? FROM device_grants WHERE device=?',(time.time() if now is None else now,ident))
    def authenticate(self,token,ceilings,now=None):
        if not isinstance(token,str) or not TOKEN.fullmatch(token):return None
        now=time.time() if now is None else now
        with self.db() as db:
            row=db.execute('SELECT g.* FROM device_grants g LEFT JOIN device_revocations r ON g.id=r.id WHERE g.token_hash=? AND r.id IS NULL',(token_hash(token),)).fetchone()
        if row is None or not row['issued']<=now<row['expires']:return None
        role=row['role'];visits=json.loads(row['visits']);require(role in ('owner','technician') and valid_id(row['device']) and isinstance(visits,list) and all(valid_id(x) for x in visits),'Malformed credential grant')
        # A narrower server configuration reduces scope without rewriting historical grants.
        allowed=frozenset(visits)&frozenset(ceilings[role]);return role,allowed,row['device']
    def renew(self,device,ceiling,hours=24,now=None,visits=None):
        """Replace a token atomically; change scope only with an explicit trusted local visit list."""
        require(not self.read_only and valid_id(device) and type(hours) is int and 1<=hours<=168,'Invalid renewal request')
        now=time.time() if now is None else now
        require(type(now) in (float,int) and 0<now<7258118400,'Invalid credential issue time')
        token='fsd_'+secrets.token_urlsafe(32);grant='G-'+secrets.token_hex(16)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT g.* FROM device_grants g LEFT JOIN device_revocations r ON g.id=r.id WHERE device=? AND r.id IS NULL',(device,)).fetchall()
            require(len(rows)==1,'Device revoked, unknown or inconsistent; cannot renew')
            old=rows[0];visits=json.loads(old['visits']) if visits is None else visits
            require(isinstance(visits,(list,tuple,set,frozenset)) and visits and all(valid_id(x) for x in visits) and len(set(visits))==len(visits) and now>=old['issued'] and set(visits)<=set(ceiling[old['role']]),'Explicit valid visit scope within current role ceiling required; no renewal')
            visits=sorted(visits)
            self.registry.assignment_bundle(visits)
            db.execute('INSERT INTO device_revocations VALUES(?,?)',(old['id'],now))
            db.execute('INSERT INTO device_grants VALUES(?,?,?,?,?,?,?)',(grant,device,token_hash(token),old['role'],canonical(visits),now,now+hours*3600))
        return {'deviceId':device,'token':token,'role':old['role'],'expires_utc':datetime.datetime.fromtimestamp(now+hours*3600,datetime.timezone.utc).isoformat(),'visits':visits}
    def inventory(self):
        with self.db() as db:
            return [{'deviceId':r['device'],'grantId':r['id'],'role':r['role'],'visits':json.loads(r['visits']),'expires_utc':datetime.datetime.fromtimestamp(r['expires'],datetime.timezone.utc).isoformat(),'revoked':r['revoked'] is not None} for r in db.execute('SELECT g.*,r.revoked FROM device_grants g LEFT JOIN device_revocations r ON g.id=r.id ORDER BY g.issued')]
    def verify(self):
        with self.db() as db:
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','Credential ledger integrity failure')
            require([tuple(r) for r in db.execute('SELECT registry_id FROM device_meta')]==[(self.registry.identity(),)],'Credential registry mismatch')
            for r in db.execute('SELECT * FROM device_grants'):
                v=json.loads(r['visits']);require(valid_id(r['id']) and valid_id(r['device']) and isinstance(r['token_hash'],str) and HEX.fullmatch(r['token_hash']) and r['role'] in ('owner','technician') and isinstance(v,list) and v and len(set(v))==len(v) and all(valid_id(x) for x in v) and 0<r['issued']<r['expires']<=r['issued']+168*3600,'Invalid credential record');self.registry.assignment_bundle(v)
            require(not db.execute('SELECT device FROM device_grants GROUP BY device HAVING COUNT(DISTINCT role)>1').fetchall(),'Device grant changed role')
            require(not db.execute('SELECT device FROM device_grants g LEFT JOIN device_revocations r ON g.id=r.id WHERE r.id IS NULL GROUP BY device HAVING COUNT(*)>1').fetchall(),'Multiple active grants for device')
            require(db.execute('SELECT COUNT(*) FROM device_revocations r LEFT JOIN device_grants g ON r.id=g.id WHERE g.id IS NULL').fetchone()[0]==0,'Orphaned revocation')
        return {'credentials':len(self.inventory())}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('registry',type=Path);p.add_argument('ledger',type=Path);sub=p.add_subparsers(dest='action',required=True);i=sub.add_parser('issue');i.add_argument('scopes',type=Path);i.add_argument('--role',choices=['owner','technician'],required=True);i.add_argument('--visit',action='append',required=True);i.add_argument('--hours',type=int,default=24);n=sub.add_parser('renew');n.add_argument('scopes',type=Path);n.add_argument('device_id');n.add_argument('--hours',type=int,default=24);n.add_argument('--visit',action='append',help='Optional explicit replacement visit list; default retains existing scope');r=sub.add_parser('revoke');r.add_argument('device_id');sub.add_parser('inventory');a=p.parse_args();registry=PrivateRegistry(a.registry,read_only=True);d=DeviceAccess(a.ledger,registry,read_only=a.action=='inventory');d.verify()
    if a.action in ('issue','renew'):
        from assignment_promotion import scopes_checked
        scopes=scopes_checked(registry,json.loads(a.scopes.read_text()));out=d.issue(a.role,a.visit,scopes[a.role],a.hours) if a.action=='issue' else d.renew(a.device_id,scopes,a.hours,visits=a.visit)
    elif a.action=='revoke':d.revoke(a.device_id);out={'revoked':a.device_id,'notice':'Subsequent online requests denied; offline cached records retained.'}
    else:out=d.inventory()
    print(json.dumps(out,indent=2))

"""Private synthetic monitoring uses the shared state machine with visit-scoped evidence.
Never migrate legacy ledgers, infer identity, disclose unrelated visits, or issue treatment advice.
"""
import datetime,hashlib,json,sqlite3,re
from pathlib import Path
from monitor import Monitor,fail_if,pair_key,valid_id,MonitorError
from private_registry import RegistryError,timestamp,valid_id as valid_registry_id
from private_evidence import validate_event
VERSION=93

class PrivateMonitor(Monitor):
    def __init__(self,evidence,ledger_path,read_only=False):
        self.source=evidence;self.registry=evidence.registry;self.archive=evidence.path.resolve(strict=True);self.path=Path(ledger_path).resolve(strict=read_only);self.read_only=read_only
        fail_if(self.path in (self.archive,self.registry.path),'Separate private monitoring ledger required')
        identity=self.registry.identity()
        with self.db() as db:
            ver=db.execute('PRAGMA user_version').fetchone()[0];tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")};expected={'monitor_events','private_monitor_meta'}
            fail_if(ver not in (0,VERSION) or (tables and (ver!=VERSION or tables!=expected)),'Unrecognized ledger; preserve existing file')
            if read_only:fail_if(ver!=VERSION or tables!=expected,'Invalid read-only monitoring ledger')
            elif ver==0:
                db.executescript('CREATE TABLE monitor_events(seq INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,payload TEXT NOT NULL); CREATE TABLE private_monitor_meta(registry_id TEXT PRIMARY KEY); PRAGMA user_version=93;')
                db.execute('INSERT INTO private_monitor_meta VALUES(?)',(identity,))
            fail_if(db.execute('SELECT registry_id FROM private_monitor_meta').fetchall()!=[(identity,)],'Ledger belongs to a different private registry; preserve it')
    def _visit(self,ident):
        if not valid_registry_id(ident):return None
        try:return self.registry.resolve_visit(ident)[1]
        except RegistryError:return None
    def _visits(self,allowed):return [x['visit'] for x in self.registry.assignment_bundle(allowed)['assignments']]
    def _pair_allowed(self,p,allowed):return p['visit'] in allowed
    def _event_allowed(self,e,allowed):return bool(e.get('visit_scope')) and set(e['visit_scope'])<=set(allowed)
    def _track_allowed(self,t,events,allowed):return all(self._event_allowed(e,allowed) for e in events if e['track']==t['id'])
    def _visit_allowed(self,v,allowed):return v['id'] in allowed
    def _same_site(self,t,v):
        initial=self._visit(t['observations'][0]['pair'].split('|',1)[0]);site=lambda x:next((s for s in x['sites'] if s['id']==t['site']),None) if x else None
        a,b=site(initial),site(v)
        return bool(a and b and all(a[k]==b[k] for k in ('longitude','latitude','radiusM')) and {'whole','detail'}<=set(b['tasks']))
    def _event_context(self,e,t,events,pairs,allowed):
        scope={v for x in events if x['track']==e['track'] for v in x['visit_scope']}
        if e['action'] in ('start','register'):scope.add(pairs[e['observation']['pair']]['visit'])
        if e['action']=='request':scope.add(e['visit'])
        fail_if(not scope or not scope<=set(allowed),'Every reference and follow-up visit must be explicitly authorized')
        return {'visit_scope':sorted(scope)}
    def evidence(self):
        pairs={};mismatched=set()
        with self.source.db() as db:
            db.execute('BEGIN')
            for row in db.execute("SELECT * FROM private_events WHERE type='photo'"):
                meta=json.loads(row['metadata']);task=meta.get('task')
                if task not in ('whole','detail'):continue
                e=self.source._unpack(row);validate_event(e,self.registry)
                day=datetime.datetime.fromtimestamp(timestamp(e['at']),datetime.timezone.utc).date().isoformat();key=pair_key(e['visit'],e['site'])
                p=pairs.setdefault(key,{'key':key,'field':e['field'],'year':e['year'],'geometryVersion':e['geometryVersion'],'visit':e['visit'],'site':e['site'],'snapshotId':e['snapshotId'],'snapshotSha256':e['snapshotSha256'],'date':day,'photos':{}})
                fail_if(task in p['photos'],'Duplicate view');
                if p['date']!=day:mismatched.add(key)
                p['photos'][task]={'id':e['id'],'sha256':row['sha256'],'fixture':e['fixture'],'at':e['at'],'image_available':True}
        return {k:p for k,p in pairs.items() if k not in mismatched and set(p['photos'])=={'whole','detail'}}
    def photo(self,ident,role,allowed):
        fail_if(role not in ('owner','technician') or not valid_id(ident),'Image unavailable')
        with self.source.db() as db:
            row=db.execute("SELECT * FROM private_events WHERE id=? AND type='photo'",(ident,)).fetchone()
            fail_if(row is None or row['visit'] not in allowed,'Image unavailable')
            e=self.source._unpack(row);fail_if(e['task'] not in ('whole','detail'),'Image unavailable');validate_event(e,self.registry)
            return row['mime'],row['original']
    def verify(self):
        pairs=self.evidence()
        with self.db() as db:
            fail_if(db.execute('PRAGMA integrity_check').fetchone()[0]!='ok','Monitoring ledger integrity failure')
            tracks,events=self.replay(db);self.verify_links(tracks,pairs)
            scopes={};track_fields={}
            for e in events:
                tid=e['track'];kind=e['action'];scope=set(scopes.get(tid,set()));o=e.get('observation') or {}
                fail_if(not valid_id(e['id']) or not valid_id(tid) or not re.fullmatch('[a-f0-9]{64}',e.get('fingerprint','')),'Invalid ledger event')
                if kind in ('start','register'):
                    p=pairs.get(o.get('pair'));fail_if(not p or tid in scopes,'Invalid initial observation');scope.add(p['visit']);track_fields[tid]=p['field']
                else:fail_if(tid not in scopes,'Unknown track history')
                if kind=='request':fail_if(self._visit(e['visit']) is None,'Missing follow-up visit');scope.add(e['visit'])
                fail_if(not scope or sorted(scope)!=e.get('visit_scope') or e['field']!=track_fields[tid],'Monitoring visit-scope integrity failure')
                scopes[tid]=scope
                if o.get('pair'):
                    p=pairs.get(o['pair']);fail_if(not p or p['visit'] not in scope or p['date']!=o['date'] or o['evidence']!={k:{'id':v['id'],'sha256':v['sha256']} for k,v in p['photos'].items()},'Historical source evidence changed')
            return {'tracks':len(tracks),'events':len(events),'active':sum(t['active'] for t in tracks.values())}
    def backup(self,target):
        dest=Path(target).resolve();fail_if(dest==self.registry.path,'Backup must not overwrite registry');super().backup(dest)
        return PrivateMonitor(self.source,dest,read_only=True).verify()

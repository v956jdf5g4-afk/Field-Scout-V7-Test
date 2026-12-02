"""Prepare a new verified synthetic trial from a stopped, verified backup.
No changes to running registry, evidence, monitoring history or permissions.
Never use this utility to authorize real entry or to migrate production records.
"""
import argparse, datetime, json, shutil
from pathlib import Path
from backup_bundle import sha
from private_registry import PrivateRegistry, FORMAT, digest, timestamp, valid_id, validate_manifest
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from private_backup import verify
from sampling_drafts import build_draft

ACK = 'SYNTHETIC-ONLY-STOPPED-SOURCE'

def require(ok, message):
    if not ok: raise ValueError(message)

def scopes_checked(registry, scopes):
    require(isinstance(scopes,dict) and set(scopes)=={'owner','technician'},'Explicit source scopes required')
    require(all(isinstance(x,list) and all(valid_id(v) for v in x) and len(set(x))==len(x) for x in scopes.values()),'Invalid source scopes')
    require(set(scopes['technician'])<=set(scopes['owner']),'Technician scope exceeds owner scope')
    for values in scopes.values(): registry.assignment_bundle(values)
    return {role:sorted(values) for role,values in scopes.items()}

def prepare(source, scopes, draft, destination, *, technician, clearance_until=None, now, acknowledgment):
    require(acknowledgment==ACK,'Explicit synthetic-only, stopped-source acknowledgment required')
    require(type(technician) is bool,'Explicit technician scope decision required')
    source=Path(source).resolve(strict=True);destination=Path(destination).resolve()
    require(not destination.exists() and source not in destination.parents,'Destination must be a new directory outside the backup')
    info=verify(source)
    require(info['format']=='field-scout-private-backup-v2','Complete three-store verified backup required')
    registry=PrivateRegistry(source/'registry.sqlite3',read_only=True)
    scope=scopes_checked(registry,scopes)
    require(isinstance(draft,dict) and draft.get('format')=='field-scout-sampling-draft-v1' and isinstance(draft.get('layout'),dict) and isinstance(draft.get('draft_visit'),dict),'Complete sampling draft required')
    layout=draft['layout'];visit=draft['draft_visit'];due=visit.get('due')
    # Recompute, never trust imported coordinates, clearance, count, or field context.
    expected=build_draft(registry,set(scope['owner']),draft.get('basis_visit'),layout.get('requested_count'),layout.get('seed'),due)
    require(draft==expected and expected['draft_visit'] is not None,'Draft differs from regenerated current authorized layout')
    t=timestamp(now);start=timestamp(due)
    require(start>=t,'Proposed visit is already in the past')
    require(start<=t+60*86400,'Synthetic planning window exceeds 60 days')
    # A new held visit stays blocked. A synthetic clearance is a separate explicit input.
    v=dict(visit)
    if clearance_until is not None:
        until=timestamp(clearance_until)
        require(start<until<=start+48*3600,'Synthetic clearance must end within 48 hours after visit start')
        v.update(safe=True,entryValidUntil=clearance_until,clearanceSource='synthetic:explicit-local-trial-review')
    else: until=None
    # Prevent accidentally scheduling simultaneous active windows on one field.
    fields={};existing=[]
    with registry.db() as db:
        db.execute('BEGIN')
        for row in db.execute('SELECT id FROM snapshots ORDER BY rowid'):
            m=registry._snapshot(db,row['id'])
            for f in m['fields']:
                if f['year']==v['year']:fields[f['id']]=f
            existing.extend(m['visits'])
    require(not any(x['id']==v['id'] for x in existing),'Draft already exists; do not duplicate')
    for old in existing:
        if old['fieldId']!=v['fieldId'] or old['year']!=v['year']:continue
        if old['safe'] and until is not None:
            require(until<timestamp(old['due']) or start>timestamp(old['entryValidUntil']),'Overlapping synthetic collection window; review existing assignment first')
        require(timestamp(old['due'])!=start,'Existing same-field visit at proposed time')
    # New ID binds the reviewed draft and exact activation decision. No edits to prior visits.
    v['id']='ASSIGN-'+digest([visit,clearance_until,technician])[:24]
    require(not any(x['id']==v['id'] for x in existing),'Assignment already exists')
    manifest=validate_manifest({'format':FORMAT,'mode':'synthetic-only','snapshotId':v['id'],'fields':[fields[k] for k in sorted(fields)],'visits':[v]})
    new_scopes={role:list(values) for role,values in scope.items()};new_scopes['owner'].append(v['id'])
    if technician:new_scopes['technician'].append(v['id'])
    # Preserve full source stores; use only new paths and verify copied bytes before append.
    destination.mkdir(parents=False,exist_ok=False);data=destination/'data';data.mkdir()
    targets={'registry.sqlite3':destination/'registry.sqlite3','evidence.sqlite3':data/'private-evidence-092.sqlite3','monitor.sqlite3':data/'private-monitor-093.sqlite3'}
    for name,path in targets.items():
        with (source/name).open('rb') as src,path.open('xb') as dst:shutil.copyfileobj(src,dst)
        require(sha(path)==info['files'][name]['sha256'],'Copied source digest mismatch')
    r=PrivateRegistry(targets['registry.sqlite3']);require(r.append(manifest)==1,'New snapshot not appended')
    e=PrivateEvidence(targets['evidence.sqlite3'],r,read_only=True);m=PrivateMonitor(e,targets['monitor.sqlite3'],read_only=True)
    counts={'registry':r.verify(),'evidence':e.verify(),'monitor':m.verify()}
    require(r.identity()==registry.identity() and counts['registry']['visits']==info['counts']['registry']['visits']+1 and counts['evidence']==info['counts']['evidence'] and counts['monitor']==info['counts']['monitor'],'Historical record preservation check failed')
    new_scopes=scopes_checked(r,new_scopes)
    with (destination/'scopes.json').open('x',encoding='utf-8') as out:json.dump(new_scopes,out,indent=2)
    receipt={'format':'field-scout-synthetic-assignment-preparation-v1','source_backup_manifest_sha256':sha(source/'manifest.json'),'draft_sha256':digest(draft),'prepared_at':now,'new_visit':v['id'],'held':not v['safe'],'technician_assigned':technician,'counts':counts,'scope_counts':{role:len(values) for role,values in new_scopes.items()},'files':{str(p.relative_to(destination)):sha(p) for p in [*targets.values(),destination/'scopes.json']},'warning':'Isolated synthetic copy only. Keep old source and device exports. Never run both branches as one active trial. Use a fresh browser profile and explicit port; do not import real records or treat as actual field-entry clearance.'}
    verify(source)
    with (destination/'PREPARED.json').open('x',encoding='utf-8') as out:json.dump(receipt,out,indent=2)
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('verified_backup',type=Path);p.add_argument('source_scopes',type=Path);p.add_argument('draft',type=Path);p.add_argument('new_trial',type=Path);p.add_argument('--technician',choices=['yes','no'],required=True);p.add_argument('--synthetic-clearance-until');p.add_argument('--acknowledge',required=True,choices=[ACK]);a=p.parse_args()
    print(json.dumps(prepare(a.verified_backup,json.loads(a.source_scopes.read_text()),json.loads(a.draft.read_text()),a.new_trial,technician=a.technician=='yes',clearance_until=a.synthetic_clearance_until,now=datetime.datetime.now(datetime.timezone.utc).isoformat(),acknowledgment=a.acknowledge),indent=2))

"""Recover a synthetic offline device export into a NEW verified evidence database.
The existing server archive, registry, and device export are never modified.
A failed recovery retains the incomplete copy but never reports success.
"""
import argparse,json
from pathlib import Path
from private_registry import PrivateRegistry,canonical,valid_id
from private_evidence import PrivateEvidence,FORMAT,require,validate_event
LOCAL='field-scout-private-local-backup-v1'

def recover(registry,archive,export,destination,scopes,device_scope=None):
    require(archive.registry.path==registry.path,'Source registry mismatch')
    require(isinstance(export,dict) and set(export)=={'format','profile','events'} and export['format']==LOCAL,'Invalid offline export')
    p=export['profile'];require(isinstance(p,dict) and set(p) in ({'id','role','instanceId','active','history'},{'id','role','instanceId','active','history','deviceId'}) and p['id']=='profile' and p['role'] in ('owner','technician') and p['instanceId']==registry.identity(),'Wrong device role or registry')
    require(isinstance(scopes,dict) and set(scopes)=={'owner','technician'} and all(isinstance(x,list) for x in scopes.values()),'Explicit server scope required')
    for x in scopes.values():registry.assignment_bundle(x)
    require(set(scopes['technician'])<=set(scopes['owner']),'Invalid server scope');allowed=set(scopes[p['role']]);
    if 'deviceId' in p:
        require(valid_id(p['deviceId']) and isinstance(device_scope,list) and all(valid_id(x) for x in device_scope) and len(set(device_scope))==len(device_scope) and set(device_scope)<=allowed,'Device-bound recovery requires explicit narrower authorized visit scope');allowed=set(device_scope)
    else:require(device_scope is None,'Device scope is only for a device-bound export')
    history=p['history'];active=p['active'];require(isinstance(history,dict) and isinstance(active,list) and set(active)<=set(history) and len(active)==len(set(active)),'Invalid device history')
    for ident,a in history.items():require(registry.assignment_bundle([ident])['assignments']==[a],'Device assignment differs from immutable registry')
    rows=export['events'];require(isinstance(rows,list) and len(rows)<=100000,'Invalid or oversized offline export');seen=set();prepared=[]
    for row in rows:
        require(isinstance(row,dict) and row.get('visit') in history and row['visit'] in allowed,'Event outside explicitly authorized recovery scope; preserve export and obtain scope review')
        validate_event(row,registry);require(row['id'] not in seen,'Duplicate device event ID');seen.add(row['id']);require(p['role']=='owner' or row['type']!='review','Technician export contains owner judgment');prepared.append(row)
    source_counts=archive.verify();dest=Path(destination).resolve();archive.backup(dest);out=PrivateEvidence(dest,registry);added=0;replayed=0
    for row in sorted(prepared,key=lambda x:2 if x['type'] in ('review','resolved') else 1 if x['type']=='no_target' else 0):
        if p['role']=='technician' and row['type']=='resolved':
            with out.db() as db:
                old=db.execute('SELECT * FROM private_events WHERE id=?',(row['id'],)).fetchone();require(old is not None and canonical(out._unpack(old))==canonical(row),'Technician-cached resolution absent or conflicting; owner review required')
            replayed+=1;continue
        n=out.ingest({'format':FORMAT,'event':row},p['role'],allowed);added+=n;replayed+=1-n
    counts=out.verify();require(counts['events']==source_counts['events']+added,'Recovered count mismatch');return {'destination':str(dest),'added':added,'already_archived':replayed,'counts':counts,'notice':'Verified new synthetic recovery copy; never overwrite the active archive. Review the copy before selecting it.'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('registry');p.add_argument('archive');p.add_argument('export_json');p.add_argument('scope_json');p.add_argument('new_evidence');p.add_argument('--device-scope',type=Path,help='Explicit locally reviewed JSON list of authorized visits for device-bound export');a=p.parse_args();r=PrivateRegistry(a.registry,read_only=True);e=PrivateEvidence(a.archive,r,read_only=True);print(json.dumps(recover(r,e,json.loads(Path(a.export_json).read_text(encoding='utf-8')),a.new_evidence,json.loads(Path(a.scope_json).read_text(encoding='utf-8')),device_scope=json.loads(a.device_scope.read_text(encoding='utf-8')) if a.device_scope else None),indent=2))

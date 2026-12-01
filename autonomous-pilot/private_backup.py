"""Independent, non-overwriting recovery bundle for synthetic private registry/evidence."""
import argparse,datetime,hashlib,json
from pathlib import Path
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from backup_bundle import sha
FORMAT='field-scout-private-backup-v1'

def create(registry,evidence,target):
    target=Path(target).resolve();target.mkdir(parents=False,exist_ok=False)
    # Both stores are additive. Capture evidence first so later registry additions do
    # not cause a valid evidence reference to be omitted from the registry snapshot.
    e=target/'evidence.sqlite3';r=target/'registry.sqlite3'
    evidence.backup(e);registry.backup(r)
    frozen=PrivateRegistry(r,read_only=True);counts={'registry':frozen.verify(),'evidence':PrivateEvidence(e,frozen,read_only=True).verify()}
    info={'format':FORMAT,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in (r,e)},'counts':counts}
    with (target/'manifest.json').open('x',encoding='utf-8') as f:json.dump(info,f,indent=2)
    return verify(target)

def verify(target):
    root=Path(target).resolve(strict=True);info=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    if info.get('format')!=FORMAT or set(info.get('files',{}))!={'registry.sqlite3','evidence.sqlite3'}:raise ValueError('Unknown private backup format')
    for name,record in info['files'].items():
        p=root/name
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=record['bytes'] or sha(p)!=record['sha256']:raise ValueError('Backup digest mismatch: '+name)
    registry=PrivateRegistry(root/'registry.sqlite3',read_only=True);counts={'registry':registry.verify(),'evidence':PrivateEvidence(root/'evidence.sqlite3',registry,read_only=True).verify()}
    if counts!=info['counts']:raise ValueError('Backup record counts differ')
    return info

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    c=sub.add_parser('create');c.add_argument('registry');c.add_argument('evidence');c.add_argument('destination');v=sub.add_parser('verify');v.add_argument('destination');a=p.parse_args()
    if a.action=='create':
        registry=PrivateRegistry(a.registry,read_only=True);evidence=PrivateEvidence(a.evidence,registry,read_only=True);result=create(registry,evidence,a.destination)
    else:result=verify(a.destination)
    print(json.dumps(result,indent=2))

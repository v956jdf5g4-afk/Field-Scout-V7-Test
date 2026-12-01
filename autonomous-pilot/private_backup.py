"""Independent, non-overwriting recovery bundle for synthetic private registry/evidence."""
import argparse,datetime,hashlib,json
from pathlib import Path
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from backup_bundle import sha
FORMAT='field-scout-private-backup-v1'
MONITOR_FORMAT='field-scout-private-backup-v2'

def create(registry,evidence,target,monitor=None):
    if monitor is not None and (monitor.source.path!=evidence.path or monitor.registry.path!=registry.path):raise ValueError("Monitor source mismatch")
    target=Path(target).resolve();target.mkdir(parents=False,exist_ok=False)
    # Both stores are additive. Capture evidence first so later registry additions do
    # not cause a valid evidence reference to be omitted from the registry snapshot.
    e=target/'evidence.sqlite3';r=target/'registry.sqlite3'
    paths=[r,e]
    if monitor is not None:
        m=target/'monitor.sqlite3';monitor.backup(m);paths.append(m)
    evidence.backup(e);registry.backup(r)
    frozen=PrivateRegistry(r,read_only=True);archived=PrivateEvidence(e,frozen,read_only=True);counts={'registry':frozen.verify(),'evidence':archived.verify()}
    if monitor is not None:
        from private_monitor import PrivateMonitor
        counts['monitor']=PrivateMonitor(archived,m,read_only=True).verify()
    info={'format':MONITOR_FORMAT if monitor is not None else FORMAT,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in paths},'counts':counts}
    with (target/'manifest.json').open('x',encoding='utf-8') as f:json.dump(info,f,indent=2)
    return verify(target)

def verify(target):
    root=Path(target).resolve(strict=True);info=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    expected={'registry.sqlite3','evidence.sqlite3'}
    if info.get('format')==MONITOR_FORMAT:expected.add('monitor.sqlite3')
    elif info.get('format')!=FORMAT:raise ValueError('Unknown private backup format')
    if set(info.get('files',{}))!=expected:raise ValueError('Missing or unexpected backup files')
    for name,record in info['files'].items():
        p=root/name
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=record['bytes'] or sha(p)!=record['sha256']:raise ValueError('Backup digest mismatch: '+name)
    registry=PrivateRegistry(root/'registry.sqlite3',read_only=True);evidence=PrivateEvidence(root/'evidence.sqlite3',registry,read_only=True);counts={'registry':registry.verify(),'evidence':evidence.verify()}
    if info['format']==MONITOR_FORMAT:
        from private_monitor import PrivateMonitor
        counts['monitor']=PrivateMonitor(evidence,root/'monitor.sqlite3',read_only=True).verify()
    if counts!=info['counts']:raise ValueError('Backup record counts differ')
    return info

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    c=sub.add_parser('create');c.add_argument('registry');c.add_argument('evidence');c.add_argument('destination');c.add_argument('--monitor');v=sub.add_parser('verify');v.add_argument('destination');a=p.parse_args()
    if a.action=='create':
        registry=PrivateRegistry(a.registry,read_only=True);evidence=PrivateEvidence(a.evidence,registry,read_only=True);monitor=None
        if a.monitor:
            from private_monitor import PrivateMonitor
            monitor=PrivateMonitor(evidence,a.monitor,read_only=True)
        result=create(registry,evidence,a.destination,monitor)
    else:result=verify(a.destination)
    print(json.dumps(result,indent=2))

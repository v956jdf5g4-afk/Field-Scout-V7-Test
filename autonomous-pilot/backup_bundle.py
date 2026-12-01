"""Create and verify a non-overwriting, paired synthetic evidence/monitor backup.
No migration, no cloud, no deletion. Stop collection during the backup if practical.
"""
import argparse, hashlib, json, sqlite3, datetime
from contextlib import closing
from pathlib import Path
from monitor import Monitor
from mission_manifest import MANIFEST

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def check_db(path,version):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0]!=version or db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("Database integrity or schema mismatch")
        if version==5:
            for raw,digest in db.execute("SELECT original,sha256 FROM events WHERE original IS NOT NULL"):
                if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError("Original photo digest mismatch")
def copy_db(source,target):
    if not source.is_file():raise ValueError("Missing source database")
    with target.open("xb"):pass
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src,closing(sqlite3.connect(target)) as dest:src.backup(dest)
def validate_pair(archive,ledger):
    check_db(archive,5);check_db(ledger,71)
    m=Monitor(archive,ledger,read_only=True)
    with m.db() as db:tracks,events=m.replay(db)
    m.verify_links(tracks,m.evidence())
    return {"tracks":len(tracks),"monitor_events":len(events)}
def manifest_hash():
    return hashlib.sha256(json.dumps(MANIFEST,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def create(archive,ledger,target):
    archive=Path(archive).resolve(strict=True);ledger=Path(ledger).resolve(strict=True);target=Path(target).resolve()
    if archive==ledger:raise ValueError("Separate databases required")
    # New directory only; failed or partial output is retained and never treated as verified.
    target.mkdir(parents=False,exist_ok=False)
    # Monitoring links are additive; copying ledger first avoids capturing later links
    # to evidence not present in the subsequent source archive snapshot.
    a=target/"evidence.sqlite3";l=target/"monitor.sqlite3"
    copy_db(ledger,l);copy_db(archive,a);counts=validate_pair(a,l)
    info={"format":"field-scout-synthetic-backup-v1","created_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"fixture_manifest_sha256":manifest_hash(),"files":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size} for p in (a,l)},"counts":counts}
    with (target/"manifest.json").open("x",encoding="utf-8") as f:json.dump(info,f,indent=2)
    verify(target)
    return info
def verify(target):
    target=Path(target).resolve(strict=True);info=json.loads((target/"manifest.json").read_text(encoding="utf-8"))
    if info.get("format")!="field-scout-synthetic-backup-v1" or info.get("fixture_manifest_sha256")!=manifest_hash() or set(info.get("files",{}))!={"evidence.sqlite3","monitor.sqlite3"}:raise ValueError("Unknown backup manifest")
    for name,entry in info["files"].items():
        p=target/name
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=entry["bytes"] or sha(p)!=entry["sha256"]:raise ValueError("Backup file digest mismatch: "+name)
    counts=validate_pair(target/"evidence.sqlite3",target/"monitor.sqlite3")
    if counts!=info["counts"]:raise ValueError("Backup record count mismatch")
    return info
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    c=sub.add_parser("create");c.add_argument("archive");c.add_argument("ledger");c.add_argument("destination")
    v=sub.add_parser("verify");v.add_argument("destination")
    a=p.parse_args();result=create(a.archive,a.ledger,a.destination) if a.cmd=="create" else verify(a.destination)
    print(json.dumps(result,indent=2))

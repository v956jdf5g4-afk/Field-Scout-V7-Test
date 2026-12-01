"""Read-only quadrat calibration report from a synthetic 0.5 SQLite archive.
Never changes source data or transmits images. Owner-side offline research tool only.
"""
import argparse, hashlib, json, sqlite3
from contextlib import closing
from pathlib import Path
from quadrat import calibrate, VERSION
from mission_manifest import context, verify_location, photo_key

def report(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file():raise ValueError("Archive file required")
    output={"format":"field-scout-quadrat-report-v1","calibration_version":VERSION,"results":[],"warning":"Synthetic prototype only. Calibration does not establish species, count, coverage or treatment."}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA user_version").fetchone()[0]!=5:raise ValueError("Expected synthetic archive version 0.5")
        db.execute("BEGIN")
        for row in db.execute("SELECT id, field, photo_key, metadata, mime, original, sha256 FROM events WHERE type='photo' ORDER BY id"):
            meta=json.loads(row["metadata"])
            if meta.get("task")!="ground":continue
            v,site=context(meta)
            if not verify_location(meta,v,site) or row["photo_key"]!=photo_key(meta) or meta.get("id")!=row["id"] or meta.get("field")!=row["field"]:raise ValueError("Archive context integrity check failed")
            raw=row["original"]
            if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=row["sha256"]:raise ValueError("Archive image integrity check failed")
            entry={k:meta[k] for k in ("field","year","geometryVersion","visit","site","task")}
            entry.update(photo_event_id=row["id"],image_sha256=row["sha256"])
            if meta.get("fixture") is not False:
                entry.update(status="skipped_fixture",reason="Synthetic example is not measured evidence")
            else:
                try:
                    entry.update(calibrate(raw))
                except (ValueError,OSError) as e:
                    entry.update(status="retake_or_review",reason=str(e))
            output["results"].append(entry)
    return output

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("archive",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=report(a.archive)
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,allow_nan=False)
if __name__=="__main__":main()

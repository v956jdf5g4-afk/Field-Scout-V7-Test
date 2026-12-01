"""Synthetic remote review and repeat-plant tracking. Separate append-only SQLite ledger.
No AI dependency, real data, external calls, automatic identification or treatment advice.
The underlying 0.5 photo archive is read-only to this module.
"""
import hashlib, json, sqlite3, uuid, math, datetime, re
from pathlib import Path
from contextlib import closing, contextmanager
from mission_manifest import VISITS, stamp, context, verify_location

class MonitorError(ValueError):pass
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def valid_id(x):return isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",x) is not None
def fail_if(condition,msg):
    if condition:raise MonitorError(msg)
def label(x):
    fail_if(not isinstance(x,str) or len(x.strip())>120 or not x.strip(),"Enter a species name or Unknown")
    return x.strip()
def height(x):
    if x is None:return None
    fail_if(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=3000,"Height must be measured in mm (0–3000)")
    return x
def date_only(x):
    try:
        d=datetime.date.fromisoformat(x)
        if d.isoformat()!=x:raise ValueError()
        return d
    except (TypeError,ValueError):raise MonitorError("Use YYYY-MM-DD")
def pair_key(visit,site):return visit+"|"+site

class Monitor:
    def __init__(self,archive_path,ledger_path,read_only=False):
        self.archive=Path(archive_path).resolve(strict=True);self.path=Path(ledger_path).resolve(strict=read_only);self.read_only=read_only
        fail_if(self.archive==self.path,"Separate monitoring ledger required")
        with self.db() as db:
            version=db.execute("PRAGMA user_version").fetchone()[0]
            tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            fail_if((tables and (version!=71 or tables!={"monitor_events"})) or version not in (0,71),"Unrecognized ledger; preserve existing file")
            if read_only:
                fail_if(version!=71 or tables!={"monitor_events"},"Unrecognized read-only ledger")
            else:
                db.execute("CREATE TABLE IF NOT EXISTS monitor_events(seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)")
                db.execute("PRAGMA user_version=71")
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=10) if self.read_only else sqlite3.connect(self.path,timeout=10)) as db:
            with db:yield db
    def evidence(self):
        """Complete paired photos, verified original digests and manifest context.
        This does NOT establish that both images depict the same plant.
        """
        pairs={}
        with closing(sqlite3.connect(self.archive.as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            fail_if(db.execute("PRAGMA user_version").fetchone()[0]!=5,"Expected synthetic photo archive 0.5")
            db.execute("BEGIN")
            for r in db.execute("SELECT id,metadata,mime,original,sha256 FROM events WHERE type='photo'"):
                m=json.loads(r["metadata"]);task=m.get("task")
                if task not in ("whole","detail"):continue
                fail_if(not isinstance(r["original"],bytes) or hashlib.sha256(r["original"]).hexdigest()!=r["sha256"],"Corrupt source image; review blocked")
                v=VISITS.get(m.get("visit"))
                fail_if(not v or m["field"]!=v["fieldId"] or m["year"]!=v["year"] or m["geometryVersion"]!=v["geometryVersion"] or not any(s["id"]==m["site"] for s in v["sites"]),"Source context invalid")
                try:
                    vv,ss=context(m);valid=verify_location(m,vv,ss)
                except (ValueError,TypeError,KeyError):valid=False
                fail_if(not valid or m["id"]!=r["id"],"Source photo location or clearance invalid")
                key=pair_key(m["visit"],m["site"])
                p=pairs.setdefault(key,{"key":key,"field":m["field"],"year":m["year"],"geometryVersion":m["geometryVersion"],"visit":m["visit"],"site":m["site"],"date":m["asOf"][:10],"photos":{}})
                fail_if(task in p["photos"],"Duplicate view")
                fail_if(p["date"]!=m["asOf"][:10],"Paired views span different synthetic observation dates")
                # SVG fixtures are never displayed in this separate dashboard.
                image_available=r["mime"] in ("image/jpeg","image/png","image/webp","image/gif")
                p["photos"][task]={"id":r["id"],"sha256":r["sha256"],"fixture":m["fixture"],"at":m["at"],"asOf":m["asOf"],"image_available":image_available}
        return {k:p for k,p in pairs.items() if set(p["photos"])=={"whole","detail"}}
    def photo(self,ident,role,allowed):
        fail_if(role not in ("owner","technician") or not valid_id(ident),"Image unavailable")
        with closing(sqlite3.connect(self.archive.as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            r=db.execute("SELECT field,type,metadata,mime,original,sha256 FROM events WHERE id=?",(ident,)).fetchone()
            fail_if(not r or r["field"] not in allowed or r["type"]!="photo","Image unavailable")
            m=json.loads(r["metadata"])
            fail_if(m.get("id")!=ident or m.get("field")!=r["field"] or m.get("task") not in ("whole","detail"),"Image unavailable")
            try:v,site=context(m);valid=verify_location(m,v,site)
            except (ValueError,TypeError,KeyError):valid=False
            raw=r["original"];mime=r["mime"]
            fail_if(not valid or not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=r["sha256"],"Image integrity check failed")
            # Only raster image formats in this browser endpoint; never SVG.
            signatures={"image/jpeg":raw.startswith(b"\xff\xd8\xff"),"image/png":raw.startswith(b"\x89PNG\r\n\x1a\n"),"image/gif":raw.startswith((b"GIF87a",b"GIF89a")),"image/webp":raw.startswith(b"RIFF") and raw[8:12]==b"WEBP"}
            fail_if(not signatures.get(mime,False),"Image format not supported")
            return mime,raw
    def replay(self,db):
        tracks={};events=[]
        for seq,ident,payload in db.execute("SELECT seq,id,payload FROM monitor_events ORDER BY seq"):
            e=json.loads(payload);events.append(e);kind=e["action"];tid=e["track"]
            if kind in ("start","register"):
                tracks[tid]={"id":tid,"marker":e["marker"],"field":e["field"],"year":e["year"],"geometryVersion":e["geometryVersion"],"site":e["site"],"label":e["label"],"observations":[e["observation"]],"request":None,"active":True,"initial_review_pending":kind=="register","station_status":"installed_reported" if kind=="register" else "synthetic_unverified"}
            else:
                t=tracks[tid]
                if kind=="initial_review":
                    t["label"]=e["label"];t["observations"][0]=e["observation"];t["initial_review_pending"]=False
                elif kind=="label":t["label"]=e["label"]
                elif kind=="request":t["request"]={"visit":e["visit"],"due":e["due"],"deadline":e["deadline"],"instruction":e["instruction"],"submitted":None}
                elif kind=="submit":t["request"]["submitted"]=e["observation"]
                elif kind=="match":
                    if e["same"] is True:t["observations"].append(e["observation"])
                    t["request"]=None
                elif kind=="cancel":t["request"]=None
                elif kind=="retrieve":t["station_status"]="retrieved_reported"
                elif kind=="retire":t["active"]=False;t["station_status"]="retired"
        return tracks,events
    def backup(self,target):
        target=Path(target).resolve()
        fail_if(target==self.archive or target==self.path or target.exists(),"Backup must be a new separate file")
        with target.open("xb"):pass
        with self.db() as src,closing(sqlite3.connect(target)) as dest:src.backup(dest)
    def verify_links(self,tracks,pairs):
        for t in tracks.values():
            obs=list(t["observations"])
            if t["request"] and t["request"]["submitted"] and t["request"]["submitted"].get("pair"):obs.append(t["request"]["submitted"])
            for o in obs:
                p=pairs.get(o["pair"])
                fail_if(not p or o["date"]!=p["date"] or o["evidence"]!={k:{"id":v["id"],"sha256":v["sha256"]} for k,v in p["photos"].items()},"Previously linked source evidence changed or missing")
    # Scope and registry hooks: legacy synthetic mode retains field-level fixture scope;
    # private mode overrides these to require every linked visit and immutable geometry.
    def _visit(self,ident):return VISITS.get(ident)
    def _visits(self,allowed):return [v for v in VISITS.values() if v['fieldId'] in allowed]
    def _pair_allowed(self,p,allowed):return p['field'] in allowed
    def _event_allowed(self,e,allowed):return e['field'] in allowed
    def _track_allowed(self,t,events,allowed):return t['field'] in allowed
    def _visit_allowed(self,v,allowed):return v['fieldId'] in allowed
    def _same_site(self,t,v):return any(s['id']==t['site'] for s in v['sites'])
    def _event_context(self,e,t,events,pairs,allowed):return {}
    def view(self,role,allowed):
        fail_if(role not in ("owner","technician"),"Invalid role")
        pairs=self.evidence()
        with self.db() as db:tracks,events=self.replay(db)
        self.verify_links(tracks,pairs)
        active=[]
        for t in tracks.values():
            if not self._track_allowed(t,events,allowed):continue
            if role=="technician":
                if not t["active"] or (not t["request"] and t["station_status"]=="synthetic_unverified"):continue
                # Do not disclose consultant labels, deadlines, reasoning or judgment history.
                q=t["request"];active.append({"id":t["id"],"marker":t["marker"],"field":t["field"],"year":t["year"],"site":t["site"],"station_status":t["station_status"],"initial_review_pending":t["initial_review_pending"],"reference":pairs.get(t["observations"][-1]["pair"]),"request":{"visit":q["visit"],"due":q["due"],"instruction":q["instruction"],"submitted":q["submitted"] is not None} if q else None})
            else:
                last=t["observations"][-1];first=t["observations"][0];days=(date_only(last["date"])-date_only(first["date"])).days
                growth=(last["height_mm"]-first["height_mm"])/days if days>0 and first["height_mm"] is not None and last["height_mm"] is not None else None
                active.append({**t,"observed_mm_per_day":growth,"growth_basis":"synthetic dates; owner-entered measurements only"})
        permitted={k:p for k,p in pairs.items() if self._pair_allowed(p,allowed)}
        used={o["pair"] for t in tracks.values() for o in t["observations"]}|{pair_key(t["request"]["visit"],t["site"]) for t in tracks.values() if t["request"]}
        station_candidates=[k for k in permitted if k not in used] if role=="technician" else []
        if role=="technician":
            keys=set(station_candidates)|{pair_key(t["request"]["visit"],t["site"]) for t in active if t["request"]};permitted={k:p for k,p in permitted.items() if k in keys}
        return {"role":role,"station_candidates":station_candidates,"visits":[{"id":v["id"],"field":v["fieldId"],"year":v["year"],"geometryVersion":v["geometryVersion"],"due":v["due"][:10],"sites":[s["id"] for s in v["sites"]]} for v in self._visits(allowed) if role=="owner" and v["safe"]],"tracks":active,"pairs":permitted,"unreviewed":[k for k in permitted if k not in used] if role=="owner" else [],"history":[e for e in events if e.get("track") in {t["id"] for t in active} and self._event_allowed(e,allowed)] if role=="owner" else []}
    def apply(self,command,role,allowed):
        fail_if(self.read_only,"Ledger is read-only")
        fail_if(role not in ("owner","technician") or not isinstance(command,dict),"Invalid role or command")
        cid=command.get("id");tid=command.get("track");action=command.get("action")
        fail_if(not valid_id(cid) or not valid_id(tid),"Invalid event or track ID")
        fail_if(action not in ("start","register","initial_review","label","request","submit","match","cancel","retrieve","retire"),"Unknown action")
        fail_if((role=="technician")!=(action in ("register","submit","retrieve")),"Role denied")
        pairs=self.evidence()
        def observation(key,h):
            p=pairs.get(key);fail_if(p is None or not self._pair_allowed(p,allowed),"Paired source photos missing or unauthorized")
            fail_if(len({x["sha256"] for x in p["photos"].values()})!=2,"Whole and detail must be distinct original photographs")
            return {"pair":key,"date":p["date"],"height_mm":height(h),"evidence":{k:{"id":v["id"],"sha256":v["sha256"]} for k,v in p["photos"].items()}}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT payload FROM monitor_events WHERE id=?",(cid,)).fetchone()
            fingerprint=hashlib.sha256(canonical(command).encode()).hexdigest()
            if old:
                prior=json.loads(old[0]);fail_if(prior["fingerprint"]!=fingerprint or prior["role"]!=role or not self._event_allowed(prior,allowed),"Conflicting event ID");return {"added":0}
            tracks,history=self.replay(db);self.verify_links(tracks,pairs);t=tracks.get(tid);e={"id":cid,"track":tid,"action":action,"role":role,"fingerprint":fingerprint}
            if action in ("start","register"):
                fail_if(t is not None,"Track already exists")
                key=command.get("pair");o=observation(key,command.get("height_mm") if action=="start" else None);p=pairs[key];marker=command.get("marker")
                fail_if(not valid_id(marker),"Enter unique station ID")
                fail_if(any(x["marker"]==marker for x in tracks.values()),"Station ID has already been allocated")
                fail_if(any(o["pair"]==key for x in tracks.values() for o in x["observations"]) or any(x["request"] and x["request"]["visit"]==p["visit"] and x["site"]==p["site"] for x in tracks.values()),"Photo pair already assigned or reserved for a repeat visit")
                fail_if(command.get("same_plant_views") is not True,"Confirm both views depict the same plant")
                if action=="register":fail_if(command.get("permission_and_placement") is not True,"Confirm assigned and safe marker placement")
                e.update(marker=marker,field=p["field"],year=p["year"],geometryVersion=p["geometryVersion"],site=p["site"],label=label(command.get("label")) if action=="start" else "Unknown",observation=o)
            else:
                fail_if(t is None or not self._track_allowed(t,history,allowed) or not t["active"],"Unknown or inactive track")
                e["field"]=t["field"];q=t["request"]
                if action=="initial_review":
                    fail_if(not t["initial_review_pending"] or command.get("confirmed") is not True,"Confirm initial paired views and station reference")
                    e["label"]=label(command.get("label"));e["observation"]=observation(t["observations"][0]["pair"],command.get("height_mm"))
                elif action=="label":
                    fail_if(t["initial_review_pending"] or command.get("confirmed") is not True,"Professional confirmation required")
                    e["label"]=label(command.get("label"))
                elif action=="request":
                    fail_if(q is not None or t["initial_review_pending"] or t["station_status"] not in ("installed_reported","synthetic_unverified"),"Complete initial review and confirm station availability first")
                    v=self._visit(command.get("visit"));last=t["observations"][-1];deadline=date_only(command.get("deadline"))
                    fail_if(not v or not v["safe"] or v["fieldId"]!=t["field"] or v["year"]!=t["year"] or v["geometryVersion"]!=t["geometryVersion"] or not self._visit_allowed(v,allowed) or not self._same_site(t,v),"Invalid repeat visit or clearance")
                    fail_if(any(x["id"]!=tid and (any(o["pair"]==pair_key(v["id"],t["site"]) for o in x["observations"]) or (x["request"] and x["request"]["visit"]==v["id"] and x["site"]==t["site"])) for x in tracks.values()),"Repeat photo pair already reserved or assigned")
                    due=date_only(v["due"][:10])
                    fail_if(due<=date_only(last["date"]) or due>deadline,"Revisit must be later and before decision deadline; escalate instead of waiting")
                    e.update(visit=v["id"],due=due.isoformat(),deadline=deadline.isoformat(),instruction="Find the numbered station. Compare reference images. Photograph the same plant, or report that it cannot be located. Never enter without confirmed clearance.")
                elif action=="submit":
                    fail_if(not q or q["submitted"] is not None,"No outstanding repeat assignment")
                    outcome=command.get("outcome")
                    fail_if(outcome not in ("found","not_found","station_moved","unsafe"),"Select follow-up outcome")
                    fail_if(command.get("marker")!=t["marker"],"Station ID mismatch")
                    if outcome=="found":
                        key=pair_key(q["visit"],t["site"]);o=observation(key,None)
                        fail_if(date_only(o["date"])>date_only(q["deadline"]),"Observation is after decision deadline; escalate for review rather than credit timely completion")
                        fail_if(command.get("reference_checked") is not True,"Compare reference views before submitting")
                        previous={v["sha256"] for x in t["observations"] for v in x["evidence"].values()}
                        fail_if(any(v["sha256"] in previous for v in o["evidence"].values()),"Original photo reused from an earlier observation; new evidence required")
                        fail_if(any(o["pair"]==key for x in tracks.values() for o in x["observations"]),"Repeat evidence already linked")
                        e["observation"]={**o,"outcome":outcome}
                    else:e["observation"]={"outcome":outcome}
                elif action=="match":
                    fail_if(not q or not q["submitted"],"No repeat evidence to review")
                    same=command.get("same");fail_if(type(same) is not bool,"Explicit identity decision required")
                    submitted=q["submitted"];e["same"]=same
                    if same:
                        fail_if(submitted.get("outcome")!="found" or command.get("confirmed") is not True,"Cannot confirm unmatched plant")
                        o=observation(submitted["pair"],command.get("height_mm"))
                        fail_if(o["evidence"]!=submitted["evidence"],"Source evidence changed")
                        fail_if(any(o["pair"]==x["pair"] for tr in tracks.values() for x in tr["observations"]),"Repeat evidence already linked")
                        e["observation"]=o
                    else:e["observation"]=submitted
                elif action=="cancel":
                    fail_if(not q,"No outstanding assignment")
                    fail_if(not isinstance(command.get("reason"),str) or not command["reason"].strip() or len(command["reason"])>500,"Cancellation reason required")
                    e["reason"]=command["reason"]
                elif action=="retrieve":
                    fail_if(q is not None or t["station_status"]!="installed_reported" or command.get("marker")!=t["marker"] or command.get("retrieved") is not True,"Resolve follow-up and confirm exact station retrieval")
                elif action=="retire":
                    fail_if(q is not None,"Resolve outstanding assignment before retirement")
                    fail_if(t["station_status"] not in ("retrieved_reported","synthetic_unverified") or command.get("retrieved") is not True,"Technician must report station retrieval first")
            e.update(self._event_context(e,t,history,pairs,allowed))
            db.execute("INSERT INTO monitor_events(id,payload) VALUES(?,?)",(cid,canonical(e)))
            return {"added":1}

"""Read-only recurring visit proposals for the private synthetic registry.
No network, no route instructions, no authorization changes, no automatic entry clearance.
Existing incomplete visits never silently become completed or replaced.
"""
import argparse,datetime,hashlib,json
from pathlib import Path
from private_registry import PrivateRegistry,FORMAT,validate_manifest,timestamp,canonical,valid_id
from private_evidence import PrivateEvidence

UTC=datetime.timezone.utc
def iso(t):return datetime.datetime.fromtimestamp(t,UTC).isoformat()
def propose(registry,evidence,year,now,cadence_days,horizon_days,selected_fields):
    if type(year) is not int or not 1900<=year<=2200 or type(cadence_days) is not int or not 1<=cadence_days<=60 or type(horizon_days) is not int or not 1<=horizon_days<=60:
        raise ValueError("Explicit crop year and cadence/horizon of 1–60 days required")
    if not isinstance(selected_fields,(list,tuple,set,frozenset)) or not selected_fields or not all(valid_id(x) for x in selected_fields):
        raise ValueError("Explicit field scope required")
    if not isinstance(now,str):raise ValueError("Explicit planning timestamp required")
    start=timestamp(now);end=start+horizon_days*86400
    if evidence.registry.path!=registry.path:raise ValueError("Registry/evidence mismatch")
    registry.verify();evidence.verify()
    # The append order defines the latest declared version, not lexical geometry names.
    fields={};visits={}
    with registry.db() as db:
        db.execute("BEGIN")
        for row in db.execute("SELECT id FROM snapshots ORDER BY rowid"):
            m=registry._snapshot(db,row["id"])
            for f in m["fields"]:
                if f["year"]==year:fields[f["id"]]=f
            for v in m["visits"]:
                if v["year"]==year:visits.setdefault(v["fieldId"],[]).append(v)
    if not set(selected_fields)<=set(fields):raise ValueError("Unknown field in requested crop year")
    events={}
    with evidence.db() as db:
        db.execute("BEGIN")
        for row in db.execute("SELECT visit,metadata FROM private_events WHERE year=?",(year,)):
            m=json.loads(row["metadata"]);events.setdefault(row["visit"],[]).append(m)
    rows=[];drafts=[]
    for fid in sorted(set(selected_fields)):
        f=fields[fid];all_visits=visits.get(fid,[]);current=[v for v in all_visits if v["geometryVersion"]==f["geometryVersion"]]
        info={"field":fid,"year":year,"geometryVersion":f["geometryVersion"]}
        def add(state,reason,**extra):rows.append({**info,"state":state,"reason":reason,**extra})
        if not current:
            add("needs_sampling_plan","No prior visit on the latest boundary version; do not copy old sampling points");continue
        def remaining(v):
            expected={(s["id"],task) for s in v["sites"] for task in s["tasks"]}
            es=events.get(v["id"],[]);done={(e["site"],e["task"]) for e in es if e["type"]=="photo"}
            for o in (x for x in es if x['type']=='no_target'):
                done|={(site,task) for site,task in expected if site==o['site'] and task in ('whole','detail')}
            return expected-done
        # Don't duplicate any outstanding assignment, even one on a prior geometry.
        unresolved=[]
        for v in all_visits:
            es=events.get(v["id"],[]);resolved={e["target"] for e in es if e["type"]=="resolved"}
            help_open=any(e["type"]=="help" and e["id"] not in resolved for e in es)
            if remaining(v) or help_open:unresolved.append(v)
        if unresolved:
            v=min(unresolved,key=lambda x:(timestamp(x["due"]),x["id"]))
            state="existing_future_visit" if timestamp(v["due"])>start else "review_existing_visit"
            add(state,"Resolve existing assignment or help before proposing another; no replacement or entry clearance",visit=v["id"]);continue
        v=max(current,key=lambda x:(timestamp(x["due"]),x["id"]))
        es=events.get(v["id"],[])
        photos=[e for e in es if e["type"] in ("photo","no_target")]
        reviewed={ident for e in es if e["type"]=="review" for ident in e["evidenceIds"]}
        if any(e["id"] not in reviewed for e in photos):
            add("review_evidence","Latest visit has original evidence or a sample outcome awaiting professional review",visit=v["id"]);continue
        if not photos:
            add("needs_sampling_plan","No complete prior observation; no recurrence inferred");continue
        anchor=max(timestamp(e["at"]) for e in photos);due=max(start,anchor+cadence_days*86400)
        if due>end:
            add("outside_horizon","Next proposed visit is outside selected planning horizon",due=iso(due));continue
        if datetime.datetime.fromtimestamp(due,UTC).year!=year:
            add("needs_crop_year_review","Proposed date crosses crop-year calendar boundary; no automatic rollover",due=iso(due));continue
        key=hashlib.sha256(canonical([fid,year,f["geometryVersion"],v["id"],iso(due)]).encode()).hexdigest()[:24]
        visit={"id":"PLAN-"+key,"fieldId":fid,"year":year,"geometryVersion":f["geometryVersion"],"crop":f["crop"],"due":iso(due),"safe":False,"entryValidUntil":None,"clearanceSource":None,"sites":v["sites"]}
        if any(x["id"]==visit["id"] for x in all_visits):
            add("existing_proposal","This visit ID already exists; no duplicate created",visit=visit["id"]);continue
        drafts.append(visit);add("proposed_hold","Suggested cadence only; explicit current entry authorization and assignment scope required before collection",visit=visit["id"],due=visit["due"],basis_visit=v["id"])
    draft=None
    if drafts:
        # Include all latest same-year fields to catch adjacency/overlap, never just scoped fields.
        # The draft is owner-private and is NOT distributed as a technician assignment.
        payload={"format":FORMAT,"mode":"synthetic-only","fields":[fields[k] for k in sorted(fields)],"visits":drafts}
        payload["snapshotId"]="PLAN-"+hashlib.sha256(canonical(payload).encode()).hexdigest()[:24]
        draft=validate_manifest(payload)
    return {"format":"field-scout-visit-proposal-v1","registry_id":registry.identity(),"generated_at":iso(start),"year":year,"cadence_days":cadence_days,"horizon_days":horizon_days,"rows":rows,"draft_snapshot":draft,"warning":"Synthetic planning only. Explicit cadence is a scheduling assumption, not an agronomic optimum. No registry, evidence, scope or safety changes performed."}

def scoped_summary(registry,evidence,allowed_visits,year,now,cadence_days,horizon_days):
    """Owner API: return summary rows only, never full registry or draft geometry.
    Require scope over every historical visit of a proposed field; do not expose
    identifiers or data from unassigned visits. Scope is server configured.
    """
    if type(year) is not int or not 1900<=year<=2200 or type(cadence_days) is not int or not 1<=cadence_days<=60 or type(horizon_days) is not int or not 1<=horizon_days<=60:raise ValueError("Invalid planning settings")
    scope=set(allowed_visits)
    permitted=registry.assignment_bundle(scope)["assignments"]
    fields={a["field"]["id"] for a in permitted if a["field"]["year"]==year}
    # Omitted/hidden visits must not affect exposed identifiers or scheduling decisions.
    eligible=set(fields)
    with registry.db() as db:
        for row in db.execute("SELECT id,payload FROM visits"):
            v=json.loads(row["payload"])
            if v["year"]==year and v["fieldId"] in fields and row["id"] not in scope:
                eligible.discard(v["fieldId"])
    # All proposal fields must have complete owner scope; no geometry is returned.
    blocked=[{"field":x,"year":year,"state":"scope_review","reason":"Complete field assignment scope required for recurring planning"} for x in sorted(fields-eligible)]
    if not eligible:
        return {"format":"field-scout-scoped-plan-v1","rows":blocked,"cadence_days":cadence_days,"horizon_days":horizon_days,"warning":"No eligible scoped fields; no access or assignments changed."}
    p=propose(registry,evidence,year,now,cadence_days,horizon_days,eligible)
    return {"format":"field-scout-scoped-plan-v1","rows":[{k:v for k,v in row.items() if k!="geometryVersion"} for row in p["rows"]]+blocked,"cadence_days":cadence_days,"horizon_days":horizon_days,"warning":p["warning"]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("registry",type=Path);p.add_argument("evidence",type=Path);p.add_argument("--year",type=int,required=True);p.add_argument("--now",required=True);p.add_argument("--cadence-days",type=int,required=True);p.add_argument("--horizon-days",type=int,required=True);p.add_argument("--field",action="append",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    r=PrivateRegistry(a.registry,read_only=True);e=PrivateEvidence(a.evidence,r,read_only=True);result=propose(r,e,a.year,a.now,a.cadence_days,a.horizon_days,a.field)
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,allow_nan=False)

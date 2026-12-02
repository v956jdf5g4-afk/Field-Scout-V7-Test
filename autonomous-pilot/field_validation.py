"""Paired-plant field validation, with preregistered provider/threshold and disjoint field groups.
This scores independently supplied labels; it cannot verify their truth or authorize autonomy.
No network, no automatic model changes. JSON inputs/outputs stay on the owner's machine.
"""
import argparse, hashlib, json, math, re
from pathlib import Path
from vision_benchmark import norm,TARGETS

HEX=re.compile(r"[0-9a-f]{64}")
NEG={"crop","other_weed","unknown","no_plant"}
VIEWS={"whole","detail"}

def nonempty(s):return isinstance(s,str) and bool(s.strip())
def digest(s):return isinstance(s,str) and bool(HEX.fullmatch(s))
def ratio(a,b):return a/b if b else None
def wilson(a,b):
    if not b:return None
    z=1.95996398454;p=a/b;d=1+z*z/b
    mid=(p+z*z/(2*b))/d;radius=z*math.sqrt(p*(1-p)/b+z*z/(4*b*b))/d
    return [max(0,mid-radius),min(1,mid+radius)]
def canonical(o):return json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def hash_obj(o):return hashlib.sha256(canonical(o).encode()).hexdigest()

def evaluate(protocol,truth,predictions):
    if not isinstance(protocol,dict) or not all(nonempty(protocol.get(k)) for k in ("protocol_id","provider","model_version","dataset_version")):raise ValueError("Incomplete locked protocol")
    threshold=protocol.get("score_threshold")
    if type(threshold) not in (int,float) or not math.isfinite(threshold) or not 0<=threshold<=1:raise ValueError("Invalid locked threshold")
    if not isinstance(truth,list) or not isinstance(predictions,list):raise ValueError("Expected arrays")
    truthmap={};photos=set();groups={};plants=set()
    for t in truth:
        if not isinstance(t,dict) or not all(nonempty(t.get(k)) for k in ("sample_id","field_group","session_id","plant_id","label_source")) or type(t.get("season")) is not int or t.get("split") not in ("calibration","holdout"):raise ValueError("Incomplete truth provenance")
        ident=t["sample_id"];plant=(t["field_group"],t["season"],t["plant_id"])
        if ident in truthmap or plant in plants:raise ValueError("Duplicate plant/sample; two views belong in one sample")
        plants.add(plant);truthmap[ident]=t
        old=groups.setdefault(t["field_group"],t["split"])
        if old!=t["split"]:raise ValueError("Field group crosses calibration and holdout")
        label=norm(t.get("label"))
        if label not in TARGETS|NEG:raise ValueError("Unsupported truth class; use explicit negative category")
        if t.get("label_verified") is not True:raise ValueError("Independent label verification required")
        views=t.get("views")
        if not isinstance(views,dict) or set(views)!=VIEWS or not all(digest(v) for v in views.values()):raise ValueError("Two original image hashes required")
        for v in views.values():
            if v in photos:raise ValueError("Duplicate image hash across views/samples")
            photos.add(v)
    preds={}
    for p in predictions:
        if not isinstance(p,dict) or p.get("sample_id") not in truthmap or p["sample_id"] in preds:raise ValueError("Unknown/duplicate prediction")
        t=truthmap[p["sample_id"]]
        if t["split"]!="holdout" or p.get("provider")!=protocol["provider"] or p.get("model_version")!=protocol["model_version"] or p.get("views")!=t["views"]:raise ValueError("Prediction does not match locked holdout evidence and provider")
        preds[p["sample_id"]]=p
    pairs=[]
    for t in truth:
        if t["split"]!="holdout":continue
        p=preds.get(t["sample_id"]);decision=None
        if p:
            per=p.get("predictions")
            if not isinstance(per,dict) or set(per)!=VIEWS:raise ValueError("Both view predictions required")
            labels=[];scores=[]
            for view in sorted(VIEWS):
                q=per[view]
                if not isinstance(q,dict) or not nonempty(q.get("label")) or type(q.get("score")) not in (float,int) or not math.isfinite(q["score"]) or not 0<=q["score"]<=1:raise ValueError("Invalid prediction")
                labels.append(norm(q["label"]));scores.append(q["score"])
            if labels[0]==labels[1] and labels[0] in TARGETS and min(scores)>=threshold:decision=labels[0]
        pairs.append((norm(t["label"]),decision,t["field_group"],t["season"]))
    if not pairs:raise ValueError("No holdout")
    accepted=sum(p is not None for _,p,_,_ in pairs);correct=sum(a==b for a,b,_,_ in pairs)
    crop=[p for t,p,_,_ in pairs if t=="crop"];neg=[p for t,p,_,_ in pairs if t in NEG];crop_false=sum(p is not None for p in crop)
    per={}
    for label in sorted(TARGETS):
        actual=sum(t==label for t,_,_,_ in pairs);pred=sum(p==label for _,p,_,_ in pairs);tp=sum(t==p==label for t,p,_,_ in pairs)
        per[label]={"support":actual,"accepted_predictions":pred,"correct":tp,"precision":ratio(tp,pred),"recall_including_abstentions":ratio(tp,actual),"missed_or_abstained":actual-tp}
    return {"protocol_sha256":hash_obj(protocol),"holdout_truth_sha256":hash_obj([t for t in truth if t["split"]=="holdout"]),"prediction_sha256":hash_obj(predictions),"holdout_plants":len(pairs),"independent_field_groups_declared":len({g for _,_,g,_ in pairs}),"seasons":sorted({s for _,_,_,s in pairs}),"accepted":accepted,"correct":correct,"coverage":ratio(accepted,len(pairs)),"accepted_precision":ratio(correct,accepted),"precision_wilson_95":wilson(correct,accepted),"crop_negative_support":len(crop),"crop_false_weeds":crop_false,"crop_false_weed_rate":ratio(crop_false,len(crop)),"all_negative_support":len(neg),"all_negative_false_weeds":sum(p is not None for p in neg),"per_species":per,"status":"evidence_for_review_only","warning":"Declared field groups and labels need independent audit; Wilson interval assumes independent plants and is descriptive, not a clustered field-level confidence bound. No autonomous clearance."}

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("protocol",type=Path);a.add_argument("truth",type=Path);a.add_argument("predictions",type=Path);a.add_argument("--output",required=True,type=Path);args=a.parse_args()
    result=evaluate(*[json.loads(p.read_text(encoding="utf-8")) for p in (args.protocol,args.truth,args.predictions)])
    with args.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,allow_nan=False)
if __name__=="__main__":main()

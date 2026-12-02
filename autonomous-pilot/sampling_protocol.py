"""Evidence aggregation for an experimental quadrat protocol, not an agronomic threshold.
A plan is frozen before collection; targeted samples never enter representative means.
No external dependencies. All values refer to one crop-year visit and its declared plan.
"""
import math, re
from collections import defaultdict

def number(v):return type(v) in (int,float) and math.isfinite(v)
def required_independent_draws(occupied_fraction, detection_probability):
    """Illustrative probability model ONLY: independent perfect-detection draws."""
    if not all(number(x) and 0<x<1 for x in (occupied_fraction,detection_probability)):raise ValueError("Fractions must be between 0 and 1")
    return math.ceil(math.log1p(-detection_probability)/math.log1p(-occupied_fraction))

def summarize(plan,results):
    if not isinstance(plan,dict) or not isinstance(results,list):raise ValueError("Explicit plan and results required")
    context=("field_id","crop_year","visit_id","geometry_version","plan_version")
    if any(not isinstance(plan.get(k),str) or not plan[k].strip() for k in context if k!="crop_year") or type(plan.get("crop_year")) is not int:raise ValueError("Missing visit context")
    sites=plan.get("sites")
    if not isinstance(sites,list) or not sites:raise ValueError("No planned sites")
    if not isinstance(plan.get("species"),list) or not plan["species"] or not all(isinstance(x,str) and x.strip() for x in plan["species"]) or len(set(plan["species"]))!=len(plan["species"]):raise ValueError("Explicit species roster required")
    species=plan["species"];site_map={}
    for s in sites:
        if not isinstance(s,dict) or not isinstance(s.get("site_id"),str) or not s["site_id"] or s["site_id"] in site_map or s.get("kind") not in ("representative","targeted") or not number(s.get("area_m2")) or s["area_m2"]<=0:raise ValueError("Invalid plan site")
        site_map[s["site_id"]]=s
    observed={};digests=set()
    for r in results:
        if not isinstance(r,dict) or any(r.get(k)!=plan[k] for k in context):raise ValueError("Wrong visit or plan context")
        key=r.get("site_id")
        if key not in site_map or key in observed:raise ValueError("Unknown or repeated site")
        digest=r.get("image_sha256")
        if not isinstance(digest,str) or not re.fullmatch("[0-9a-f]{64}",digest) or digest in digests:raise ValueError("Missing or repeated image evidence")
        digests.add(digest);observed[key]=r
        if r.get("area_m2")!=site_map[key]["area_m2"]:raise ValueError("Sampling area differs from plan")
        counts=r.get("counts")
        if not isinstance(counts,dict) or any(k not in species or type(v) is not int or v<0 for k,v in counts.items()):raise ValueError("Invalid counts")
    def eligible(r):
        return r.get("coverage_verified") is True and r.get("identity_verified") is True and r.get("uncertain_plant_ids")==[] and set(r["counts"])==set(species) and r.get("review_source") in ("qualified_human","independently_validated_detector")
    representative=[s for s in sites if s["kind"]=="representative"]
    targeted=[s for s in sites if s["kind"]=="targeted"]
    missing=[s["site_id"] for s in representative if s["site_id"] not in observed or not eligible(observed[s["site_id"]])]
    valid=[observed[s["site_id"]] for s in representative if s["site_id"] in observed and eligible(observed[s["site_id"]])]
    area=sum(r["area_m2"] for r in valid)
    sums={k:sum(r["counts"][k] for r in valid) for k in species}
    # Equal-area sample pooling is not an acreage-weighted estimate for unequal-probability strata.
    equal_area=len({s["area_m2"] for s in representative})==1
    complete=bool(representative and not missing and equal_area)
    return {"context":{k:plan[k] for k in context},"planned_representative":len(representative),"eligible_representative":len(valid),"missing_or_unverified":missing,"representative_area_m2":area,"representative_sample_density_m2":{k:v/area for k,v in sums.items()} if complete else None,"targeted_findings":[{"site_id":s["site_id"],"observation":observed.get(s["site_id"])} for s in targeted],"status":"sample_summary_only" if complete else "more_evidence_required","field_wide_clearance":False,"warning":"Even complete sample summaries do not prove absence across a field. Sampling design, independence, detection accuracy and agronomic treatment decisions require validation."}

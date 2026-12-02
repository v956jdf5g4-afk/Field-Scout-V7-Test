"""Deterministic interval weather linkage for observed plant growth.
Only full supplied daily records are used. No forecast, no invented weather,
no automatic species base temperature or treatment decision.
"""
import datetime,math,hashlib,json
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def date(x):
    if not isinstance(x,str):raise ValueError("Expected ISO date")
    d=datetime.date.fromisoformat(x)
    if x!=d.isoformat():raise ValueError("Expected ISO date")
    return d
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def summarize(track,weather,base_c):
    if not isinstance(track,dict) or not isinstance(weather,dict) or not isinstance(track.get("observations"),list):raise ValueError("Explicit track and daily weather object required")
    if not finite(base_c) or not -20<=base_c<=40:raise ValueError("Specify an explicit experimental base temperature in Celsius")
    if not all(isinstance(weather.get(k),str) and weather[k].strip() for k in ("source","station_or_grid","dataset_version","timezone","data_kind")):raise ValueError("Weather source, location, version and timezone required")
    if weather["data_kind"] not in ("station_observation","gridded_estimate","synthetic_fixture"):raise ValueError("Weather provenance invalid")
    if not isinstance(weather.get("daily"),list):raise ValueError("Daily weather required")
    if weather.get("field")!=track.get("field") or weather.get("year")!=track.get("year"):raise ValueError("Weather field/year mismatch")
    days={}
    for row in weather["daily"]:
        d=date(row["date"])
        if d in days:raise ValueError("Duplicate daily weather")
        lo,hi,r=(row.get(k) for k in ("tmin_c","tmax_c","precip_mm"))
        if not (finite(lo) and finite(hi) and -80<=lo<=hi<=65 and finite(r) and 0<=r<=1500):raise ValueError("Invalid daily observations")
        days[d]=(lo,hi,r)
    obs=track["observations"];intervals=[]
    for a,b in zip(obs,obs[1:]):
        start,end=date(a["date"]),date(b["date"]);elapsed=(end-start).days
        if elapsed<=0 or elapsed>366:raise ValueError("Observation dates invalid or interval exceeds one crop year")
        # Day-binned approximation: start date inclusive, end date exclusive.
        required=[start+datetime.timedelta(days=i) for i in range(elapsed)]
        missing=[d.isoformat() for d in required if d not in days]
        h1,h2=a.get("height_mm"),b.get("height_mm")
        for h in (h1,h2):
            if h is not None and (not finite(h) or not 0<=h<=3000):raise ValueError("Invalid measured height")
        gdd=None;rain=None
        if not missing:
            gdd=sum(max(0,(days[d][0]+days[d][1])/2-base_c) for d in required)
            rain=sum(days[d][2] for d in required)
        change=h2-h1 if h1 is not None and h2 is not None else None
        intervals.append({"start":start.isoformat(),"end":end.isoformat(),"elapsed_days":elapsed,"height_change_mm":change,"mm_per_day":change/elapsed if change is not None else None,"gdd_c_days":gdd,"rain_mm":rain,"missing_weather_days":missing,"mm_per_gdd":change/gdd if change is not None and gdd is not None and gdd>0 else None})
    return {"track":track.get("id"),"field":track.get("field"),"year":track.get("year"),"label":track.get("label"),"experimental_base_c":base_c,"weather_source":{k:weather[k] for k in ("source","station_or_grid","dataset_version","timezone","data_kind")},"weather_sha256":hashlib.sha256(canonical(weather).encode()).hexdigest(),"intervals":intervals,"warning":"Descriptive day-binned weather association only: start date included, end date excluded; not a prediction, local field measurement, validated species growth model or spray timing rule. Weather estimates and owner measurements may be inaccurate."}

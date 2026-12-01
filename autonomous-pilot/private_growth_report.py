"""Owner-local report linking confirmed tracked plants to preserved NOAA station weather.
No external requests, no changes to source databases, no treatment recommendations.
"""
import argparse,copy,datetime,json
from pathlib import Path
from zoneinfo import ZoneInfo
from private_registry import PrivateRegistry,timestamp
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from noaa_weather import load_dly
from growth_weather import summarize

def report(monitor,track_id,raw,station,version,accessed,timezone,base_c):
    monitor.verify();zone=ZoneInfo(timezone)
    with monitor.db() as db:
        tracks,history=monitor.replay(db)
    if track_id not in tracks:raise ValueError("Unknown monitored plant")
    t=tracks[track_id]
    if t["initial_review_pending"] or len(t["observations"])<2:raise ValueError("Two explicitly linked, reviewed observations required")
    pairs=monitor.evidence();monitor.verify_links({track_id:t},pairs)
    obs=[];details=[]
    for o in t["observations"]:
        p=pairs[o["pair"]]
        if any(ph["fixture"] for ph in p["photos"].values()):raise ValueError("Illustrative fixture cannot support measured growth report")
        dates={datetime.datetime.fromtimestamp(timestamp(ph["at"]),zone).date().isoformat() for ph in p["photos"].values()}
        if len(dates)!=1:raise ValueError("Paired views span station-local dates; review temporal context")
        local=next(iter(dates));obs.append({**o,"date":local})
        details.append({"pair":o["pair"],"original_utc_date":o["date"],"local_calendar_date":local,"height_mm":o["height_mm"],"evidence":o["evidence"]})
    a,b=obs[0]["date"],obs[-1]["date"]
    if b<=a:raise ValueError("Observations do not span separate increasing local dates")
    end=(datetime.date.fromisoformat(b)-datetime.timedelta(days=1)).isoformat()
    weather=load_dly(raw,station,t["field"],t["year"],a,end,version,accessed,timezone)
    result=summarize({**t,"observations":obs},weather,base_c)
    return {"format":"field-scout-private-growth-report-v1","registry_id":monitor.registry.identity(),"plant_id":t["id"],"station_marker":t["marker"],"label":t["label"],"observation_provenance":details,"weather":weather,"growth":result,"warning":"Observed, owner-reviewed heights and day-binned station weather. Reported weather day boundaries may not equal local midnight. No field-wide inference, validated growth prediction, or spray timing."}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("registry",type=Path);p.add_argument("evidence",type=Path);p.add_argument("monitor",type=Path);p.add_argument("weather_file",type=Path);p.add_argument("--track",required=True);p.add_argument("--station",required=True);p.add_argument("--version",required=True);p.add_argument("--accessed",required=True);p.add_argument("--timezone",required=True);p.add_argument("--base-c",type=float,required=True);p.add_argument("--output",required=True,type=Path);a=p.parse_args()
    r=PrivateRegistry(a.registry,read_only=True);e=PrivateEvidence(a.evidence,r,read_only=True);m=PrivateMonitor(e,a.monitor,read_only=True);out=report(m,a.track,a.weather_file.read_bytes(),a.station,a.version,a.accessed,a.timezone,a.base_c)
    with a.output.open("x",encoding="utf-8") as f:json.dump(out,f,indent=2,allow_nan=False)
if __name__=="__main__":main()

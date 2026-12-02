"""Offline import of NOAA/NCEI GHCN-Daily per-station .dly files (format v3).
Source format: https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt
No external requests. Keep the original file alongside the resulting JSON. 
This is station weather, not a measurement inside the field or a forecast.
"""
import argparse,calendar,datetime,hashlib,json,re
from pathlib import Path
from zoneinfo import ZoneInfo
STATION=re.compile(r"[A-Z0-9]{11}\Z")
ELEMENTS={"TMAX":"tmax_c","TMIN":"tmin_c","PRCP":"precip_mm"}
SOURCE="NOAA NCEI GHCN-Daily station file"
def iso_date(s):
    if not isinstance(s,str):raise ValueError("ISO date required")
    d=datetime.date.fromisoformat(s)
    if d.isoformat()!=s:raise ValueError("ISO date required")
    return d
def load_dly(raw,station,field,year,start,end,version,accessed,timezone):
    if not isinstance(raw,bytes) or not raw or len(raw)>100*1024*1024:raise ValueError("Nonempty bounded source file required")
    if not isinstance(station,str) or not STATION.fullmatch(station):raise ValueError("Explicit NOAA station ID required")
    if not isinstance(field,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",field) or type(year) is not int or not 1900<=year<=2200:raise ValueError("Explicit field and crop year required")
    if not isinstance(version,str) or not re.fullmatch(r"3\.\d{1,4}",version):raise ValueError("Specify the published GHCN-Daily version")
    access=iso_date(accessed);lo,hi=iso_date(start),iso_date(end)
    if hi<lo or (hi-lo).days>366 or hi>access:raise ValueError("Date interval invalid or extends beyond source access date")
    ZoneInfo(timezone)
    entries={};seen=set();issues={}
    def reject_day(d,element,reason):issues.setdefault(d,[]).append(element+":"+reason)
    for line in raw.decode("ascii").splitlines():
        if len(line)!=269 or line[:11]!=station:raise ValueError("Unexpected station or malformed fixed-width line")
        y,m=int(line[11:15]),int(line[15:17]);days=calendar.monthrange(y,m)[1];element=line[17:21]
        key=(y,m,element)
        if key in seen:raise ValueError("Duplicate station/month/element line")
        seen.add(key)
        if element not in ELEMENTS:continue
        for i in range(days):
            d=datetime.date(y,m,i+1)
            if not lo<=d<=hi:continue
            slot=line[21+8*i:29+8*i];value=int(slot[:5]);mf,qf,sf=slot[5:]
            if value==-9999 or sf==" ":
                reject_day(d,element,"missing value/source");continue
            if qf!=" ":
                reject_day(d,element,"NOAA quality flag "+qf);continue
            # Conservative exclusions: incomplete/assumed/trace precipitation,
            # lagged or undocumented temperature, and GSOD-derived daily summaries.
            permitted={" ","D","F","G"} if element=="PRCP" else {" ","H"}
            if mf not in permitted or sf=="S":
                reject_day(d,element,"unsupported measurement/source flag "+mf.strip()+"/"+sf);continue
            x=value/10
            if (element=="PRCP" and not 0<=x<=1500) or (element!="PRCP" and not -80<=x<=65):
                reject_day(d,element,"outside supported range");continue
            entries.setdefault(d,{})[ELEMENTS[element]]=x
    daily=[];missing=[]
    for offset in range((hi-lo).days+1):
        d=lo+datetime.timedelta(days=offset);values=entries.get(d,{})
        if set(values)!=set(ELEMENTS.values()) or values["tmin_c"]>values["tmax_c"]:
            reasons=issues.get(d,[])+["missing "+k for k in ELEMENTS.values() if k not in values]
            if set(values)==set(ELEMENTS.values()):reasons.append("minimum exceeds maximum")
            missing.append({"date":d.isoformat(),"reasons":reasons});continue
        daily.append({"date":d.isoformat(),**values})
    return {"field":field,"year":year,"source":SOURCE,"station_or_grid":station,"dataset_version":version,"timezone":timezone,"data_kind":"station_observation","daily":daily,"source_sha256":hashlib.sha256(raw).hexdigest(),"source_access_date":accessed,"source_url":"https://www.ncei.noaa.gov/pub/data/ghcn/daily/all/"+station+".dly","interval":{"start":start,"end":end,"inclusive":True},"missing_or_flagged":missing,"warning":"Conservative subset of station daily summaries; trace and incomplete rain are missing, not zero. Station reporting-day boundaries may differ from the field or UTC photo dates. No spatial interpolation or spray/entry decision."}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source_file",type=Path);p.add_argument("--station",required=True);p.add_argument("--field",required=True);p.add_argument("--year",required=True,type=int);p.add_argument("--start",required=True);p.add_argument("--end",required=True);p.add_argument("--version",required=True);p.add_argument("--accessed",required=True);p.add_argument("--timezone",required=True);p.add_argument("--output",required=True,type=Path)
    a=p.parse_args();result=load_dly(a.source_file.read_bytes(),a.station,a.field,a.year,a.start,a.end,a.version,a.accessed,a.timezone)
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,allow_nan=False)
if __name__=="__main__":main()

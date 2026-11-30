"""Fictional visit/site manifest. Coordinates are in open ocean; do not travel.
Not an operational field roster or safety authorization. Shared browser/server test fixture.
"""
import json,math,datetime
from pathlib import Path
R=6371008.8;RAD=math.pi/180
TASK_IDS=('ground','whole','detail')
BASE=[('DEMO-A','Soybeans',95,True,'exception'),('DEMO-B','Corn',65,True,'routine'),('DEMO-C','Wheat',99,False,'blocked')]

def build_manifest():
    fields=[];visits=[]
    for year in (2027,2028):
        for i,(ident,crop,risk,safe,case) in enumerate(BASE):
            if year==2028 and ident!='DEMO-A':continue
            x=-160+i*.003;y=0
            version=f'fictional-{year}-v1'
            fields.append({'id':ident,'year':year,'geometryVersion':version,'crop':crop,'geometry':{'type':'Polygon','coordinates':[[[x,y],[x+.002,y],[x+.002,y+.002],[x,y+.002],[x,y]]]}})
            dates=['06-12','06-19'] if year==2027 and ident=='DEMO-A' else ['06-12']
            for seq,date in enumerate(dates,1):
                due=f'{year}-{date}T00:00:00Z';end=(datetime.datetime.fromisoformat(due.replace('Z','+00:00'))+datetime.timedelta(days=4)).isoformat().replace('+00:00','Z')
                count=2 if ident=='DEMO-A' else 1
                coords=[(.0005,.0005),(.0015,.0015)] if count==2 else [(.001,.001)]
                sites=[{'id':f'S{i+1}','longitude':x+dx,'latitude':y+dy,'radiusM':25,'tasks':list(TASK_IDS)} for i,(dx,dy) in enumerate(coords)]
                visits.append({'id':f'{ident}-{year}-V{seq}','fieldId':ident,'year':year,'geometryVersion':version,'crop':crop,'risk':risk,'safe':safe,'case':case,'due':due,'entryValidUntil':end if safe else None,'sites':sites})
    return {'format':'field-scout-synthetic-manifest-v1','fields':fields,'visits':visits}
MANIFEST=build_manifest();VISITS={v['id']:v for v in MANIFEST['visits']};FIELDS={f['id'] for f in MANIFEST['fields']}

def stamp(value):
    if not isinstance(value,str):raise ValueError('Missing timestamp')
    d=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Timestamp must have timezone')
    return d.timestamp()

def finite(v):return type(v) in (int,float) and math.isfinite(v)
def distance(lon,lat,site):return math.hypot((lon-site['longitude'])*R*RAD*math.cos(site['latitude']*RAD),(lat-site['latitude'])*R*RAD)

def context(row):
    v=VISITS.get(row.get('visit'))
    if not v or row.get('field')!=v['fieldId'] or row.get('year')!=v['year'] or row.get('geometryVersion')!=v['geometryVersion']:raise ValueError('Wrong visit, field, crop year or geometry version')
    site=next((s for s in v['sites'] if s['id']==row.get('site')),None)
    if row.get('type') in ('photo','help','resolved') and not site:raise ValueError('Unknown sampling site')
    if row.get('type') in ('photo','help'):
        if not v['safe'] or not stamp(v['due'])<=stamp(row.get('asOf'))<=stamp(v['entryValidUntil']):raise ValueError('Simulated entry clearance absent or expired')
        if row.get('task') not in site['tasks']:raise ValueError('Task not assigned at this site')
    return v,site

def verify_location(row,v,site):
    p=row.get('location');source=p.get('source') if isinstance(p,dict) else None
    if source not in ('simulated','device-test') or not all(finite(p.get(k)) for k in ('longitude','latitude','accuracy','timestamp')):return False
    lon,lat,a,t=(p[k] for k in ('longitude','latitude','accuracy','timestamp'))
    if not -180<=lon<=180 or not -90<=lat<=90 or not 0<a<=25:return False
    age=stamp(row['at'])-t/1000
    if not 0<=age<=30:return False
    f=next(x for x in MANIFEST['fields'] if x['id']==v['fieldId'] and x['year']==v['year'] and x['geometryVersion']==v['geometryVersion']);ring=f['geometry']['coordinates'][0];xs=[q[0] for q in ring];ys=[q[1] for q in ring];m=a+2
    if not min(xs)<lon<max(xs) or not min(ys)<lat<max(ys):return False
    if min((lon-min(xs))*R*RAD*math.cos(lat*RAD),(max(xs)-lon)*R*RAD*math.cos(lat*RAD),(lat-min(ys))*R*RAD,(max(ys)-lat)*R*RAD)<=m:return False
    return distance(lon,lat,site)+a<=site['radiusM']

def photo_key(row):return '|'.join(row[k] for k in ('visit','site','task'))
if __name__=='__main__':print(json.dumps(MANIFEST,separators=(',',':')))

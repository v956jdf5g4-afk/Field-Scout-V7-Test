"""Create a new, local, fictional private trial. No customer data or travel guidance."""
import argparse,datetime,json,math,uuid
from pathlib import Path
from private_registry import FORMAT,PrivateRegistry,validate_manifest


def create_trial(destination,now=None,*,test_center=None,confirm_noncustomer_permitted=False):
    # All positions are fictional open-ocean fixtures. Never navigate to them.
    now=now or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:raise ValueError('Time zone required')
    if test_center is not None:
        if not confirm_noncustomer_permitted:raise ValueError('Explicit confirmation of a permitted noncustomer device-test location is required')
        if len(test_center)!=2 or not all(type(v) in (int,float) and math.isfinite(v) for v in test_center):raise ValueError('Finite latitude and longitude required')
        lat,lon=test_center
        if not -69.9<lat<69.9 or not -179.9<lon<179.9:raise ValueError('Unsupported test center')
    year=now.year;key=uuid.uuid4().hex[:12];fields=[];visits=[]
    fixtures=(('TRIAL-A','Soybeans',True),('TRIAL-B','Corn',False),('TRIAL-OWNER','Wheat',True)) if test_center is None else (('TRIAL-DEVICE','Synthetic test',True),)
    for i,(name,crop,safe) in enumerate(fixtures):
        x=-160+i*.003;y=0;version=f'{key}-v1'
        f={'id':name,'year':year,'geometryVersion':version,'crop':crop,'geometry':{'type':'Polygon','coordinates':[[[x,y],[x+.002,y],[x+.002,y+.002],[x,y+.002],[x,y]]]}}
        if test_center is not None:
            # Test polygon is invented around the supplied permitted point, not a real field boundary.
            dx=60/(111195*math.cos(math.radians(lat)));dy=60/111195
            f['geometry']['coordinates']=[[[lon-dx,lat-dy],[lon+dx,lat-dy],[lon+dx,lat+dy],[lon-dx,lat+dy],[lon-dx,lat-dy]]]
        fields.append(f)
        for j in range(2 if i==0 else 1):
            due=now+datetime.timedelta(days=j*2,hours=-1)
            until=due+datetime.timedelta(hours=48) if safe else None
            sites=[{'id':'S1','longitude':x+.0005,'latitude':y+.0005,'radiusM':25,'tasks':['ground','whole','detail']},{'id':'S2','longitude':x+.0015,'latitude':y+.0015,'radiusM':25,'tasks':['ground','whole','detail']}]
            if test_center is not None:sites=[{'id':'S1','longitude':lon,'latitude':lat,'radiusM':25,'tasks':['ground','whole','detail']}]
            visits.append({'id':f'{name}-{key}-V{j+1}','fieldId':name,'year':year,'geometryVersion':version,'crop':crop,'due':due.isoformat(),'safe':safe,'entryValidUntil':until.isoformat() if until else None,'clearanceSource':'synthetic:local-browser-fixture-only' if safe else None,'sites':sites})
    manifest=validate_manifest({'format':FORMAT,'snapshotId':'TRIAL-'+key,'mode':'synthetic-only','fields':fields,'visits':visits})
    scopes={'owner':[v['id'] for v in visits],'technician':[v['id'] for v in visits if v['fieldId']!='TRIAL-OWNER']}
    dest=Path(destination).resolve();dest.mkdir(parents=False,exist_ok=False)
    registry=PrivateRegistry(dest/'registry.sqlite3');registry.append(manifest);counts=registry.verify()
    for path,value in [(dest/'snapshot.json',manifest),(dest/'scopes.json',scopes)]:
        with path.open('x',encoding='utf-8') as file:json.dump(value,file,indent=2)
    return {'directory':str(dest),'registry':counts,'scope_counts':{k:len(v) for k,v in scopes.items()},'notice':('Invented local test geometry. Only the explicitly permitted test point; no agricultural entry authorization or real field records.' if test_center is not None else 'Fictional ocean coordinates. Browser-emulated GPS only; do not travel. No real field records or entry authorization.')}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('new_directory');p.add_argument('--test-center',nargs=2,type=float,metavar=('LAT','LON'),help='Optional explicitly permitted noncustomer device-test location, kept local');p.add_argument('--confirm-noncustomer-permitted',action='store_true');args=p.parse_args();print(json.dumps(create_trial(args.new_directory,test_center=args.test_center,confirm_noncustomer_permitted=args.confirm_noncustomer_permitted),indent=2))

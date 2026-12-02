"""Deterministic candidate interior sampling layout; research/synthetic only.
SDSU Extension, Scouting Wheat Fields: https://extension.sdstate.edu/scouting-wheat-fields
The published guidance supports representative coverage and targeted problem-area sampling,
not the specific count or algorithm here. No validated agronomic sampling guarantee.
"""
import hashlib,json,math,random
from shapely.geometry import Point,shape,mapping
from shapely.ops import transform
from geometry import R,RAD,assign_fix
from private_registry import canonical,digest,valid_id


def candidates(field,all_fields,count,seed,*,radius_m=25,minimum_spacing_m=60):
    if type(count) is not int or not 1<=count<=30 or type(radius_m) not in (int,float) or not math.isfinite(radius_m) or not 5<=radius_m<=25 or type(minimum_spacing_m) not in (int,float) or not math.isfinite(minimum_spacing_m) or not 2*radius_m+2<minimum_spacing_m<=1000:
        raise ValueError('Invalid experimental sampling parameters')
    if not valid_id(seed):raise ValueError('Explicit reproducible plan seed required')
    if not isinstance(field,dict) or field not in all_fields:raise ValueError('Explicit field in complete current geometry set required')
    geom=shape(field['geometry'])
    if geom.is_empty or not geom.is_valid or geom.geom_type not in ('Polygon','MultiPolygon') or geom.area<=0:raise ValueError('Valid polygon required')
    center=geom.centroid;lon,lat=center.x,center.y
    if abs(lat)>70 or geom.bounds[2]-geom.bounds[0]>1 or geom.bounds[3]-geom.bounds[1]>1:raise ValueError('Unsupported local projection')
    sx=R*RAD*math.cos(lat*RAD);sy=R*RAD
    def xy(x,y,z=None):
        try:return ([(v-lon)*sx for v in x],[(v-lat)*sy for v in y])
        except TypeError:return ((x-lon)*sx,(y-lat)*sy)
    plane=transform(xy,geom)
    # Keep the entire location tolerance and margin inside the boundary, including holes.
    eligible=plane.buffer(-(radius_m+4))
    if eligible.is_empty or eligible.area<=0:raise ValueError('No geometrically eligible interior; do not reduce safety margin automatically')
    coverage=eligible.area/plane.area
    rng=random.Random(int(hashlib.sha256(canonical([seed,field['id'],field['year'],field['geometryVersion'],digest(field)]).encode()).hexdigest(),16))
    components=list(eligible.geoms) if eligible.geom_type=='MultiPolygon' else [eligible]
    components=[p for p in components if p.area>0]
    weights=[(p.bounds[2]-p.bounds[0])*(p.bounds[3]-p.bounds[1]) for p in components];selected=[];sites=[]
    # Bounding-box-weighted draws followed by interior rejection, then spacing rejection. This is deliberately not an
    # unbiased design-based estimator; report exclusions and candidate status.
    attempts=0;max_attempts=max(2000,3000*count)
    while len(sites)<count and attempts<max_attempts:
        attempts+=1;part=rng.choices(components,weights=weights,k=1)[0];x0,y0,x1,y1=part.bounds;x=rng.uniform(x0,x1);y=rng.uniform(y0,y1)
        if not part.contains(Point(x,y)) or any(math.hypot(x-a,y-b)<minimum_spacing_m for a,b in selected):continue
        px,py=round(lon+x/sx,9),round(lat+y/sy,9)
        fix={'longitude':px,'latitude':py,'accuracy':radius_m,'timestamp':0};a=assign_fix(fix,all_fields,field['year'],0)
        if a.get('fieldId')!=field['id'] or a.get('geometryVersion')!=field['geometryVersion']:continue
        selected.append((x,y));sites.append({'id':f'R{len(sites)+1:02d}','longitude':px,'latitude':py,'radiusM':radius_m,'tasks':['ground','whole','detail']})
    result={'algorithm':'candidate-interior-v2','seed':seed,'field':field['id'],'year':field['year'],'geometryVersion':field['geometryVersion'],'geometry_sha256':digest(field),'requested_count':count,'generated_count':len(sites),'minimum_spacing_m':minimum_spacing_m,'location_radius_m':radius_m,'approx_field_area_m2':round(plane.area,2),'approx_eligible_interior_fraction':coverage,'attempts':attempts,'candidate_sites':sites,'site_kind':'candidate_representative_interior','status':'candidate_only' if len(sites)==count else 'insufficient_eligible_points','warning':'Research layout only. Number of points and exclusions require crop/pest-specific validation. Interior buffer excludes margins, access hazards and patch risk need separate targeted assessment. Spacing rejection is not an unbiased field estimator. Never authorize entry or navigate from this output.'}
    return result

if __name__=='__main__':
    import argparse
    from pathlib import Path
    from private_registry import PrivateRegistry
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('registry',type=Path);p.add_argument('--year',type=int,required=True);p.add_argument('--field',required=True);p.add_argument('--count',type=int,required=True);p.add_argument('--seed',required=True);p.add_argument('--radius-m',type=float,default=25);p.add_argument('--minimum-spacing-m',type=float,default=60);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=PrivateRegistry(a.registry,read_only=True);r.verify();fields={}
    with r.db() as db:
        for row in db.execute('SELECT id FROM snapshots ORDER BY rowid'):
            for f in r._snapshot(db,row['id'])['fields']:
                if f['year']==a.year:fields[f['id']]=f
    if a.field not in fields:raise ValueError('Unknown field in explicitly selected crop year')
    result=candidates(fields[a.field],list(fields.values()),a.count,a.seed,radius_m=a.radius_m,minimum_spacing_m=a.minimum_spacing_m)
    with a.output.open('x',encoding='utf-8') as out:json.dump(result,out,indent=2,allow_nan=False)

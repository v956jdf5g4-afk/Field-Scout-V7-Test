"""Conservative local WGS84 geometry assignment, matching the supported browser model.
Synthetic/test only; topology validation on imported polygons remains a separate gate.
No navigation, access authorization, survey-grade accuracy or geodesic claim.
"""
import math
R=6371008.8;RAD=math.pi/180
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def coord(p):return isinstance(p,list) and len(p)==2 and all(finite(x) for x in p) and abs(p[0])<=180 and abs(p[1])<=90
def project(p,origin):return ((p[0]-origin[0])*R*RAD*math.cos(origin[1]*RAD),(p[1]-origin[1])*R*RAD)
def segment_distance(a,b):
    dx=b[0]-a[0];dy=b[1]-a[1];n=dx*dx+dy*dy
    if not n:return math.hypot(*a)
    t=max(0,min(1,-(a[0]*dx+a[1]*dy)/n))
    return math.hypot(a[0]+t*dx,a[1]+t*dy)
def ring_metrics(ring,origin):
    pts=[project(p,origin) for p in ring]
    if any(math.hypot(*p)>100000 for p in pts):raise ValueError('Outside local projection range')
    inside=False;distance=math.inf
    for a,b in zip(pts,pts[1:]):
        distance=min(distance,segment_distance(a,b))
        if (a[1]>0)!=(b[1]>0) and 0<(b[0]-a[0])*(-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside,distance
def bounds(ring):
    xs=[p[0] for p in ring];ys=[p[1] for p in ring]
    return min(xs),min(ys),max(xs),max(ys)
def polygons(geometry):
    if not isinstance(geometry,dict) or geometry.get('type') not in ('Polygon','MultiPolygon'):raise ValueError('Invalid geometry')
    polys=[geometry.get('coordinates')] if geometry['type']=='Polygon' else geometry.get('coordinates')
    if not isinstance(polys,list) or not polys:raise ValueError('Missing polygon')
    for poly in polys:
        if not isinstance(poly,list) or not poly:raise ValueError('Invalid polygon')
        for ring in poly:
            if not isinstance(ring,list) or len(ring)<4 or len(ring)>20000 or not all(coord(p) for p in ring) or ring[0]!=ring[-1]:raise ValueError('Invalid ring')
            if len({tuple(p) for p in ring[:-1]})<3:raise ValueError('Degenerate ring')
            x,y=ring[0]
            area=sum((a[0]-x)*(b[1]-y)-(a[1]-y)*(b[0]-x) for a,b in zip(ring,ring[1:]))
            if not area:raise ValueError('Degenerate ring')
        x0,y0,x1,y1=bounds(poly[0])
        if x1-x0>1 or y1-y0>1 or x1<=x0 or y1<=y0:raise ValueError('Unsupported field extent')
        for hole in poly[1:]:
            hx0,hy0,hx1,hy1=bounds(hole)
            if not x0<=hx0<hx1<=x1 or not y0<=hy0<hy1<=y1:raise ValueError('Invalid hole extent')
    return polys
def assign_fix(fix,fields,year,now_ms):
    def uncertain(reason):return {'state':'uncertain','reason':reason}
    if not isinstance(fix,dict) or not coord([fix.get('longitude'),fix.get('latitude')]) or not finite(fix.get('accuracy')) or not 0<fix['accuracy']<=25 or not finite(fix.get('timestamp')) or not finite(now_ms) or not 0<=now_ms-fix['timestamp']<=30000:return uncertain('Missing, stale or imprecise location')
    if not isinstance(fields,list) or type(year) is not int or abs(fix['latitude'])>70:return uncertain('Unsupported geometry or crop year')
    origin=[fix['longitude'],fix['latitude']];margin=fix['accuracy']+2;hits=[];touch=[]
    try:
        ids=set()
        for f in fields:
            if not isinstance(f,dict):raise ValueError('Invalid field')
            if f.get('year')!=year:continue
            fid=f.get('id');version=f.get('geometryVersion')
            if not isinstance(fid,str) or not fid or fid in ids or not isinstance(version,str) or not version:raise ValueError('Invalid field identity')
            ids.add(fid);inside=near=clear=False
            for poly in polygons(f.get('geometry')):
                x0,y0,x1,y1=bounds(poly[0]);pad=margin/(R*RAD*math.cos(origin[1]*RAD))
                if not x0-pad<=origin[0]<=x1+pad or not y0-pad<=origin[1]<=y1+pad:continue
                metrics=[ring_metrics(r,origin) for r in poly]
                in_poly=metrics[0][0] and not any(m[0] for m in metrics[1:])
                distance=min(m[1] for m in metrics)
                inside=inside or in_poly;near=near or in_poly or distance<=margin;clear=clear or (in_poly and distance>margin)
            if near:touch.append(f)
            if inside and clear:hits.append(f)
    except (ValueError,TypeError,OverflowError) as e:return uncertain(str(e))
    if len(hits)!=1 or len(touch)!=1:return uncertain('Outside field, near boundary or overlapping fields')
    f=hits[0]
    return {'state':'assigned','fieldId':f['id'],'year':year,'geometryVersion':f['geometryVersion'],'accuracy':fix['accuracy'],'margin':margin}

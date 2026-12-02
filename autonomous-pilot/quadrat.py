"""Experimental planar quadrat calibration. Local only; no AI species or height claims.
Four 50 mm ArUco tags, all upright, mounted outside a 500 x 500 mm inner square.
Coordinates in mm from upper-left INSIDE corner. Print at actual size and physically verify.
"""
import argparse, hashlib, io, json, math
from pathlib import Path

VERSION="quadrat-500mm-v1"
SIDE=500.0
TAG=50.0
ORIGINS={0:(-60,-60),1:(510,-60),2:(510,510),3:(-60,510)}
def calibrate(raw):
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    if not raw or len(raw)>20*1024*1024:raise ValueError("Invalid image byte size")
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>50_000_000:raise ValueError("Image too large")
        rgb=np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    detector=cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50))
    corners,ids,_=detector.detectMarkers(gray)
    if ids is None or sorted(ids.flatten().tolist())!=sorted(ORIGINS):raise ValueError("Show all four unique numbered frame markers, and no other tags")
    src=[];dst=[]
    for marker,tag in zip(corners,ids.flatten()):
        points=marker.reshape(4,2)
        edges=np.linalg.norm(points-np.roll(points,1,axis=0),axis=1)
        if edges.min()<24:raise ValueError("Frame markers too small: move closer")
        if points.min()<4 or (points[:,0]>=gray.shape[1]-4).any() or (points[:,1]>=gray.shape[0]-4).any():raise ValueError("Frame is clipped")
        x,y=ORIGINS[int(tag)]
        src.extend(points);dst.extend([(x,y),(x+TAG,y),(x+TAG,y+TAG),(x,y+TAG)])
    src=np.asarray(src,dtype=np.float64);dst=np.asarray(dst,dtype=np.float64)
    # A fit to all four tags can absorb a misplaced tag into perspective.
    # Check each tag using the other three as independent constraints.
    for k in range(4):
        mask=np.ones(16,dtype=bool);mask[4*k:4*k+4]=False
        check,_=cv2.findHomography(src[mask],dst[mask],0)
        if check is None or not np.isfinite(check).all():raise ValueError("Frame geometry cannot be independently checked")
        held=cv2.perspectiveTransform(src[~mask].reshape(1,-1,2),check)[0]
        if not np.isfinite(held).all() or float(np.linalg.norm(held-dst[~mask],axis=1).max())>12:raise ValueError("Frame marker placement inconsistent: verify the frame")
    h,_=cv2.findHomography(src,dst,0)
    if h is None or not np.isfinite(h).all():raise ValueError("Frame geometry invalid")
    projected=cv2.perspectiveTransform(src.reshape(1,-1,2),h)[0]
    err=np.linalg.norm(projected-dst,axis=1)
    if float(err.max())>4:raise ValueError("Frame geometry inconsistent: flatten frame and retake overhead")
    inner=np.asarray([[[0.,0.],[SIDE,0.],[SIDE,SIDE],[0.,SIDE]]])
    inverse=np.linalg.inv(h);quad=cv2.perspectiveTransform(inner,inverse)[0]
    if not np.isfinite(quad).all() or not cv2.isContourConvex(quad.astype(np.float32)) or (quad<4).any() or (quad[:,0]>=gray.shape[1]-4).any() or (quad[:,1]>=gray.shape[0]-4).any():raise ValueError("Inner sampling area not fully visible")
    if abs(cv2.contourArea(quad.astype(np.float32)))<0.08*gray.size:raise ValueError("Sampling square too small in image")
    # Reject mirrored images and excessively oblique viewpoints.
    if cv2.contourArea(quad.astype(np.float32),oriented=True)<=0:raise ValueError("Mirrored frame")
    edge=np.linalg.norm(quad-np.roll(quad,1,axis=0),axis=1)
    if edge.min()/edge.max()<0.5:raise ValueError("Camera too oblique: hold directly above frame")
    return {"version":VERSION,"image_sha256":hashlib.sha256(raw).hexdigest(),"image_width":int(gray.shape[1]),"image_height":int(gray.shape[0]),"area_m2":0.25,"max_reprojection_mm":round(float(err.max()),3),"pixel_to_mm":h.tolist(),"inner_corners_px":quad.tolist(),"status":"geometry_candidate_only","limitations":"Planar coordinates only; physical frame dimensions, lens distortion, vegetation occlusion and real phone validation remain unverified. No plant height or field-wide inference."}

def density(calibration, observations):
    """Count verified distinct plant bases within the calibrated image, not boxes or leaves.
    A human or future validated detector must supply coordinates and identity.
    Boundary convention: include top/left, exclude bottom/right. Near-edge points abstain.
    """
    import numpy as np
    if calibration.get("version")!=VERSION or calibration.get("status")!="geometry_candidate_only" or calibration.get("area_m2")!=.25:raise ValueError("Invalid frame calibration")
    if not isinstance(observations,list):raise ValueError("Explicit observation list required")
    h=np.asarray(calibration["pixel_to_mm"],dtype=float)
    if h.shape!=(3,3) or not np.isfinite(h).all():raise ValueError("Invalid transform")
    counts={};uncertain=[];seen=set();points=[]
    for p in observations:
        ident=p.get("plant_id");species=p.get("species");xy=p.get("base_px")
        if not isinstance(ident,str) or not ident or ident in seen:raise ValueError("Missing or duplicate plant identity")
        seen.add(ident)
        if not isinstance(xy,list) or len(xy)!=2 or not all(type(n) in (int,float) and math.isfinite(n) for n in xy):raise ValueError("Invalid base coordinates")
        if not 0<=xy[0]<calibration["image_width"] or not 0<=xy[1]<calibration["image_height"]:raise ValueError("Point outside photograph")
        q=h@np.asarray([*xy,1.])
        if not np.isfinite(q).all() or abs(q[2])<1e-12:raise ValueError("Invalid projected plant base")
        x,y=q[:2]/q[2]
        if any(math.hypot(x-a,y-b)<2 for a,b in points):raise ValueError("Duplicate or indistinguishable plant bases")
        points.append((x,y))
        if x < -5 or y < -5 or x > SIDE+5 or y > SIDE+5:continue
        if min(abs(x),abs(y),abs(x-SIDE),abs(y-SIDE))<=5 or p.get("verified") is not True or not isinstance(species,str) or not species.strip():
            uncertain.append(ident);continue
        if 0<=x<SIDE and 0<=y<SIDE:
            species=species.strip().lower();counts[species]=counts.get(species,0)+1
    return {"status":"incomplete" if uncertain else "sample_only_unvalidated_coverage","counts":counts,"plants_per_m2":{k:v/.25 for k,v in counts.items()},"uncertain_plant_ids":uncertain,"area_m2":.25,"image_sha256":calibration["image_sha256"],"warning":"Only supplied verified plant bases are counted. Empty input is not evidence of zero weeds. No whole-field estimate."}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("image",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=calibrate(a.image.read_bytes())
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
if __name__=="__main__":main()

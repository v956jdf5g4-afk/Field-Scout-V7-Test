import unittest, io
import cv2
import numpy as np
from PIL import Image
from quadrat import calibrate,density,ORIGINS

def image_bytes(arr):
    b=io.BytesIO();Image.fromarray(arr).save(b,format="PNG");return b.getvalue()

def frame(missing=None,shift=None):
    a=np.full((740,740),255,dtype=np.uint8)
    d=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    for tag,(x,y) in ORIGINS.items():
        if tag==missing:continue
        x+=120;y+=120
        if tag==shift:x+=20
        a[int(y):int(y+50),int(x):int(x+50)]=cv2.aruco.generateImageMarker(d,tag,50)
    return a

class Quadrat(unittest.TestCase):
    def test_straight(self):
        r=calibrate(image_bytes(frame()))
        self.assertEqual(r["area_m2"],.25)
        self.assertLess(r["max_reprojection_mm"],4)
        np.testing.assert_allclose(r["inner_corners_px"],[[120,120],[620,120],[620,620],[120,620]],atol=2)
    def test_perspective(self):
        a=frame();src=np.float32([[0,0],[739,0],[739,739],[0,739]])
        dst=np.float32([[85,40],[770,110],[700,760],[30,680]])
        t=cv2.getPerspectiveTransform(src,dst)
        r=calibrate(image_bytes(cv2.warpPerspective(a,t,(850,850),borderValue=255)))
        expected=cv2.perspectiveTransform(np.float32([[[120,120],[620,120],[620,620],[120,620]]]),t)[0]
        np.testing.assert_allclose(r["inner_corners_px"],expected,atol=3)
    def test_missing(self):
        with self.assertRaises(ValueError):calibrate(image_bytes(frame(missing=2)))
    def test_shifted(self):
        with self.assertRaises(ValueError):calibrate(image_bytes(frame(shift=2)))
    def test_small(self):
        with self.assertRaises(ValueError):calibrate(image_bytes(cv2.resize(frame(),(200,200))))
    def test_density(self):
        r=calibrate(image_bytes(frame()))
        p=lambda i,x,y,v=True:{"plant_id":i,"species":"kochia","base_px":[x,y],"verified":v}
        d=density(r,[p("a",200,200),p("b",300,300),p("c",50,50),p("d",400,400,False),p("e",120,300)])
        self.assertEqual(d["plants_per_m2"],{"kochia":8.0})
        self.assertEqual(d["uncertain_plant_ids"],["d","e"])
        self.assertEqual(d["status"],"incomplete")
    def test_duplicate(self):
        r=calibrate(image_bytes(frame()))
        p={"plant_id":"a","species":"kochia","base_px":[200,200],"verified":True}
        with self.assertRaises(ValueError):density(r,[p,dict(p,plant_id="b")])
    def test_empty_not_zero(self):
        r=calibrate(image_bytes(frame()))
        d=density(r,[])
        self.assertEqual(d["status"],"sample_only_unvalidated_coverage")
        self.assertIn("not evidence of zero",d["warning"])
if __name__=="__main__":unittest.main(verbosity=2)

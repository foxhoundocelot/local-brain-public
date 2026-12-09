import numpy as np, trimesh
from PIL import Image, ImageDraw
s=trimesh.load('older_man.glb'); g=list(s.geometry.values())[0]
V=g.vertices;F=g.faces;UV=g.visual.uv
img=Image.new('I',(1024,1024),-1); d=ImageDraw.Draw(img)
fy=V[F][:,:,1].mean(1)
for f,y in zip(F,fy):
    pts=[(UV[i,0]*1023,(1-UV[i,1])*1023) for i in f]
    d.polygon(pts,fill=int(y*10000))
Y=np.array(img)/10000.
np.save('ymap.npy',Y)
print((Y<0).mean())

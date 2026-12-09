import trimesh, numpy as np, colorsys
from PIL import Image
from skimage import color as skc
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
s=trimesh.load('older_man.glb'); g=list(s.geometry.values())[0]
V=g.vertices; F=g.faces; UV=g.visual.uv
T=np.asarray(g.visual.material.baseColorTexture.convert('RGB').resize((1024,1024)))/255.
lab=skc.rgb2lab(T)
protos={'skin':(232,165,130),'shirt':(125,140,110),'pants':(70,100,150),'hair':(170,170,170),'leather':(95,65,35),'eyewhite':(240,240,240)}
P=skc.rgb2lab(np.array([[c for c in protos.values()]])/255.)[0]
d=((lab[:,:,None,:]-P[None,None])**2).sum(-1)
cls=d.argmin(-1); names=list(protos)
for i,n in enumerate(names): print(n,(cls==i).mean().round(3))
Y=np.load('ymap.npy')
from scipy import ndimage
# fill unknown texels with nearest known height
idx=ndimage.distance_transform_edt(Y<0,return_distances=False,return_indices=True)
Y=Y[tuple(idx)]
NECK=0.715
si,hi,li=names.index('shirt'),names.index('hair'),names.index('leather'),
names.append('belt')
cls[(cls==si)&(Y>NECK)]=hi          # greenish bits on the head = moustache/hair
cls[(cls==li)&(Y>0.30)]=len(names)-1 # leather above the ankles = belt
for i,n in enumerate(names): print(n,(cls==i).mean().round(3))
np.save('cls.npy',cls)
def recolor(T,mapping):
    out=T.copy()
    for n,tgt in mapping.items():
        i=names.index(n); m=cls==i
        L=lab[:,:,0][m]; Lm=np.median(L)
        t=skc.rgb2lab(np.array([[tgt]])/255.)[0,0]
        new=np.zeros((m.sum(),3)); new[:,0]=np.clip(t[0]+(L-Lm),0,100); new[:,1]=t[1]; new[:,2]=t[2]
        out[m]=skc.lab2rgb(new[None])[0]
    return out
# neck cut
CUT=0.715
fc=V[F].mean(1)
head=(fc[:,1]>CUT)&(np.abs(fc[:,0])<0.16)
print('head faces',head.sum(),'body',(~head).sum())
def render(ax,Tx,faces_mask,offset=(0,0),title=''):
    f=F[faces_mask]; uvc=UV[f].mean(1)
    px=np.clip((uvc[:,0]*1023).astype(int),0,1023); py=np.clip(((1-uvc[:,1])*1023).astype(int),0,1023)
    col=Tx[py,px]
    tri=V[f]; n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); n/= (np.linalg.norm(n,axis=1,keepdims=True)+1e-9)
    vis=n[:,2]>0
    sh=0.55+0.45*np.clip(n[:,2]*0.8+n[:,1]*0.3,0,1)
    order=np.argsort(tri[:,:,2].mean(1))
    order=order[vis[order]]
    polys=tri[order][:,:,:2]+np.array(offset)
    ax.add_collection(PolyCollection(polys,facecolors=np.clip(col[order]*sh[order,None],0,1),edgecolors='none'))
    if title: ax.text(offset[0],-0.06,title,ha='center',fontsize=9)
variants=[
 ('original',{}),
 ('cop (navy)',{'shirt':(40,55,95),'pants':(35,45,80),'leather':(25,25,25)}),
 ('nurse (teal) + dark skin',{'shirt':(60,150,150),'pants':(60,150,150),'skin':(120,80,55),'hair':(30,25,20),'leather':(235,235,235),'belt':(40,40,40)}),
 ('cook (white) + tan skin',{'shirt':(235,235,230),'pants':(60,60,60),'skin':(190,135,95),'hair':(60,40,25)}),
 ('office + brown skin',{'shirt':(170,190,220),'pants':(70,70,75),'skin':(150,100,70),'hair':(20,20,20),'leather':(20,20,20)}),
 ('mail carrier',{'shirt':(130,155,190),'pants':(40,55,95),'skin':(210,160,120),'hair':(110,75,45)}),
]
fig,ax=plt.subplots(figsize=(18,5.6))
for k,(t,mp) in enumerate(variants):
    Tx=recolor(T,mp) if mp else T
    render(ax,Tx,np.ones(len(F),bool),(k*0.8,0),t)
# head split demo
render(ax,T,~head,(len(variants)*0.8,0),'body piece')
render(ax,T,head,(len(variants)*0.8+0.6,0.12),'head piece (lifted)')
ax.set_xlim(-0.45,len(variants)*0.8+1.0); ax.set_ylim(-0.1,1.15); ax.set_aspect('equal'); ax.axis('off')
plt.tight_layout(); plt.savefig('mix_sheet.png',dpi=110,facecolor='white')

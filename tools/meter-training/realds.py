"""Muestras de entrenamiento a partir de audio sintetizado y transcrito por el motor de verdad (audtr/*.pkl)."""
import glob,pickle,re,numpy as np
from gen import mf,FPS,SIGS,sample
R=None
def load(split="train"):
    global R
    if R is None:
        R=[]
        for f in sorted(glob.glob("audtr/*.pkl")+glob.glob("audpop/*.pkl")):
            r=pickle.load(open(f,"rb")); i=int(re.findall(r"(\d+)\.pkl",f)[0])
            if len(r["notes"])<14 or len(r["bars"])<3: continue
            if (i%20==0)==(split=="val"): R.append(r)
        n={}; 
        for r in R: s=max({b[3] for b in r["bars"]},key=lambda s:sum(b[3]==s for b in r["bars"])); r["k"]=s; n[s]=n.get(s,0)+1
        w=np.array([n[r["k"]]**-.45*(1.6 if "real_drums" in r else 1.) for r in R]); load.w=w/w.sum()
    return R
def real(rng,T=1536,aug=True,r=None):
    L=load(); r=r if r is not None else L[int(rng.choice(len(L),p=load.w))]
    N=np.array([n[:4] for n in r["notes"]],float); st,en,p,v=N.T.copy(); k=float(np.exp(rng.uniform(-.13,.13))) if aug else 1.; span=T/FPS
    bt=[(x*k,j==0,int(q==1.5),SIGS.index(b[3])) for b in r["bars"] for j,(x,q) in enumerate(zip(b[1],b[2]))]; end=bt[-1][0]+(bt[-1][0]-bt[-2][0])
    st*=k;en*=k; tot=end; off=rng.uniform(0,tot-span) if aug and tot>span*1.1 else -(rng.uniform(0,1) if aug else 0)
    if aug:
        p+=int(rng.integers(-6,7)); q=rng.random(len(st))>rng.choice([0,0,.04,.1]); st,en,p,v=st[q],en[q],p[q],v[q]; st=st+rng.normal(0,rng.choice([0,.004,.008]),len(st))
        if rng.random()<.2 and len(st)>40:            # un registro menos (otra instrumentación)
            c=np.quantile(p,rng.uniform(.15,.5)); q=p>=c if rng.random()<.5 else p<=np.quantile(p,rng.uniform(.6,.9)); st,en,p,v=st[q],en[q],p[q],v[q]
    if v.max()>1.5: v=v/127
    st=st-off;en=en-off; q=(st>=0)&(st<span); st,en,p,v=st[q],np.minimum(en[q],span),np.clip(p[q],21,108),v[q]
    if len(st)<10: return None
    Z=lambda s:(lambda m:0 if m in("bombo","tom") else 1 if m in("caja","conga","timbal","cencerro","claves") else 2)(re.search(r"kind='(\w+)'",s).group(1))
    hh=r["hits"]
    if aug and rng.random()<.2: hh=[]                       # otro motor, o sin percusión
    elif aug and hh and rng.random()<.3: hh=[x for x in hh if rng.random()>.2]
    D=[(t*k-off,Z(str(c)),z) for t,z,c in hh]; D=[d for d in D if 0<=d[0]<span]
    F=mf.features(st,np.maximum(en,st+.03),p,v,D,span)[:T]
    B=np.zeros(T,np.float32);W=B.copy();K=np.full(T,-1,np.int64);S=K.copy(); x=[(b[0]-off)*FPS for b in bt]+[(end-off)*FPS]
    for i,b in enumerate(bt):
        f=int(round(x[i])); lo,hi=max(0,f),min(T,int(round(x[i+1])))
        if hi>lo: K[lo:hi]=b[2];S[lo:hi]=b[3]
        for d,u in((0,1),(-1,.4),(1,.4)):
            if 0<=f+d<T:
                B[f+d]=max(B[f+d],u)
                if b[1]: W[f+d]=max(W[f+d],u)
    V=np.zeros(T,np.float32); V[max(0,int(x[0])):int(min(T,max(0,min(x[-1],st.max()*FPS+25))))]=1
    return F.astype(np.float32),B,W,K,S,V
def mixed(bank,rng,pr):
    if rng.random()<pr:
        for _ in range(5):
            z=real(rng)
            if z is not None: return z
    return sample(bank,rng)

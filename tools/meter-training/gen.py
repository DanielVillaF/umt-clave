"""Muestras de entrenamiento: música con compás conocido, «tocada» y transcrita con los defectos del motor."""
import pickle, sys, importlib.util, numpy as np, collections
spec=importlib.util.spec_from_file_location("mf","/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src/partituras/core/meter_features.py")
mf=importlib.util.module_from_spec(spec); spec.loader.exec_module(mf); FPS=mf.FPS
SIGS=["2/4","3/4","4/4","2/2","3/8","6/8","9/8","12/8","6/4","3/2","5/4","7/4","5/8","7/8","8/8","10/8","11/8"]
GROUPS={"5/8":[(2,3),(3,2)],"7/8":[(2,2,3),(3,2,2),(2,3,2)],"8/8":[(3,3,2),(3,2,3),(2,3,3)],"10/8":[(3,3,2,2),(2,2,3,3),(3,2,3,2),(2,3,2,3),(3,2,2,3)],"11/8":[(2,2,3,2,2),(3,2,3,2,1+0),(3,3,3,2),(2,2,2,2,3),(3,2,2,2,2)]}
GROUPS["11/8"]=[(2,2,3,2,2),(3,3,3,2),(2,2,2,2,3),(3,2,2,2,2)]
REG={"2/4":2,"3/4":3,"4/4":4,"2/2":4,"3/2":6,"6/4":6,"5/4":5,"7/4":7}
def beats_of(sig,rng=None,groups=None):
    """Duraciones de los pulsos de un compás, en negras."""
    if sig in REG: return [1.]*REG[sig]
    if sig=="3/8": return [.5]*3
    if sig in ("6/8","9/8","12/8"): return [1.5]*(int(sig.split("/")[0])//3)
    g=groups or GROUPS[sig][rng.integers(len(GROUPS[sig]))]
    return [x*.5 for x in g]
TEMPO={"2/4":(52,168),"3/4":(60,225),"4/4":(50,190),"2/2":(140,290),"3/8":(95,270),"6/8":(42,150),"9/8":(42,140),"12/8":(40,130),"6/4":(95,240),"3/2":(95,240),"5/4":(70,210),"7/4":(80,220)}
IRR=(130,430)   # corcheas por minuto
class Bank:
    def __init__(s,split):
        P=pickle.load(open("pieces.pkl","rb")); s.by=collections.defaultdict(list); s.multi=[]
        for p in P:
            if p["split"]!=split: continue
            sg={f"{b[1]}/{b[2]}" for b in p["bars"]}
            if len(sg)==1:
                k=next(iter(sg))
                if k in ("5/8","7/8","5/4"): continue
                s.by[k].append(p)
            elif not sg&{"5/8","7/8"}: s.multi.append(p)
WEIGHT={"2/4":.17,"3/4":.19,"4/4":.2,"2/2":.07,"3/8":.06,"6/8":.14,"9/8":.07,"12/8":.04,"6/4":.03,"3/2":.03}
MAJ=np.array([0,2,4,5,7,9,11])
def to_c(N):
    h=np.bincount(N[:,2].astype(int)%12,weights=N[:,1],minlength=12)
    best=max(range(12),key=lambda k:h[(MAJ+k)%12].sum()+.3*h[k]+.2*h[(k+7)%12])
    s=(-best+6)%12-6; M=N.copy(); M[:,2]+=s; return M
def cut(p,first,n):
    """n compases desde first: notas relativas al inicio y compases."""
    b=p["bars"][first:first+n]; s=b[0][0]; e=b[-1][0]+b[-1][1]*4/b[-1][2]
    N=p["notes"]; X=N[(N[:,0]>=s-1e-6)&(N[:,0]<e-1e-6)].copy(); X[:,0]-=s; X[:,1]=np.minimum(X[:,1],e-s-X[:,0])
    return X,e-s
CELL2=[(2,),(1,1),(1,.5,.5),(.5,.5,1),(1.5,.5),(.5,.5,.5,.5),(1,1),(2,),(-1,1),(-2,)]
CELL3=[(3,),(2,1),(1,1,1),(1,2),(1,.5,.5,1),(1,1,.5,.5),(1.5,.5,1),(1,1,1),(2,1),(-1,1,1),(.5,.5,1,1)]
def synth_bars(sig,nb,rng):
    """Melodía inventada: un patrón rítmico que se repite con variaciones."""
    bl=beats_of(sig,rng); tmpl=[]
    per=int(rng.choice([1,2,2,4])); unit=.25 if sig=="3/8" else .5
    def cell(b,strong):
        k=round(b/unit); c=CELL3 if k==3 else CELL2
        c=c[rng.integers(len(c))]
        if strong and rng.random()<.6 and c[0]<0: c=c=(k,)
        return [x*unit for x in c]
    for _ in range(per): tmpl.append([cell(b,i==0) for i,b in enumerate(bl)])
    notes=[]; t=0.; deg=int(rng.integers(0,8)); base=60+int(rng.integers(-5,10)); longdown=rng.random()<.5
    for b in range(nb):
        tb=tmpl[b%per]
        if rng.random()<.2: tb=[cell(x,i==0) for i,x in enumerate(bl)]
        for i,c in enumerate(tb):
            if longdown and i==0 and rng.random()<.4: c=[bl[0]]
            for d in c:
                if d>0:
                    deg+=int(rng.choice([-3,-2,-1,-1,0,1,1,2,3])); deg=max(-4,min(12,deg))
                    if i==0 and rng.random()<.5: deg=round(deg/2)*2
                    notes.append((t,d,base+12*(deg//7)+MAJ[deg%7],0))
                t+=abs(d)
    return np.array(notes or [(0,1,60,0)],float),bl,t
def irregular(sig,nb,bank,rng):
    """Compases irregulares hechos con trozos de compases de verdad de la misma corchea."""
    if sig in ("5/4","7/4"):
        parts={"5/4":[("3/4","2/4"),("2/4","3/4")],"7/4":[("4/4","3/4"),("3/4","4/4"),("3/4","2/4","2/4")]}[sig]
        plan=parts[rng.integers(len(parts))]; bl=beats_of(sig)
    else:
        bl=beats_of(sig,rng); plan=["3/8" if b==1.5 else "q" for b in bl]
    pool={}; out=[]; t=0.
    for k in set(plan):
        src="2/4" if k=="q" else ("6/8" if k=="3/8" and rng.random()<.6 else k)
        p=bank.by[src][rng.integers(len(bank.by[src]))]; pool[k]=(to_c(p["notes"]),p,src)
    idx=collections.Counter(); last=67
    for b in range(nb):
        for k in plan:
            N,p,src=pool[k]; s0=p["bars"][0][0]
            L={"q":1.,"3/8":1.5,"2/4":2.,"3/4":3.,"4/4":4.}[k]; total=p["bars"][-1][0]-s0
            a=s0+(idx[k]*L)%max(L,total); idx[k]+=1
            X=N[(N[:,0]>=a-1e-6)&(N[:,0]<a+L-1e-6)].copy()
            if len(X):
                X[:,0]+=t-a; X[:,1]=np.minimum(X[:,1],t+L-X[:,0]); X[:,2]+=12*round((last-X[:,2].mean())/12); last=.7*last+.3*67; out.append(X)
            t+=L
    return np.concatenate(out) if out else np.array([(0,1,60,0)],float),bl,t
CH=[(0,4,7),(5,9,0),(7,11,2),(9,0,4),(2,5,9),(4,7,11)]
def accompany(N,bars,rng):
    """Acompañamiento según el compás: bajo en la parte fuerte y acordes en las demás, arpegios, marcha…"""
    M=to_c(N); sh=N[0,2]-M[0,2]; st=rng.choice(["oompah","oompah","beats","arp","long","down","march","pulse","bassline"]); out=[]
    hold=int(rng.choice([1,1,1,2,2,4])); chord=CH[0]; bass=int(rng.choice([36,40,43,48])); mid=bass+int(rng.choice([12,15,19])); lb=.0
    stac=rng.random()<.5; skip=rng.choice([0,0,.08])
    for i,(s,bl) in enumerate(bars):
        L=sum(bl)
        if i%hold==0:
            X=M[(M[:,0]>=s-1e-6)&(M[:,0]<s+L*hold-1e-6)]; h=np.zeros(12)
            for x in X: h[int(x[2])%12]+=x[1]
            sc=[h[list(c)].sum()+(.2 if j in (0,2) else 0)+.3*rng.random() for j,c in enumerate(CH)]; chord=CH[int(np.argmax(sc))]
        root=bass+chord[0]%12+sh; tri=[mid+(c)%12+sh for c in chord]; fifth=bass+(chord[2])%12+sh
        if rng.random()<skip: continue
        t=s
        for j,b in enumerate(bl):
            f=.5 if stac else .95
            if st=="oompah":
                if j==0 or (len(bl) in (4,) and j==2): out.append((t,b*f,root if j==0 else fifth,1))
                else: out+= [(t,b*f,c,2) for c in tri]
            elif st=="beats": out+= [(t,b*f,c,2) for c in tri]+([(t,b,root,1)] if j==0 else [])
            elif st=="arp":
                n=max(2,round(b/.5)) if b!=.5 else 2; 
                for q in range(n): out.append((t+q*b/n,b/n,([root]+tri+tri[::-1])[(q+(0 if j==0 else 1+j))%7] if not (j==0 and q==0) else root,1))
            elif st=="long":
                if j==0: out+= [(t,L,c,2) for c in tri]+[(t,L,root,1)]
            elif st=="down":
                if j==0: out.append((t,min(L,b*2),root,1))
            elif st=="march":
                out.append((t,b/2,root if j%2==0 else fifth,1)); u=b/2 if b!=1.5 else 1.; out+= [(t+u,b-u,c,2) for c in tri]
            elif st=="pulse":
                n=3 if b==1.5 else 2
                for q in range(n): out+= [(t+q*b/n,b/n*f,c,2) for c in tri[:2]]
            elif st=="bassline": out.append((t,b*.9,[root,tri[1]-12,fifth,root][j%4],1))
            t+=b
    return np.array(out,float) if out else np.zeros((0,4))
def drums(bars,rng):
    out=[]; hat=rng.choice([0,1,2]); kick2=rng.random()<.5; var=rng.choice([0,.1,.25])
    for s,bl in bars:
        t=s
        for j,b in enumerate(bl):
            if j==0 or (kick2 and j==2 and len(bl)==4): out.append((t,0,1.))
            elif rng.random()>var: out.append((t,1,.8))
            if rng.random()<var: out.append((t+b/2,int(rng.integers(0,2)),.5))
            if hat:
                n=(3 if b==1.5 else 2) if hat==2 else 1
                out+= [(t+q*b/n,2,.5) for q in range(n)]
            t+=b
    return out
def pick_len(rng): return int(rng.integers(10,60))
def content(bank,rng):
    """→ notas (negras), compases [(inicio, pulsos, sig)]"""
    u=rng.random()
    def const(sig,nb):
        if sig=="12/8" and (rng.random()<.9 or not bank.by["12/8"]):
            N,bars,_=const("6/8",nb*2); m=[(bars[i][0],[1.5]*4,"12/8") for i in range(0,len(bars)-1,2)]
            return N[N[:,0]<m[-1][0]+6],m,True
        ps=bank.by[sig]; p=ps[rng.integers(len(ps))]; nbp=len(p["bars"]); a=int(rng.integers(0,max(1,nbp-12))) if rng.random()<.5 else 0
        s=p["bars"][a][0]; b=p["bars"][a:a+nb]; e=b[-1][0]+sum(beats_of(sig))
        pre=0 if a else sum(beats_of(sig)); N=p["notes"]; X=N[(N[:,0]>=s-pre-1e-6)&(N[:,0]<e-1e-6)].copy(); X[:,0]-=s
        return X,[(x[0]-s,beats_of(sig),sig) for x in b],len(set(X[:,3]))<2
    def irr(sig,nb):
        N,bl,tot=(irregular(sig,nb,bank,rng) if rng.random()<.6 else synth_bars(sig,nb,rng)); L=sum(bl)
        return N,[(i*L,bl,sig) for i in range(nb)],True
    def any_(nb,new=False):
        if new or rng.random()<.25:
            sig=SIGS[10+rng.integers(7)]; return irr(sig,nb)
        k=list(WEIGHT); sig=k[rng.choice(len(k),p=np.array([WEIGHT[x] for x in k])/sum(WEIGHT.values()))]
        return const(sig,nb)
    if u<.52:
        k=list(WEIGHT); w=np.array([WEIGHT[x] for x in k]); sig=k[rng.choice(len(k),p=w/w.sum())]
        N,b,mono=const(sig,90)
        n=len(b); L=sum(b[0][1])
        # repetir lo corto
        if len(N) and n*L<60 and rng.random()<.9:
            Z=[N[N[:,0]>=-1e-6]]; B=list(b); 
            for r in range(1,3): Z.append(N[N[:,0]>=-1e-6]+[r*n*L,0,0,0]); B+=[(x[0]+r*n*L,x[1],x[2]) for x in b]
            pre=N[N[:,0]<0]; N=np.concatenate([pre]+Z); b=B
    elif u<.6:   # patrón inventado en compás corriente
        k=list(WEIGHT); sig=k[rng.integers(len(k))]; N,bl,tot=synth_bars(sig,60,rng); L=sum(bl); b=[(i*L,bl,sig) for i in range(60)]; mono=True
    elif u<.8:
        N,b,mono=any_(60,True)
    elif u<.83 and bank.multi:
        p=bank.multi[rng.integers(len(bank.multi))]; s=p["bars"][0][0]; N=p["notes"].copy(); N[:,0]-=s; b=[(x[0]-s,beats_of(f"{x[1]}/{x[2]}"),f"{x[1]}/{x[2]}") for x in p["bars"] if f"{x[1]}/{x[2]}" in SIGS]; mono=len(set(N[:,3]))<2
    elif u<.93:  # cambios de compás: secciones pegadas
        N=[];b=[];t=0.;mono=True; same=rng.random()<.5; a=None
        for _ in range(int(rng.integers(2,5))):
            nb=int(rng.choice([1,2,4,4,8,8,12,16])) ; X,B,m=any_(max(nb,1)); X=to_c(X); X=X[X[:,0]>=-1e-6]; B=B[:nb]; L=B[-1][0]+sum(B[-1][1]); X=X[X[:,0]<L-1e-6]
            X[:,0]+=t; N.append(X); b+=[(x[0]+t,x[1],x[2]) for x in B]; t+=L; mono&=m
        N=np.concatenate(N)
    else:        # amalgama: dos compases que se alternan (6/8 + 3/4, 3/4 + 2/4…)
        A,B=[("6/8","3/4"),("6/8","3/4"),("3/4","2/4"),("2/4","3/4"),("4/4","3/4"),("3/8","2/4"),("6/8","2/4"),("4/4","2/4")][rng.integers(8)]
        N=[];b=[];t=0.; XA,bla,_=synth_bars(A,30,rng) if rng.random()<.4 else (*const(A,30)[:2],0); XB,blb,_=synth_bars(B,30,rng) if rng.random()<.4 else (*const(B,30)[:2],0)
        XA,XB=to_c(XA),to_c(XB); La,Lb=sum(beats_of(A)),sum(beats_of(B)); na=max(1,int(XA[:,0].max()//La)); nb_=max(1,int(XB[:,0].max()//Lb))
        for i in range(28):
            for X,L,s,n in ((XA,La,A,na),(XB,Lb,B,nb_)):
                j=(i%n)*L; Y=X[(X[:,0]>=j-1e-6)&(X[:,0]<j+L-1e-6)].copy(); Y[:,0]+=t-j; N.append(Y); b.append((t,beats_of(s),s)); t+=L
        N=np.concatenate(N); mono=True
    if len(N)==0: return content(bank,rng)
    N=N[np.argsort(N[:,0],kind="stable")]
    return N,b,mono
def choose_spq(N,b,rng):
    """Tempo verosímil: dentro de lo propio del compás y con las notas por segundo que se tocan de verdad."""
    sig=b[0][2]; bl=b[0][1][0]; q=np.unique(np.round(N[:,0],2)); rate=len(q)/max(1.,q[-1]-q[0])   # ataques por negra
    c=[]
    for _ in range(12):
        if sig in TEMPO: lo,hi=TEMPO[sig]; c.append(60/np.exp(rng.uniform(np.log(lo),np.log(hi)))/bl)
        else: c.append(60/np.exp(rng.uniform(np.log(IRR[0]),np.log(IRR[1])))*2)
    c=np.array(c); w=np.exp(-.5*(np.log(rate/c/3.1)/.38)**2)+1e-6; s=float(rng.choice(c,p=w/w.sum()))
    return float(np.clip(s,.26,1.1)) if len({x[2] for x in b})>1 else s
def render(N,b,mono,rng,T=1536,aug=True):
    """Interpretación + defectos → (tramas, objetivos)"""
    # pulso base en negras por minuto, según el primer compás (la corchea se mantiene en los cambios)
    spq=choose_spq(N,b,rng)
    layers=[N]
    if mono and rng.random()<.6:
        ac=accompany(N[N[:,0]>=-1e-6] if (N[:,0]>=-1e-6).any() else N,[(x[0],x[1]) for x in b],rng)
        if rng.random()<.1: layers=[ac] if len(ac)>20 else layers
        else: layers.append(ac)
    elif mono and rng.random()<.1: layers.append(N+[0,0,-12,1])
    elif not mono and rng.random()<.3:
        keep=set(rng.choice(int(N[:,3].max())+1,size=int(rng.integers(1,int(N[:,3].max())+2)),replace=False)); K=N[[x in keep for x in N[:,3]]]; layers=[K if len(K)>16 else N]
    X=np.concatenate([l for l in layers if len(l)])
    D=drums([(x[0],x[1]) for x in b],rng) if rng.random()<.22 else []
    beats=[];down=[];kt=[];sg=[]
    for s,bl_,sig_ in b:
        t=s
        for j,q in enumerate(bl_):
            beats.append(t); down.append(j==0); kt.append(int(q==1.5)); sg.append(SIGS.index(sig_)); t+=q
    beats=np.array(beats+[t]); 
    # ventana de la obra
    tot=beats[-1]*spq; span=T/FPS
    first=min(X[:,0].min(),beats[0])
    if tot>span*1.1 and rng.random()<.6: 
        off=rng.uniform(0,tot-span)/spq
        X=X[(X[:,0]>=off)&(X[:,0]<off+span/spq*1.4)]; D=[d for d in D if d[0]>=off]
        if len(X)<12: return None
    else: off=first-rng.uniform(0,1.5)/spq
    # rubato: paseo aleatorio suave del tempo
    grid=np.arange(min(off,first)-2,beats[-1]+4,.5); r=np.cumsum(rng.normal(0,1,len(grid))); r-=np.linspace(0,r[-1],len(r)); k=np.ones(8)/8; r=np.convolve(r,k,"same")
    amt=rng.choice([0,.008,.02,.035]); lr=np.clip(r*amt/max(1e-6,np.std(np.diff(r))*8+1e-6)*.25,-.18,.18)
    sec=np.concatenate([[0],np.cumsum(np.exp(lr[:-1])*.5*spq)]); q2s=lambda q: np.interp(q,grid,sec)
    s0=q2s(off)
    sw=rng.uniform(.04,.13) if rng.random()<.07 and not any(kt) else 0
    on=X[:,0]+ (np.abs((X[:,0]%1)-.5)<.01)*sw
    st=q2s(on)-s0; en=q2s(X[:,0]+X[:,1])-s0; p=X[:,2].copy()
    tr=int(rng.integers(-6,7)); p+=tr
    beat_acc=rng.uniform(-.1,.5); 
    ph={round(x,3) for x,d in zip(beats[:-1],down) if d}
    vel=np.clip(rng.normal(.6,.12,len(X))+ np.array([beat_acc*.4 if round(x,3) in ph else 0 for x in X[:,0]]),.15,1)
    if len(layers)>1: vel*=np.where(X[:,3]>0,rng.uniform(.5,1.1),1)
    jit=rng.choice([.004,.01,.018]); st=st+rng.normal(0,jit,len(st)); en=st+(en-st)*np.where(rng.random(len(st))<.3,rng.uniform(.4,.9,len(st)),rng.uniform(.85,1.1,len(st)))
    keep=rng.random(len(st))>rng.choice([0,.04,.1,.18])
    # nota repetida que el motor une a la anterior
    st,en,p,vel=st[keep],en[keep],p[keep],vel[keep]
    if len(st)<10: return None
    n=len(st); g=rng.random(n)<rng.choice([0,.03,.08]); h=rng.random(n)<rng.choice([0,.02,.05])
    z=int(rng.poisson(len(st)*rng.choice([0,.02,.05]))); rt=rng.uniform(st.min(),st.max(),z)
    st,en,p,vel=[np.concatenate(q) for q in ((st,st[g],(st+(en-st)*.5)[h],rt),(en,en[g],en[h],rt+rng.uniform(.06,.4,z)),(p,p[g]+rng.choice([12,12,19,-12],g.sum()),p[h],rng.integers(40,90,z)),(vel,vel[g]*.5,vel[h]*.6,np.full(z,.35)))]
    ok=(st>=0)&(st<span); st,en,p,vel=st[ok],np.minimum(en[ok],span),np.clip(p[ok],21,108),vel[ok]
    if len(st)<10: return None
    dr=[(float(q2s(t)-s0+rng.normal(0,.008)),zn,v) for t,zn,v in D]; dr=[d for d in dr if 0<=d[0]<span]
    F=mf.features(st,en,p,vel,dr,span)[:T]
    bt=(q2s(beats)-s0)*FPS
    B=np.zeros(T,np.float32); W=np.zeros(T,np.float32); K=np.full(T,-1,np.int64); S=np.full(T,-1,np.int64)
    for i in range(len(beats)-1):
        a,e=bt[i],bt[i+1]; f=int(round(a))
        lo,hi=max(0,int(round(a))),min(T,int(round(e)))
        if hi>lo: K[lo:hi]=kt[i]; S[lo:hi]=sg[i]
        for d,v in ((0,1),(-1,.4),(1,.4)):
            if 0<=f+d<T:
                B[f+d]=max(B[f+d],v)
                if down[i]: W[f+d]=max(W[f+d],v)
    valid=np.zeros(T,np.float32); lo,hi=int(max(0,min(bt[0],st.min()*FPS if off<0 or True else 0))),int(min(T,max(0,bt[-1]))); valid[max(0,lo):hi]=1
    return F,B,W,K,S,valid
def sample(bank,rng,T=1536):
    while True:
        try: r=render(*content(bank,rng),rng,T)
        except (IndexError,ValueError): r=None
        if r is not None: return r
if __name__=="__main__":
    import time; bk=Bank("val"); rng=np.random.default_rng(0); t=time.time(); c=collections.Counter(); f=0
    for i in range(300):
        try: r=render(*content(bk,rng),rng)
        except Exception as e: f+=1; c[repr(e)[:60]]+=1; continue
        if r is None: f+=1; continue
        v=r[4][r[4]>=0]; 
        if len(v): c[SIGS[collections.Counter(v).most_common(1)[0][0]]]+=1
    print((time.time()-t)/300,f,c, r[0].shape if r else 0)

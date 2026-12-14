"""Canciones con base rítmica (pop, rock, electrónica, balada…) y banda/orquesta con acompañamiento: síntesis + transcripción de verdad.
python mkpop.py carpeta desde hasta procesos"""
import os,sys; os.environ["OMP_NUM_THREADS"]="1"
import re,pickle,subprocess,numpy as np,mido
import gen; from gen import Bank,accompany,beats_of
exec([l for l in open("mkaudio.py").read().split("\n") if l.startswith("SF=")][0])
K,SN,HH,OH,CR,RD,T1,T2,T3,CL,TB=36,38,42,46,49,51,48,45,41,39,54
SIG=[("4/4",.60),("12/8",.05),("6/8",.07),("3/4",.08),("2/4",.04),("2/2",.03),("7/8",.03),("5/4",.03),("7/4",.02),("5/8",.01),("9/8",.02),("3/8",.02)]
PROG=[[0,5,3,4,7],[0,5,7,3,8],[0,9,5,7],[9,2,4,7],[0,10,5,7],[0,3,5,0],[0,8,10,5],[0,7,9,5]]; MAJ=[0,2,4,5,7,9,11]
def pop(rng):
    k=[s for s,_ in SIG]; w=np.array([x for _,x in SIG]); sig=str(rng.choice(k,p=w/w.sum())); bl=[float(x) for x in beats_of(sig,rng)]; L=sum(bl); st=round(L*4)     # semicorcheas
    tern=bl[0]==1.5; bpm={"4/4":(66,178),"2/2":(90,130),"12/8":(50,90),"6/8":(50,110),"3/4":(80,200),"2/4":(80,150),"9/8":(55,95),"3/8":(45,75)}.get(sig,(90,170))
    b=np.exp(rng.uniform(*np.log(bpm)))
    spq=60/b/(1.5 if tern else 2 if sig=="2/2" else 3*.5 if sig=="3/8" else 1)
    if sig=="3/8": spq=60/b/1.5
    key=int(rng.integers(0,12)); N=[];D=[];bars=[]; t=0.; swing=rng.uniform(.06,.16) if rng.random()<.1 and not tern else 0
    beats=np.cumsum([0]+bl[:-1]); bs={int(round(x*4)) for x in beats}
    def grid(p,must=(),ban=()): return [i for i in range(st) if i in must or (i not in ban and rng.random()<(p[0] if i in bs else p[1] if i%2==0 else p[2]))]
    P={"g":int(rng.choice([24,25,26,27,28,29,30,30,0,4,81])),"b":int(rng.choice([32,33,34,38,39])),"p":int(rng.choice([48,50,89,90,16,18,0])),"v":int(rng.choice([52,53,54,65,73,80,81,85,56,11])),"r":int(rng.choice([0,11,46,81,87,24,9]))}
    nsec=int(rng.integers(2,5)); style=rng.choice(["rock","pop","electro","balada","punk","half","latino"],p=[.25,.25,.15,.12,.1,.08,.05])
    for s in range(nsec):
        nb=int(rng.choice([4,8,8,16]))*(2 if L<=2 else 1); pr=[int(x) for x in PROG[rng.integers(len(PROG))]]; per=int(rng.choice([1,1,1,2])) ; drum=rng.random()<.85; kick=grid((.35,.3,.06),(0,)); back=[int(round(x*4)) for j,x in enumerate(beats) if j%2==1] if len(bl)%2==0 else [int(round(x*4)) for j,x in enumerate(beats) if j>0 and rng.random()<.8]
        if style=="half" and len(bl)==4: back=[int(beats[2]*4)]
        if style=="electro": kick=sorted(bs)
        if style=="punk" and not tern: back=[i for i in range(st) if i%4==2]; kick=sorted(bs)
        hs=int(rng.choice([1,2,2,2,4])) if not tern else 2; hat=[i for i in range(st) if i%hs==0]; hat=[i for i in range(2,st,4)] if style=="electro" and rng.random()<.6 else hat; hi=int(rng.choice([HH,HH,OH,RD]))
        gp=grid((.7,.45,.12),(0,)) if rng.random()<.7 else list(range(0,st,2)); gl=rng.uniform(.4,1); bp=kick if rng.random()<.3 else list(range(0,st,2)) if rng.random()<.5 else grid((.7,.3,.1),(0,)); lay={x:rng.random()<q for x,q in(("g",.85),("b",.9),("p",.5),("v",.7),("r",.35))}
        if not any(lay.values()): lay["g"]=lay["b"]=True
        push=2 if rng.random()<.15 else 0; motif=[]
        for _ in range(2):      # motivo vocal de dos compases
            on=grid((.5,.45,.12),(0,) if rng.random()<.4 else ()); z=int(rng.integers(0,5)); m=[]
            for i in on: z=int(np.clip(z+rng.integers(-2,3),-3,9)); m.append((i,z))
            motif.append(m)
        rest=rng.random()<.5; rf=[int(x) for x in rng.integers(0,6,8)]
        for i in range(nb):
            bars.append((t,bl,sig)); r=pr[(i//per)%len(pr)]; pc=(key+r)%12; minor=r in(2,4,9); tri=[0,3 if minor else 4,7]
            h=lambda q,d,p,v,c: N.append((max(0,t+q/4+(swing if q%2==0 and q%4==2 else 0)-(push/4 if q==0 and i>0 and push else 0)),d,p,v,c))
            if lay["b"]:
                for j,q in enumerate(bp): nx=(bp+[st])[j+1]; h(q,(nx-q)/4*rng.uniform(.6,.95),28+(pc+8)%12+(7 if rng.random()<.06 else 0),88+(8 if q==0 else 0),1)
            if lay["g"]:
                pw=P["g"] in(29,30)
                for j,q in enumerate(gp):
                    nx=(gp+[st])[j+1]
                    for x in ([0,7,12] if pw else tri+[12]): h(q,(nx-q)/4*gl,(40 if pw else 48)+pc%12+x,78+(8 if q in bs else 0),0)
            if lay["p"]:
                for x in tri: h(0,L*.98,60+(pc+x)%12,62,2)
            if lay["r"]:
                for j in range(0,st,2): h(j,.45,60+pc+([0,tri[1],7,12,7,tri[1]][rf[(j//2)%len(rf)]]),66,4)
            if lay["v"] and not(rest and i%4==3):
                m=motif[i%2]
                for j,(q,z) in enumerate(m): nx=(m+[(st,0)])[j+1][0]; h(q,(nx-q)/4*rng.uniform(.7,1),60+key%12+MAJ[z%7]+12*(z//7),92,3)
            if drum:
                d=lambda q,p,v: D.append((t+q/4+(swing if q%4==2 else 0),p,v)); fill=i%4==3 and rng.random()<.5
                if i==0: d(0,CR,100)
                for q in hat:
                    if not(fill and q>=st-4): d(q,hi,70 if q in bs else 52)
                for q in kick: d(q,K,105)
                for q in back:
                    if not(fill and q>=st-4): d(q,SN if style!="electro" else int(rng.choice([SN,CL])),104)
                if fill:
                    for q in range(max(0,st-4),st,1 if rng.random()<.5 else 2): d(q,int(rng.choice([SN,T1,T2,T3])),96)
                if rng.random()<.1: d(int(rng.integers(st)),SN,40)
            t+=L
    return np.array(N,float),D,bars,sig,spq,[P["g"],P["b"],P["p"],P["v"],P["r"]]
def banda(bank,rng):
    """Obra del corpus tocada por una banda u orquesta: melodía doblada, acompañamiento según el compás y percusión de marcha."""
    for _ in range(50):
        N,b,mono=gen.content(bank,rng)
        if len(N)>20 and b[-1][0]>16: break
    spq=gen.choose_spq(N,b,rng); T=b[-1][0]*spq
    if T>50 and rng.random()<.6: o=b[int(rng.integers(0,max(1,int(len(b)*.5))))][0]; N=N[N[:,0]>=o-1e-6]; N[:,0]-=o; b=[(x[0]-o,x[1],x[2]) for x in b if x[0]>=o-1e-6]
    R=[(x[0],x[1],int(x[2]),88,0) for x in N]
    for oc,c in((12,3),(-12,2)):
        if rng.random()<.55: R+=[(x[0],x[1],int(x[2])+oc,74,c) for x in N]
    ac=accompany(N,[(x[0],x[1]) for x in b],rng)
    if len(ac): R+=[(x[0],x[1],int(x[2]),72,1 if x[3]<2 else 4) for x in ac]
    D=[]
    if rng.random()<.6:
        for s,bl,_ in b:
            u=s
            for j,q in enumerate(bl):
                D.append((u,35 if j==0 or (len(bl)==4 and j==2) else SN,96 if j==0 else 70))
                if j==0 and rng.random()<.5: D.append((u,CR if rng.random()<.2 else 57,60))
                if rng.random()<.25: D.append((u+q/2,SN,55))
                u+=q
    return np.array(R,float),D,b,b[0][2],spq,[int(rng.choice([56,40,71,73,48,61])),int(rng.choice([58,32,43,70])),int(rng.choice([57,60,42,66])),int(rng.choice([73,72,40,48])),int(rng.choice([60,61,48,21,24]))]
def vals(bank,rng):
    """Vals de orquesta (a uno, con rubato) o marcha/pasodoble: bajo en la parte y acordes detrás, melodía de frases largas doblada."""
    w=rng.random()<.62; sig="3/4" if w else str(rng.choice(["2/4","2/2","6/8","4/4"])); bl=[float(x) for x in beats_of(sig,rng)]; L=sum(bl); nb=90; bars=[(i*L,bl,sig) for i in range(nb)]
    bpm=rng.uniform(130,215) if w else {"2/4":rng.uniform(95,135),"2/2":rng.uniform(190,260),"6/8":rng.uniform(95,125),"4/4":rng.uniform(95,130)}[sig]; spq=60/bpm/(1.5 if sig=="6/8" else 1)
    ps=bank.by[sig]; key=int(rng.integers(0,12)); mel=[]; R=[]; D=[]
    if rng.random()<.55 and ps:
        p=ps[rng.integers(len(ps))]; s=p["bars"][0][0]; X=p["notes"].copy(); X=X[X[:,3]==X[:,3].min()]; X[:,0]-=s; tot=len(p["bars"])*L; X=X[(X[:,0]>=-1e-6)&(X[:,0]<tot)]
        for k in range(int(np.ceil(nb*L/tot))): mel+=[(x[0]+k*tot,x[1],int(x[2])) for x in X]
        key=0
    else:
        z=int(rng.integers(0,7)); rit=[[ [(0,L)],[(0,bl[0]*2),(bl[0]*2,L-bl[0]*2)],[(0,bl[0]),(bl[0],L-bl[0])],[(sum(bl[:j]),q) for j,q in enumerate(bl)],[(j*.5,.5) for j in range(int(L*2))]][k] for k in rng.integers(0,5,8)]
        for i in range(nb):
            if i%8==7 and rng.random()<.5: continue
            for q,d in rit[i%8]:
                if rng.random()<.1: continue
                z=int(np.clip(z+rng.integers(-2,3),-2,10)); mel.append((i*L+q,d,60+key+MAJ[z%7]+12*(z//7)))
    for o,c in((0,0),(12,3),(-12,2)):
        if o==0 or rng.random()<.5: R+=[(a,d*rng.uniform(.85,1),n+o,90 if o==0 else 74,c) for a,d,n in mel]
    pr=[int(x) for x in PROG[rng.integers(len(PROG))]]; h=int(rng.choice([1,2,2,4])); pau=rng.random()<.3; vs=int(rng.integers(58,84))
    for i in range(nb):
        rr=pr[(i//h)%len(pr)]; pc=(key+rr)%12; tri=[0,3 if rr in(2,4,9) else 4,7]; t=i*L
        for j,q in enumerate(bl):
            main=j==0 or(len(bl)==4 and j==2)
            if sig in("2/4","2/2") or sig=="6/8":
                R.append((t,q*.45,36+(pc+(7 if j%2 and rng.random()<.5 else 0))%12,88,1)); R+=[(t+q*(.5 if sig!="6/8" else 2/3),q*.3,55+(pc+x)%12,vs,4) for x in tri]
            elif main: R.append((t,q*.8,36+(pc+(7 if i%2 and h>1 else 0))%12,92,1))
            elif not(pau and i%8==7): R+=[(t,q*.5,55+(pc+x)%12,vs,4) for x in tri]
            t+=q
        if rng.random()<.0: pass
    if rng.random()<.5:
        for i in range(nb):
            t=i*L; D.append((t,35,88))
            for j,q in enumerate(bl):
                if j and rng.random()<.6: D.append((t,SN if rng.random()<.5 else 81,55))
                t+=q
            if i%8==0 and rng.random()<.4: D.append((i*L,CR,84))
    return np.array(R,float),D,bars,sig,spq,[int(rng.choice([48,40,73,56,71])),int(rng.choice([43,58,32])),int(rng.choice([42,60,48])),int(rng.choice([73,72,40,48])),int(rng.choice([48,60,45,41]))]
def job(i):
    f=f"{OUT}/p_{i}.pkl"
    if os.path.exists(f): return
    try: make(i,f)
    except Exception as e: print(i,repr(e)[:200],flush=True)
def make(i,f):
    from partituras.core import transcribe as tr, drums as dr
    rng=np.random.default_rng([i,4242]); N,D,b,sig,spq,prog=(lambda u: pop(rng) if u<.48 else banda(BK,rng) if u<.72 else vals(BK,rng))(rng.random()); t0=rng.uniform(.1,.6)-min(0,N[:,0].min())*spq; end=min(45,(b[-1][0]+sum(b[-1][1]))*spq+t0)
    k=rng.choice([0,0,.01,.03,.05]); ph=rng.uniform(0,6); T=lambda q: t0+spq*(q+k*8/(2*np.pi)*(np.sin(2*np.pi*q/16+ph)-np.sin(ph))); ev=[]; jit=rng.choice([.002,.006,.012])
    for s,d,p,v,c in N:
        a=T(s)
        if a<end: e=T(s+d)-.015; a=max(0,a+rng.normal(0,jit)); ev+=[(a,1,int(np.clip(p,24,105)),int(np.clip(v+rng.normal(0,6),25,125)),int(c)),(max(a+.04,e),0,int(np.clip(p,24,105)),0,int(c))]
    for s,p,v in D:
        a=T(s)
        if a<end: a=max(0,a+rng.normal(0,jit)); ev+=[(a,1,p,int(np.clip(v+rng.normal(0,6),20,125)),9),(a+.1,0,p,0,9)]
    ev.sort(key=lambda e:(e[0],e[1])); mid=mido.MidiFile(ticks_per_beat=480); Z=mido.MidiTrack(); mid.tracks.append(Z); last=0
    for c,p in enumerate(prog): Z.append(mido.Message("program_change",channel=c,program=p)); Z.append(mido.Message("control_change",channel=c,control=7,value=int(rng.integers(62,112)))); 
    Z.append(mido.Message("control_change",channel=9,control=7,value=int(rng.integers(60,118))))
    for a,on,p,v,c in ev: tk=int(round(a*960)); Z.append(mido.Message("note_on" if on else "note_off",note=p,velocity=v,channel=c,time=max(0,tk-last))); last=max(last,tk)
    m=f[:-4]+".mid"; w=f[:-4]+".wav"; mid.save(m); subprocess.run(["fluidsynth","-ni","-q","-F",w,"-r","22050","-g","0.45",SF,m],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); os.remove(m)
    a,dur=tr.load_audio(w); os.remove(w); a=a/max(1e-6,np.abs(a).max())
    if rng.random()<.5: g=rng.uniform(1.5,5); a=np.tanh(a*g)/np.tanh(g)          # mezcla comprimida
    if rng.random()<.4: a=a+rng.normal(0,rng.uniform(.001,.012),len(a))
    a=a.astype(np.float32); P=[n for n in tr.decode_notes(tr.run_model(a),onset_thresh=.5,frame_thresh=.3,min_note_ms=120) if n.attack>=.2]; Hh=dr.transcribe_drums(a)
    pickle.dump({"sig":sig,"change":None,"notes":[(n.start,n.end,n.pitch,n.velocity,n.attack) for n in P],"hits":[(h.time,h.strength,str(h)) for h in Hh],"dur":dur,"real_drums":len(D)>0,"bars":[(float(T(x[0])),[float(T(x[0]+sum(x[1][:j]))) for j in range(len(x[1]))],x[1],x[2]) for x in b if T(x[0])<end],"mono":False,"acc":True},open(f,"wb"))
if __name__=="__main__":
    OUT=sys.argv[1]; os.makedirs(OUT,exist_ok=True); BK=Bank("train"); import multiprocessing as mp
    with mp.get_context("fork").Pool(int(sys.argv[4])) as p: list(p.imap_unordered(job,range(int(sys.argv[2]),int(sys.argv[3]))))

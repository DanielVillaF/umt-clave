"""Obras apartadas (nunca entrenadas) → MIDI → audio (FluidSynth) → notas con el motor estándar de la app."""
import sys, os, pickle, subprocess, numpy as np, mido, collections
sys.path.insert(0,"/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src")
import gen
from gen import Bank, beats_of, SIGS, TEMPO, IRR, accompany, synth_bars, irregular, drums
import multiprocessing as mp
MODE=sys.argv[1]; OUT=sys.argv[2]; os.makedirs(OUT,exist_ok=True)
SF="/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src/partituras/ui/sounds/GeneralUserGS.sf3"
def build(sig,i,bank,change=None):
    rng=np.random.default_rng([i,SIGS.index(sig),77])
    if change:   # dos o tres secciones de compás distinto
        N=[];b=[];t=0.
        for s in change:
            n=int(rng.choice([6,8,12]))
            X,B=one(s,n,bank,rng); L=B[-1][0]+sum(B[-1][1]); X=gen.to_c(X); X=X[(X[:,0]>=-1e-6)&(X[:,0]<L-1e-6)]; X[:,0]+=t; N.append(X); b+=[(x[0]+t,x[1],x[2]) for x in B]; t+=L
        N=np.concatenate(N); mono=True
    else:
        N,b=one(sig,90,bank,rng); mono=len(set(N[:,3]))<2
    return N,b,mono,rng
def one(sig,nb,bank,rng):
    if sig in ("5/4","7/4","5/8","7/8","8/8","10/8","11/8"):
        N,bl,_=(irregular if rng.random()<.6 else lambda s,n,b,r: synth_bars(s,n,r))(sig,min(nb,24),bank,rng); L=sum(bl); return N,[(k*L,bl,sig) for k in range(min(nb,24))]
    if sig=="12/8":
        X,B=one("6/8",nb*2,bank,rng); m=[(B[k][0],[1.5]*4,"12/8") for k in range(0,len(B)-1,2)]; return X[X[:,0]<m[-1][0]+6],m
    ps=bank.by[sig]; p=ps[rng.integers(len(ps))]; b=p["bars"][:nb]; s=b[0][0]; e=b[-1][0]+sum(beats_of(sig)); N=p["notes"]; X=N[(N[:,0]<e-1e-6)].copy(); X[:,0]-=s
    return X,[(x[0]-s,beats_of(sig),sig) for x in b]
def job(a):
    try: return job_(a)
    except Exception as e: print(a,repr(e)[:200],flush=True)
def job_(a):
    sig,i,ch=a; f=f"{OUT}/{'cambio_'+'_'.join(x.replace('/','-') for x in ch) if ch else sig.replace('/','-')}_{i}.pkl"
    if os.path.exists(f): return
    from partituras.core import transcribe as tr
    bank=BK
    if MODE=="train":
        rng=np.random.default_rng([i,991]); N,b,mono=gen.content(bank,rng)
    else: N,b,mono,rng=build(sig,i,bank,ch)
    spq=gen.choose_spq(N,b,rng)
    if MODE=="train" and b[-1][0]*spq>60 and rng.random()<.6:      # empezar a mitad de la obra
        o=b[int(rng.integers(0,max(1,int(len(b)*.6))))][0]; N=N[N[:,0]>=o-1e-6]; N[:,0]-=o; b=[(x[0]-o,x[1],x[2]) for x in b if x[0]>=o-1e-6]
    acc=mono and rng.random()<.65; ac=accompany(N,[(x[0],x[1]) for x in b],rng) if acc else np.zeros((0,4)); D=drums([(x[0],x[1]) for x in b],rng) if rng.random()<.12 else []
    t0=.4-min(0,N[:,0].min())*spq; end=min(45,(b[-1][0]+sum(b[-1][1]))*spq+t0)
    k=rng.uniform(0,.03); ph=rng.uniform(0,6); T=lambda q: t0+spq*(q+k*8/(2*np.pi)*(np.sin(2*np.pi*q/16+ph)-np.sin(ph)))
    mid=mido.MidiFile(ticks_per_beat=480); tr_=mido.MidiTrack(); mid.tracks.append(tr_); ev=[]
    prog=[int(rng.choice([0,73,40,71,56,21,65,60])),int(rng.choice([0,0,48,24,21,58])),0,0]
    for c in (0,1): tr_.append(mido.Message("program_change",channel=c,program=prog[c]))
    downs={round(x[0],3) for x in b}
    for L,c in ((N,0),(ac,1)):
        for s,d,p,part in L:
            a=T(s); 
            if a>end: continue
            v=int(np.clip(rng.normal(80,8)+(8 if round(s,3) in downs else 0)-(14 if c else 0),30,120)); a+=rng.normal(0,.006); ev+=[(a,1,int(p),v,c),(max(a+.05,T(s+d)-.02),0,int(p),0,c)]
    for s,z,v in D:
        a=T(s)
        if a<end: ev+=[(a,1,[36,38,42][z],int(95*v),9),(a+.1,0,[36,38,42][z],0,9)]
    ev.sort(key=lambda e:(e[0],e[1])); last=0
    for a,on,p,v,c in ev:
        tk=int(round(max(0,a)*960)); tr_.append(mido.Message("note_on" if on else "note_off",note=min(108,max(21,p)),velocity=v,channel=c,time=max(0,tk-last))); last=max(last,tk)
    m=f[:-4]+".mid"; w=f[:-4]+".wav"; mid.save(m)
    subprocess.run(["fluidsynth","-ni","-q","-F",w,"-r","22050","-g","0.5",SF,m],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    audio,dur=tr.load_audio(w); out=tr.run_model(audio); P=tr.decode_notes(out,onset_thresh=.5,frame_thresh=.3,min_note_ms=120); P=[n for n in P if n.attack>=.2]
    from partituras.core import drums as dr
    H=dr.transcribe_drums(audio) if D else []
    pickle.dump({"sig":sig,"change":ch,"notes":[(n.start,n.end,n.pitch,n.velocity,n.attack) for n in P],"hits":[(h.time,h.strength,getattr(h,"cls",None) or getattr(h,"gm",None) or str(h)) for h in H],"dur":dur,
      "bars":[(float(T(x[0])),[float(T(x[0]+sum(x[1][:j]))) for j in range(len(x[1]))],x[1],x[2]) for x in b if T(x[0])<end],"mono":mono,"acc":acc},open(f,"wb")); os.remove(m)
    if i>2 or MODE=="train": os.remove(w)
if __name__=="__main__":
    os.environ["OMP_NUM_THREADS"]="1"
    global BK; BK=Bank("test" if MODE=="test" else "train")
    if MODE=="train": J=[("2/4",i,None) for i in range(int(sys.argv[3]))]
    else:
        J=[(s,i,None) for i in range(16) for s in SIGS]
        CH=[("6/8","3/4"),("2/4","3/4"),("4/4","3/4","4/4"),("6/8","2/4"),("3/4","6/8","3/4"),("2/4","6/8","2/4"),("4/4","6/8"),("7/8","2/4"),("5/8","3/4"),("3/8","2/4"),("4/4","2/4","4/4"),("5/4","4/4")]
        J+=[(c[0],i,c) for i in range(4) for c in CH]
    with mp.get_context("fork").Pool(int(sys.argv[-1])) as p: list(p.imap_unordered(job,J))

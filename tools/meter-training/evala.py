"""Aciertos de compás con el audio sintetizado: motor anterior frente al modelo nuevo."""
import sys, pickle, glob, collections, time, numpy as np, dataclasses
sys.path.insert(0,"/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src")
from partituras.core import transcribe as tr, meter as mt
from partituras.core.meter_features import features
mode=sys.argv[1]; ck=sys.argv[2] if len(sys.argv)>2 else None
if mode=="new":
    import onnxruntime as ort; pass
    for a in sys.argv[3:]:
        k,v=a.split("="); setattr(mt,k,float(v))
EQ={"2/4":"2","4/4":"2","2/2":"2","3/4":"3","3/8":"3","6/8":"6","6/4":"6b","3/2":"3b","9/8":"9","12/8":"6"}
def f1(a,b,tol=.07):
    b=list(b); tp=0
    for x in a:
        j=[i for i,y in enumerate(b) if abs(x-y)<=tol]
        if j: tp+=1; b.pop(j[0])
    return 2*tp/max(1,len(a)+tp+len(b))
import re

def one(f):
    out=[]
    r=pickle.load(open(f,"rb")); ch=r["change"]; notes=[tr.Note(*n) for n in r["notes"]]
    if len(notes)<12: return out
    hits=[]
    for t,s,k in r["hits"]: h=H(); h.time,h.strength,h.kind=t,s,re.search(r"kind='(\w+)'",k).group(1); hits.append(h)
    last=max(n.end for n in notes); gd=[b[0] for b in r["bars"] if b[0]<last]; gb=[x for b in r["bars"] for x in b[1] if x<last]
    if mode=="old":
        te=tr.estimate_tempo(notes,r["dur"],4); bt=tr.track_beats(notes,r["dur"],te); g=tr.guess_meter(notes,bt); pb=int(g[0]); d=tr._first_downbeat(notes,bt,pb); db=bt[d::pb]
    else:
        key=(f,len(notes))
        X=features([n.start for n in notes],[n.end for n in notes],[n.pitch for n in notes],[n.velocity for n in notes],[(h.time,mt._zone(h.kind),h.strength) for h in hits],r["dur"])
        R=mt.decode(S.run(None,{"x":X[None]})[0][0],changes=bool(ch) or ALL,span=(min(n.start for n in notes),max(n.start for n in notes))); bt=R.beats; g=R.signature; db=[bt[b.start] for b in R.bars if 0<=b.start<len(bt)]
        if ch:
            ok=tot=0; segs=[(bt[max(0,b.start)],b.signature) for b in R.bars]
            for x in np.arange(gd[0],last-.5,.25):
                gs=[b[3] for b in r["bars"] if b[0]<=x+.05][-1]; es=[s for t,s in segs if t<=x+.08]; ok+=bool(es) and es[-1]==gs; tot+=1
            v=(ok/tot,ok/tot,f1(gb,bt),f1(gd,db)); return [("cambios",v,None),("cambio "+"+".join(ch),v,None)]
    if ch: return out
    s=r["sig"]; e=g==s; q=e or (s in EQ and EQ.get(g)==EQ[s]); return [(s,(e,q,f1(gb,bt),f1(gd,db)),None if e else g)]
import re, os, multiprocessing as mp
class H: pass
ALL=bool(os.environ.get("ALL")); DIR=os.environ.get("DIR","aud")
T=collections.defaultdict(list); conf=collections.Counter(); t0=time.time()
S=None
def init():
    global S
    if mode=="new":
        o=ort.SessionOptions(); o.intra_op_num_threads=1; S=ort.InferenceSession(ck,o,providers=["CPUExecutionProvider"])
with mp.get_context("fork").Pool(14,init) as P:
    for res in P.imap(one,sorted(glob.glob(DIR+"/*.pkl"))):
        for s,v,g in res:
            T[s].append(v)
            if g: conf[(s,g)]+=1
IR={"5/4","7/4","5/8","7/8","8/8","10/8","11/8"}; print("habituales leídos como irregulares",sum(v for (a,b),v in conf.items() if a not in IR and b in IR),"de",sum(len(T[s]) for s in T if s not in IR and not s.startswith("cam")),end=" | ")
A=[]
print(f"{'compás':16} n  exacto  familia pulso  1.er tiempo")
for s in [x for x in mt.SIGNATURES if x in T]+[x for x in T if x not in mt.SIGNATURES]:
    m=np.mean(T[s],0); print(f"{s:16} {len(T[s]):2d}  {m[0]:.2f}   {m[1]:.2f}   {m[2]:.2f}   {m[3]:.2f}")
C=[x for s in mt.COMMON for x in T.get(s,[])]; I=[x for s in mt.IRREGULAR for x in T.get(s,[])]
for n,x in (("HABITUALES",C),("IRREGULARES",I)):
    if x: print(n,len(x),np.mean(x,0).round(3))
print(conf.most_common(14)); print(f"{time.time()-t0:.0f}s")

"""Páginas de LilyPond con compases conocidos: música aleatoria, limpias y «escaneadas»."""
import random,subprocess,sys,os,json,numpy as np,cv2
from fractions import Fraction as Fr

import lilypond
DUR={Fr(1):"1",Fr(3,4):"2.",Fr(1,2):"2",Fr(3,8):"4.",Fr(1,4):"4",Fr(3,16):"8.",Fr(1,8):"8",Fr(1,16):"16"}
SIGS=["2/4","3/4","4/4","2/2","C","cut","3/8","6/8","9/8","12/8","6/4","3/2","5/4","7/4","5/8","7/8","8/8","10/8","11/8","3+2/8","2+2+3/8"]
CH=[("4/4","3/4"),("4/4","2/4","4/4"),("3/4","2/4","3/4"),("6/8","9/8","6/8"),("6/8","3/4","6/8"),("2/4","6/8"),("5/8","7/8","3/4"),("7/8","4/4"),("3/2","2/2"),("C","cut"),("12/8","6/8"),("5/4","4/4","3/4")]
def ln(s):
    if s in("C","cut"): return Fr(1)
    n,d=s.split("/"); return Fr(sum(map(int,n.split("+"))),int(d))
def ly(s):
    if s=="C": return r"\defaultTimeSignature \time 4/4 "
    if s=="cut": return r"\defaultTimeSignature \time 2/2 "
    if "+" in s: n,d=s.split("/"); return r"\compoundMeter #'((%s %s)) "%(n.replace("+"," "),d)
    return r"\numericTimeSignature \time "+s+" "
def bar(L,r,lo,hi):
    o=[];
    while L>0:
        c=[d for d in DUR if d<=L and (L-d==0 or L-d>=Fr(1,16))]; d=r.choices(c,[{1:1,.75:1,.5:3,.375:3,.25:6,.1875:.6,.125:6,.0625:1.2}[float(x)] for x in c])[0]
        if d==Fr(1,16):
            if L<Fr(1,8): pass
            else:
                for _ in range(2): o.append(pit(r,lo,hi)+"16")
                L-=Fr(1,8); continue
        L-=d; o.append(("r" if r.random()<.1 else pit(r,lo,hi))+DUR[d])
    return " ".join(o)
def pit(r,lo,hi):
    p=r.randint(lo,hi); n="cdefgab"[p%7]; a=r.choice([""]*8+["is","es"]); n={"ees":"es","aes":"as"}.get(n+a,n+a); k=p//7-3; return n+("'"*k if k>0 else ","*-k)
def make(name,sigs,seed,piano):
    r=random.Random(seed); n=r.randint(10,16); cut=sorted(r.sample(range(2,n-1),len(sigs)-1)); tr=[];cur=0
    for m in range(n):
        if cur<len(cut) and m==cut[cur]: cur+=1
        tr.append(sigs[cur])
    key=r.choice(["c","g","d","a","f","bes","es","as","e"]); V=[]
    for v in range(2 if piano else 1):
        cl="treble" if v==0 and (piano or r.random()<.75) else "bass"; lo,hi=(30,39) if cl=="treble" else (17,27); s=r"\clef %s \key %s \major "%(cl,key); p=None
        for t in tr:
            if t!=p: s+=ly(t); p=t
            s+=bar(ln(t),r,lo,hi)+" |\n"
        V.append("{ "+s+r'\bar "|." }')
    mus=V[0] if not piano else r"\new PianoStaff << \new Staff %s \new Staff %s >>"%tuple(V)
    open(f"b/{name}.ly","w").write(r'\version "2.24.0" \paper { tagline=##f indent=0 } #(set-global-staff-size %s) \score { %s \layout { } }'%(r.choice([16,18,20]),mus))
    x=subprocess.run([str(lilypond.executable()),"-dno-point-and-click","--png","-dresolution=300","-o",f"b/{name}",f"b/{name}.ly"],capture_output=True,text=True)
    if not os.path.exists(f"b/{name}.png"): print(name,x.stderr[-300:]); return
    im=cv2.imread(f"b/{name}.png",0); rs=np.random.default_rng(seed)
    if seed%2:                                               # escaneo: gris, ruido, giro, desenfoque, JPEG
        h,w=im.shape; a=rs.uniform(-.9,.9); im=cv2.warpAffine(im,cv2.getRotationMatrix2D((w/2,h/2),a,1),(w,h),borderValue=255); im=cv2.GaussianBlur(im,(0,0),rs.uniform(.8,1.5)); f=245-(255-im.astype(np.float32))*.8+rs.normal(0,9,im.shape); im=cv2.imdecode(cv2.imencode(".jpg",np.clip(f,0,255).astype(np.uint8),[1,60])[1],0); cv2.imwrite(f"b/{name}.png",im)
    json.dump(tr,open(f"b/{name}.json","w"))
if __name__=="__main__":
    os.makedirs("b",exist_ok=True); from concurrent.futures import ThreadPoolExecutor as T
    J=[(f"{s.replace('/','-')}_{i}",[s],1000+k*10+i,i%4==3) for k,s in enumerate(SIGS) for i in range(4)]+[("cambio_"+"_".join(c).replace("/","-")+f"_{i}",list(c),5000+k*10+i,i%4==3) for k,c in enumerate(CH) for i in range(4)]
    with T(12) as t: list(t.map(lambda a:make(*a),J))
    print(len(J))

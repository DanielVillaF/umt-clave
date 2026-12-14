import sys,glob,pickle,os,re
sys.path.insert(0,"/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src")
import xml.etree.ElementTree as ET
from fractions import Fraction as Fr
def one(w):
    from partituras.core import transcribe as tr
    from partituras.core.omr_fix import bar_length
    b=os.path.basename(w)[:-4]; r=pickle.load(open(w[:-4]+".pkl","rb")); ch=bool(r["change"])
    try: res=tr.transcribe(w,tr.Options(instrument="piano",time_signature="cambios" if ch else "auto",title=b))
    except Exception as e: return b,"ERROR "+repr(e)[:200]
    x=res.musicxml; open(f"e2e/{b}.musicxml","w").write(x); root=ET.fromstring(x); bad=0; s=[]
    for p in root.findall("part"):
        div=1; L=None; ms=p.findall("measure")
        for k,m in enumerate(ms):
            pos=at=Fr(0)
            for el in m:
                if el.tag=="attributes":
                    if el.findtext("divisions"): div=int(el.findtext("divisions"))
                    t=el.find("time")
                    if t is not None: L=bar_length(t); s.append((k+1,"+".join(f"{i.text}/{j.text}" for i,j in zip(t.findall("beats"),t.findall("beat-type")))))
                elif el.tag=="backup": pos-=Fr(int(el.findtext("duration")),div)
                elif el.tag in("note","forward") and el.find("chord") is None and el.find("grace") is None: pos+=Fr(int(el.findtext("duration") or 0),div); at=max(at,pos)
            if at!=L and not(k in(0,len(ms)-1)): bad+=1
    gt=[]; 
    for q in r["bars"]:
        if not gt or gt[-1][1]!=q[3]: gt.append((r["bars"].index(q)+1,q[3]))
    return b,f"verdad {gt} ({len(r['bars'])} c.) leído {s[:8]} ({len(ms)} c.) descuadrados {bad} tempo {res.tempo:g} notas {res.notes}"
if __name__=="__main__":
    import multiprocessing as mp
    W=[w for w in sorted(glob.glob("aud2/*.wav")) if re.search(sys.argv[1],w)]
    with mp.get_context("spawn").Pool(6) as p:
        for b,l in p.imap(one,W): print(b,l,flush=True)

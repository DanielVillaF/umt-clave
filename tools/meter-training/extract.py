"""Corpus de music21 (dominio público) → notas y compases en negras: pickle por archivo."""
import os, sys, pickle, warnings, random
warnings.filterwarnings("ignore")
import multiprocessing as mp; Pool=mp.get_context("fork").Pool
import music21 as m
from pathlib import Path
C=Path(m.__file__).parent/"corpus"; OUT=Path("raw"); OUT.mkdir(exist_ok=True)
SKIP={"demos","theoryExercises","schoenberg","webern","luca","__pycache__","_metadataCache","leadSheet"}
LIMIT={"palestrina":60,"monteverdi":40,"trecento":30,"bach":250}
def conv(s, name):
    if not s.parts: return None
    parts=list(s.parts); ref=max(parts,key=lambda p:len(p.getElementsByClass("Measure")))
    ms=[]; cur=None
    for me in ref.getElementsByClass("Measure"):
        ts=me.timeSignature
        if ts is not None: cur=ts
        if cur is None: return None
        ms.append((float(me.offset), float(me.highestTime), cur.numerator, cur.denominator, float(cur.barDuration.quarterLength), cur.ratioString))
    if len(ms)<6: return None
    notes=[]
    for pi,p in enumerate(parts):
        for el in p.stripTies().flatten().notes:
            if el.duration.isGrace or not hasattr(el,"pitches"): continue
            for x in el.pitches: notes.append((float(el.offset),float(el.quarterLength),x.midi,pi))
    if len(notes)<16: return None
    notes.sort()
    return {"name":name,"notes":notes,"measures":ms,"parts":len(parts)}
def work(f):
    o=OUT/(str(f.relative_to(C)).replace("/","__")+".pkl")
    if o.exists(): return 0
    res=[]
    try:
        s=m.converter.parse(str(f), forceSource=True)
        items=list(s.scores) if isinstance(s,m.stream.Opus) else [s]
        for i,x in enumerate(items):
            try:
                r=conv(x,f"{f.relative_to(C)}#{i}")
                if r: res.append(r)
            except Exception: pass
    except Exception as e: pass
    pickle.dump(res,open(o,"wb")); return len(res)
fs=[]
for d in sorted(C.iterdir()):
    if not d.is_dir() or d.name in SKIP: continue
    x=[f for f in d.rglob("*") if f.suffix in (".abc",".xml",".mxl",".krn",".musicxml",".zip")]
    random.Random(1).shuffle(x); fs+=x[:LIMIT.get(d.name,9999)]
fs.sort(key=lambda f:-f.stat().st_size)
print(len(fs))
with Pool(22) as p: print(sum(p.imap_unordered(work,fs)))

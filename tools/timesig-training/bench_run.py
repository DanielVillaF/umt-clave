"""python bench_run.py <salida> [viejo]: secuencia de compases leída frente a la verdadera"""
import sys,glob,json,os,collections,xml.etree.ElementTree as ET
os.environ["OMP_NUM_THREADS"]="2"
sys.path.insert(0,str(__import__("pathlib").Path(__file__).resolve().parents[2] / "src"))
OUT=sys.argv[1]; OLD=len(sys.argv)>2; D=os.environ.get("BD","b"); os.makedirs(OUT,exist_ok=True)
def run(f):
    o=f"{OUT}/{os.path.basename(f)[:-5]}.musicxml"
    if os.path.exists(o): return
    import onnxruntime as ort
    I=ort.InferenceSession.__init__
    def ini(s,m,so=None,*a,**k):
        so=so or ort.SessionOptions(); so.intra_op_num_threads=2; I(s,m,so,*a,**k)
    ort.InferenceSession.__init__=ini
    from partituras.core import omr,omr_time
    if OLD: omr_time.patch=lambda:None
    if not OLD:
        a=omr_time.read
        def rd(img):
            r=a(img); print(os.path.basename(f),omr_time.find_staves(img),[(round(t.x),t.num,t.den,round(t.score,2)) for t in r],flush=True); return r
        omr_time.read=rd
    omr.release=lambda:None
    import contextlib,io
    try: r=omr.recognize(f[:-5]+".png"); open(o,"w").write(r.musicxml)
    except Exception as e: print(f,repr(e)[:200],flush=True)
N=lambda s:{"C":"4/4","cut":"2/2"}.get(s,s)
def sigs(x):
    r=[];c=None
    for m in ET.parse(x).getroot().find("part").findall("measure"):
        for t in m.findall("attributes/time"): c="+".join(f"{a.text}/{b.text}" for a,b in zip(t.findall("beats"),t.findall("beat-type")))
        r.append(c)
    return r
def rle(s):
    o=[]
    for x in s:
        if x and (not o or o[-1]!=x): o.append(x)
    return o
if __name__=="__main__":
    F=sorted(glob.glob(D+"/*.json"))
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(int(os.environ.get("NP","8"))) as p: p.map(run,F,chunksize=1)
    T=collections.defaultdict(list)
    for f in F:
        o=f"{OUT}/{os.path.basename(f)[:-5]}.musicxml"; t=[N(x) for x in json.load(open(f))]; k="CAMBIOS" if "cambio" in f else os.path.basename(f).rsplit("_",1)[0]
        if not os.path.exists(o): T[k].append((0,0,0)); continue
        s=sigs(o); a,b=rle(t),rle(s); ok=a==b; pm=sum(x==y for x,y in zip(t,s))/max(len(t),len(s)); T[k].append((ok,pm,a[0]==(b or [0])[0]))
        if not ok: print(os.path.basename(f),a,b,len(t),len(s))
    for k,v in sorted(T.items()): print(f"{k:12}",len(v),*[round(sum(x[i] for x in v)/len(v),2) for i in range(3)])
    for n,c in(("FIJOS",lambda k:k!="CAMBIOS"),("CAMBIOS",lambda k:k=="CAMBIOS")):
        v=[x for k,w in T.items() if c(k) for x in w]; print(n,len(v),"secuencia, compases, inicial:",*[round(sum(x[i] for x in v)/len(v),3) for i in range(3)])

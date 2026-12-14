import sys,glob,pickle,numpy as np
sys.path.insert(0,"/run/media/daniel/HDD/PROYECTOS/repo/umt-clave/src")
from partituras.core import transcribe as tr, meter as mt
import onnxruntime as ort
class H: pass

NM=sys.argv[1]
for a in sys.argv[2:]: k,v=a.split("="); setattr(mt,k,float(v))
def job(f):
    so=ort.SessionOptions(); so.intra_op_num_threads=1; S=ort.InferenceSession(NM,so)
    N,h,d=pickle.load(open(f,"rb")); X=mt.features([n[0] for n in N],[n[1] for n in N],[n[2] for n in N],[n[3] for n in N],[(t,mt._zone(k),s) for t,s,k in h],d); o=S.run(None,{"x":X[None]})[0][0]
    z=o[:,4:]; z=z-np.log(np.exp(z).sum(1,keepdims=True)); m=z.mean(0); top=np.argsort(-m)[:4]; sp=(N[0][0],max(n[0] for n in N)); R=mt.decode(o,span=sp); R2=mt.decode(o,changes=True,span=sp)
    return f.split("/")[-1][:34].ljust(34)+" "+R.signature.ljust(5)+f" pulso {60/np.median(np.diff(R.beats)):.0f} | "+str([(mt.SIGNATURES[i],round(float(m[i]),1)) for i in top])+" | "+mt.describe(R2)[:70]
if __name__=="__main__":
    import multiprocessing as mp
    with mp.get_context("fork").Pool(13) as p:
        for l in p.imap(job,sorted(glob.glob("/tmp/claude-1000/s/678619707130/scratchpad/real/*.pkl"))): print(l)

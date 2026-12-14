"""Corpus → piezas limpias: notas [inicio,dur,altura,parte] y compases [(inicio, num, den)] en negras, sin compases rotos."""
import pickle, zlib, numpy as np, collections
A=pickle.load(open("all.pkl","rb"))
SCALE={(4,2):2,(6,2):2,(3,1):4,(4,1):4,(2,1):4,(8,4):1}   # valores antiguos: se leen a la mitad o a la cuarta parte
OK={(2,4),(3,4),(4,4),(2,2),(3,8),(6,8),(9,8),(12,8),(6,4),(3,2),(5,4),(7,4),(5,8),(7,8)}
out=[]; C=collections.Counter()
for r in A:
    N=np.array(r["notes"],float); M=r["measures"]
    if len(N)<16: continue
    sc=SCALE.get((M[len(M)//2][2],M[len(M)//2][3]),1)
    bars=[]; end=max(M[-1][1], N[:,0].max()+.01)
    for i,m in enumerate(M):
        nxt=M[i+1][0] if i+1<len(M) else m[0]+m[4]
        num,den=m[2],m[3]
        while sc>1 and den<4: den*=2
        if sc>1 and (m[2],m[3]) in SCALE: den=m[3]*sc
        bars.append([m[0]/sc,(nxt-m[0])/sc,num,den])
    N[:,:2]/=sc
    # compases incompletos: se juntan con el siguiente si suman uno; si no, cortan la pieza
    runs=[[]]; i=0
    while i<len(bars):
        s,l,n,d=bars[i]; nom=n*4/d
        if (n,d) in OK and abs(l-nom)<1e-3: runs[-1].append((s,n,d)); i+=1; continue
        j=i+1; tot=l; good=False
        while j<len(bars) and j<i+3:
            tot+=bars[j][1]
            for nn,dd in {(bars[j][2],bars[j][3]),(n,d)}|({runs[-1][-1][1:]} if runs[-1] else set()):
                if (nn,dd) in OK and abs(tot-nn*4/dd)<1e-3: good=(nn,dd)
            if good: break
            j+=1
        if good and runs[-1]: runs[-1].append((s,*good)); i=j+1
        else:
            runs.append([]); i+=1
    for k,run in enumerate(runs):
        if len(run)<8: continue
        s0=run[0][0]; e0=run[-1][0]+run[-1][1]*4/run[-1][2]
        # anacrusa: notas justo antes del primer compás (hasta un compás)
        pick=run[0][1]*4/run[0][2]*.99 if k==0 or True else 0
        pre=N[(N[:,0]<s0)&(N[:,0]>=s0-pick)] if k<=1 else N[:0]
        X=np.concatenate([pre,N[(N[:,0]>=s0-1e-6)&(N[:,0]<e0-1e-6)]])
        if len(X)<16: continue
        sig=collections.Counter(b[1:] for b in run)
        if len(sig)>6: continue
        C["+".join(f"{a}/{b}" for a,b in sig) if len(sig)<3 else "varios"]+=1
        name=f"{r['name']}~{k}"; h=zlib.crc32(r["name"].encode())%20
        out.append({"name":name,"notes":X,"bars":run,"split":"test" if h==0 else "val" if h==1 else "train","src":r["name"].split("/")[0]})
pickle.dump(out,open("pieces.pkl","wb")); print(len(out),C.most_common(30)); print(collections.Counter(p["split"] for p in out))

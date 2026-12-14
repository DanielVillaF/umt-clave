import pickle,glob,collections,re
C=collections.Counter(); ch=collections.Counter(); P=collections.Counter(); src=collections.defaultdict(collections.Counter)
A=[]
for f in glob.glob("raw/*.pkl"):
    for r in pickle.load(open(f,"rb")):
        ts=[f"{m[2]}/{m[3]}" for m in r["measures"]]; u=list(dict.fromkeys(ts)); d=r["name"].split("/")[0]
        if len(u)==1: C[u[0]]+=1; src[u[0]][d]+=1
        else: ch["+".join(u[:4])]+=1
        P[min(r["parts"],5)]+=1; A.append(r)
print(len(A),C.most_common()); print(ch.most_common(40)); print(P)
for k in ("6/4","3/2","12/8","9/8","5/4","5/8","7/8","7/4","3/8","2/2"): print(k,dict(src[k]))
pickle.dump(A,open("all.pkl","wb"))

import pickle,glob,random,sys,time,numpy as np,torch,torch.nn.functional as F
from model import Net
D=[x for f in sorted(glob.glob("tr_*.pkl")) for x in pickle.load(open(f,"rb"))]; V=pickle.load(open("va.pkl","rb")); print(len(D),len(V),flush=True)
def prep(b,W=None):
    W=W or max(96,max(s.shape[1] for s,_ in b)); W=(W+3)//4*4; X=np.full((len(b),56,W),255,np.uint8); H=np.zeros((len(b),W//4),np.float32); N=np.full((len(b),W//4),-1); K=N.copy()
    for i,(s,l) in enumerate(b):
        o=0
        if s.shape[1]>W: o=random.randint(0,s.shape[1]-W); 
        if l and s.shape[1]>W and random.random()<.7: o=int(np.clip(random.choice(l)[0]-random.uniform(.1,.9)*W,0,s.shape[1]-W))
        q=s[:,o:o+W]; X[i,:,:q.shape[1]]=q; X[i,:,q.shape[1]:]=int(np.median(q))
        for x,n,d in l:
            c=(x-o)/4-.5
            for j in range(int(c)-3,int(c)+5):
                if 0<=j<W//4:
                    g=np.exp(-.5*((j-c)/1.)**2); H[i,j]=max(H[i,j],1. if abs(j-c)<=.5 else g)
                    if abs(j-c)<=1.6: N[i,j]=n;K[i,j]=d
    return [torch.from_numpy(a).cuda(non_blocking=True) for a in(X,H,N,K)]
def norm(X): return (X.float()[:,None]-X.float().mean((1,2))[:,None,None,None])/64
def loss(o,H,N,K):
    p=o[:,0]; s=torch.sigmoid(p); pos=H>.99
    l=-(pos*(1-s)**2*F.logsigmoid(p)+(~pos)*(1-H)**4*s**2*F.logsigmoid(-p)).sum()/pos.sum().clamp(1)
    return l+F.cross_entropy(o[:,1:27],N,ignore_index=-1)+F.cross_entropy(o[:,27:],K,ignore_index=-1)
def ev(m):
    m.eval(); tp=ok=fp=fn=0
    with torch.no_grad():
        for s,l in V:
            X,_,_,_=prep([(s,l)]); o=m(norm(X))[0].cpu().numpy(); p=1/(1+np.exp(-o[0])); pk=[j for j in range(len(p)) if p[j]>.4 and p[j]==p[max(0,j-3):j+4].max()]; u=set()
            for x,n,d in l:
                c=[j for j in pk if abs(j*4+2-x)<9]
                if c: u.add(c[0]); tp+=1; ok+=o[1:27,c[0]].argmax()==n and o[27:,c[0]].argmax()==d
                else: fn+=1
            fp+=len(pk)-len(u)
    m.train(); return dict(hallados=tp/(tp+fn),leidos=ok/(tp+fn),falsos=fp,n=tp+fn)
if __name__=="__main__":
    m=Net().cuda(); m.load_state_dict(torch.load(sys.argv[2])) if len(sys.argv)>2 else None; e=Net().cuda(); e.load_state_dict(m.state_dict()); S=int(sys.argv[1]); opt=torch.optim.AdamW(m.parameters(),2e-3,weight_decay=.02); sch=torch.optim.lr_scheduler.OneCycleLR(opt,2e-3,S,pct_start=.08); print(sum(p.numel() for p in m.parameters())); t=time.time()
    for i in range(1,S+1):
        b=random.sample(D,48); X,H,N,K=prep(b,480)
        with torch.autocast("cuda",torch.bfloat16): o=m(norm(X))
        l=loss(o.float(),H,N,K); opt.zero_grad(); l.backward(); torch.nn.utils.clip_grad_norm_(m.parameters(),2.); opt.step(); sch.step()
        with torch.no_grad():
            for a,b_ in zip(e.state_dict().values(),m.state_dict().values()):
                if a.is_floating_point(): a.lerp_(b_,.005 if i>300 else .05)
                else: a.copy_(b_)
        if i%500==0: print(i,round(time.time()-t),round(l.item(),3),ev(e),flush=True); torch.save(e.state_dict(),sys.argv[3] if len(sys.argv)>3 else "ts.pt")

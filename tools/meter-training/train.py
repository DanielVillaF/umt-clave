import torch, numpy as np, time, sys, os
from torch.utils.data import IterableDataset, DataLoader, get_worker_info
from gen import Bank, sample, SIGS; from model import Net
import torch.nn.functional as F
class DS(IterableDataset):
    def __init__(s,split,seed): s.split=split; s.seed=seed
    def __iter__(s):
        w=get_worker_info(); b=Bank(s.split); rng=np.random.default_rng([s.seed,w.id if w else 0])
        while True: yield [torch.from_numpy(np.ascontiguousarray(x)) for x in sample(b,rng)]
def loss(o,y):
    B,W,K,S,V=y; bce=lambda l,t,pw: (F.binary_cross_entropy_with_logits(l,t,reduction="none",pos_weight=torch.tensor(pw,device=l.device))*V).sum()/V.sum()
    k=K>=0; s=S>=0
    return bce(o[...,0],B,1.)*4, bce(o[...,1],W,1.)*8, F.cross_entropy(o[...,2:4][k],K[k]), F.cross_entropy(o[...,4:][s],S[s])
def main(out,steps,bs=64,init=None,lr=2e-3):
    dev="cuda"; net=Net().to(dev); print(sum(p.numel() for p in net.parameters()),flush=True)
    if init: net.load_state_dict(torch.load(init))
    ema={k:v.clone() for k,v in net.state_dict().items()}
    opt=torch.optim.AdamW(net.parameters(),lr,weight_decay=1e-2); sch=torch.optim.lr_scheduler.OneCycleLR(opt,lr,steps,pct_start=.08)
    dl=iter(DataLoader(DS("train",int(time.time())),bs,num_workers=20,prefetch_factor=4,pin_memory=True))
    vd=iter(DataLoader(DS("val",5),bs,num_workers=4)); val=[next(vd) for _ in range(12)]; del vd
    t=time.time(); acc=np.zeros(4)
    for i in range(1,steps+1):
        x,*y=[q.to(dev,non_blocking=True) for q in next(dl)]
        with torch.autocast("cuda",torch.bfloat16): o=net(x)
        L=loss(o.float(),y); opt.zero_grad(); sum(L).backward(); torch.nn.utils.clip_grad_norm_(net.parameters(),1.); opt.step(); sch.step(); acc+=[float(l) for l in L]
        with torch.no_grad():
            d=min(.999,i/(i+10))
            for k,v in net.state_dict().items(): ema[k].copy_(v) if not v.dtype.is_floating_point else ema[k].mul_(d).add_(v,alpha=1-d)
        if i%500==0:
            bk={k:v.clone() for k,v in net.state_dict().items()}; net.load_state_dict(ema); net.eval(); a=np.zeros(4); kc=sc=n=0
            with torch.no_grad():
                for q in val:
                    x,*y=[z.to(dev) for z in q]; o=net(x); a+=[float(l) for l in loss(o,y)]; m=y[3]>=0
                    # compás por muestra: voto
                    pr=(o[...,4:].log_softmax(-1)*m[...,None]).sum(1).argmax(-1); gt=torch.stack([torch.bincount(s[s>=0],minlength=17).argmax() if (s>=0).any() else s[0] for s in y[3]]); sc+=(pr==gt).sum().item(); n+=len(pr)
            torch.save(ema,out); net.load_state_dict(bk); net.train()
            print(i,f"{time.time()-t:.0f}s","tr",(acc/500).round(3),"val",(a/len(val)).round(3),"compás",round(sc/n,3),flush=True); acc[:]=0
if __name__=="__main__": main(sys.argv[1],int(sys.argv[2]),init=sys.argv[3] if len(sys.argv)>3 else None)

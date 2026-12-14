import torch, torch.nn as nn, torch.nn.functional as F
class Res(nn.Module):
    def __init__(s,c,d,p=.1):
        super().__init__(); s.c=nn.Conv1d(c,c,5,padding=2*d,dilation=d); s.o=nn.Conv1d(c,c,1); s.n=nn.BatchNorm1d(c); s.d=nn.Dropout(p)
    def forward(s,x): return x+s.d(s.o(F.elu(s.c(s.n(x)))))
class Net(nn.Module):
    """Tramas (B,T,47) → pulso, primer tiempo, tipo de pulso (2) y compás (17), por trama."""
    def __init__(s,nin=47,c=96,h=96,ns=17):
        super().__init__(); s.i=nn.Conv1d(nin,c,5,padding=2); s.r=nn.ModuleList([Res(c,2**k) for k in range(7)])
        s.g=nn.GRU(c,h,num_layers=2,batch_first=True,bidirectional=True,dropout=.15); s.o=nn.Linear(2*h+c,1+1+2+ns)
    def forward(s,x):
        z=s.i(x.transpose(1,2))
        for r in s.r: z=r(z)
        z=F.elu(z).transpose(1,2); g,_=s.g(z); return s.o(torch.cat([z,g],-1))

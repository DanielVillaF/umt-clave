import torch,torch.nn as nn
class B(nn.Module):
    def __init__(s,i,o,st=(1,1)):
        super().__init__(); s.a=nn.Conv2d(i,o,3,st,1,bias=False);s.n=nn.BatchNorm2d(o);s.b=nn.Conv2d(o,o,3,1,1,bias=False);s.m=nn.BatchNorm2d(o);s.k=nn.Conv2d(i,o,1,st,bias=False) if i!=o or st!=(1,1) else nn.Identity()
    def forward(s,x): return torch.relu(s.m(s.b(torch.relu(s.n(s.a(x)))))+s.k(x))
class Net(nn.Module):
    """(n,1,56,W) -> (n,1+26+6,W/4): hay cifra centrada aquí, la de arriba y la de abajo"""
    def __init__(s,nn_=26,nd=6,c=20):
        super().__init__(); s.f=nn.Sequential(B(1,c),B(c,c*2,(2,2)),B(c*2,c*2),B(c*2,c*3,(2,2)),B(c*3,c*3),B(c*3,c*4,(2,1)),B(c*4,c*4))
        s.p=nn.Conv2d(c*4,160,(7,1)); s.t=nn.Sequential(nn.ReLU(),nn.Dropout(.15),nn.Conv2d(160,160,(1,5),padding=(0,2)),nn.ReLU(),nn.Dropout(.15),nn.Conv2d(160,1+nn_+nd,1))
    def forward(s,x): return s.t(s.p(s.f(x))).squeeze(2)

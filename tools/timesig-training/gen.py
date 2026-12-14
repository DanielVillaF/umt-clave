"""Tiras de pentagrama sintéticas con compases conocidos (Verovio, 5 fuentes) para entrenar el lector de la cifra de compás."""
import random,re,io,os,sys,glob,pickle,numpy as np,cv2
import verovio,cairosvg
from PIL import Image,ImageDraw,ImageFont
NUM=["1","2","3","4","5","6","7","8","9","10","11","12","13","14","15","16","C","cut","3+2","2+3","2+2+3","3+2+2","2+3+2","3+3+2","3+2+3","2+3+3"]
DEN=["-","1","2","4","8","16"]
FONTS=["Leipzig","Bravura","Leland","Petaluma","Gootville"]
COMMON=["2/4","3/4","4/4","C","cut","2/2","3/8","6/8","9/8","12/8","6/4","3/2","5/4","7/4","5/8","7/8","8/8","10/8","11/8","4/8","4/2","9/4","12/4","1/4","12/16","3/16","6/16","13/8","14/8","15/8","16/8","9/16","15/16","2/1","3/1","1/2","1/8","5/2","7/16","5/16","11/16","8/4","10/4","2/8","3+2/8","2+3/8","2+2+3/8","3+2+2/8","2+3+2/8","3+3+2/8","3+2+3/8","2+3+3/8","3+2/4","2+3/4","4/16","8/16"]
def ql(sig):
    if sig in("C",): return 4.
    if sig=="cut": return 4.
    n,d=sig.split("/"); return sum(map(int,n.split("+")))*4/int(d)
TY={4:"whole",3:"half.",2:"half",1.5:"quarter.",1:"quarter",.75:"eighth.",.5:"eighth",.25:"16th"}
def attr_time(sig,single=False):
    if sig=="C": return '<time symbol="common"><beats>4</beats><beat-type>4</beat-type></time>'
    if sig=="cut": return '<time symbol="cut"><beats>2</beats><beat-type>2</beat-type></time>'
    n,d=sig.split("/"); return f'<time{" symbol=\"single-number\"" if single else ""}><beats>{n}</beats><beat-type>{d}</beat-type></time>'
def measure_notes(L,r,base,voice=1,staff=None):
    out=[];left=L;k=0
    while left>.01:
        c=[d for d in TY if d<=left+.001]
        if not c: break
        d=r.choices(c,[{4:1,3:1,2:3,1.5:2,1:6,.75:1,.5:6,.25:2}[x] for x in c])[0]; left-=d; t=TY[d]
        dot="<dot/>" if t.endswith(".") else ""; st=f"<staff>{staff}</staff>" if staff else ""
        if r.random()<.14: out.append(f'<note><rest/><duration>{int(d*4)}</duration><voice>{voice}</voice><type>{t.rstrip(".")}</type>{dot}{st}</note>'); continue
        if d==.5 and left>=.5 and r.random()<.75:             # dos corcheas unidas
            left-=.5
            for bm in("begin","end"):
                q=base+r.randint(-5,6); out.append(f'<note><pitch><step>{"CDEFGAB"[q%7]}</step><octave>{q//7}</octave></pitch><duration>2</duration><voice>{voice}</voice><type>eighth</type>{st}<beam number="1">{bm}</beam></note>')
            continue
        fg=f'<notations><technical><fingering placement="{r.choice(["above","below"])}">{r.randint(1,5)}</fingering></technical></notations>' if r.random()<.1 else ("<notations><articulations><accent/></articulations></notations>" if r.random()<.06 else "")
        p=base+r.randint(-5,6); al=r.choice(["","","","","<alter>1</alter>","<alter>-1</alter>"])
        acc={"<alter>1</alter>":"<accidental>sharp</accidental>","<alter>-1</alter>":"<accidental>flat</accidental>","":""}[al]
        for j in range(1 if r.random()<.8 else 2):
            q=p+j*2; out.append(f'<note>{"<chord/>" if j else ""}<pitch><step>{"CDEFGAB"[q%7]}</step>{al if not j else ""}<octave>{q//7}</octave></pitch><duration>{int(d*4)}</duration><voice>{voice}</voice><type>{t.rstrip(".")}</type>{dot}{acc if not j else ""}{st}{fg if not j else ""}</note>')
    return "".join(out)
def score(r):
    nm=r.randint(2,5); cl=r.choice([("G",2,34),("G",2,34),("F",4,22),("C",3,28),("C",4,26)]); key=r.randint(-7,7); sig=r.choice(COMMON) if r.random()<.6 else r.choice(COMMON[:19]); grand=r.random()<.2
    M=[]
    has=r.random()<.9
    for m in range(nm):
        a=""
        if m==0:
            c=f'<clef><sign>{cl[0]}</sign><line>{cl[1]}</line></clef>' if not grand else '<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef>'
            a=f'<attributes><divisions>4</divisions><key><fifths>{key}</fifths></key>{attr_time(sig,r.random()<.06) if has else ""}{c}</attributes>'
        elif r.random()<.4:
            sig=r.choice(COMMON); k=f'<key><fifths>{r.randint(-5,5)}</fifths></key>' if r.random()<.2 else ""
            a=f'<attributes>{k}{attr_time(sig,r.random()<.04)}</attributes>'
        L=min(6.,ql(sig))
        if not grand and r.random()<.09:
            M.append(f'<measure number="{m+1}">{a}<attributes><measure-style><multiple-rest>{r.randint(2,24)}</multiple-rest></measure-style></attributes><note><rest measure="yes"/><duration>{int(L*4)}</duration></note></measure>'); continue
        n=measure_notes(L,r,34 if grand else cl[2],1,1 if grand else None)
        if grand: n+=f'<backup><duration>{int(L*4)}</duration></backup>'+measure_notes(L,r,22,2,2)
        b='<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>' if r.random()<.08 else ""
        M.append(f'<measure number="{m+1}">{a}{n}{b}</measure>')
    return '<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name></part-name></score-part></part-list><part id="P1">'+"".join(M)+'</part></score-partwise>'
SM={0xE080+i:str(i) for i in range(10)}; SM.update({0xE08A:"C",0xE08B:"cut",0xE08C:"+",0xE08D:"+"})
_tk={}
def toolkit():
    if 0 not in _tk: verovio.enableLog(verovio.LOG_OFF); _tk[0]=verovio.toolkit()
    return _tk[0]
def render(xml,font,r,ppu):
    tk=toolkit(); tk.setOptions({"font":font,"breaks":"none","scale":100,"pageWidth":20000,"pageHeight":3000,"adjustPageHeight":True,"adjustPageWidth":True,"header":"none","footer":"none","pageMarginLeft":30,"pageMarginRight":30,"pageMarginTop":60,"pageMarginBottom":60,"svgViewBox":True,"staffLineWidth":r.choice([.1,.15,.15,.2]),"spacingLinear":r.choice([.2,.25,.3]),"spacingNonLinear":.6,"font":font})
    if not tk.loadData(xml): return None
    svg=tk.renderToSVG(1); return svg
NUMRE=re.compile(r'-?\d+\.?\d*')
def parse(svg):
    """(líneas de cada pentagrama, compases [(x0,x1,staff_y,num,den)]) en unidades internas"""
    import xml.etree.ElementTree as ET
    root=ET.fromstring(svg); staves=[];sigs=[];X="{http://www.w3.org/1999/xlink}href"
    inner=root.find(".//{*}svg"); vb=list(map(float,inner.get("viewBox").split())); off=[0,0]
    pm=root.find(".//{*}g[@class='page-margin']"); off=list(map(float,NUMRE.findall(pm.get("transform"))))
    wd={}
    for s in root.findall(".//{*}symbol")+root.findall(".//{*}g"):
        pass
    for g in root.iter():
        c=(g.get("class") or "").split()
        if "staff" in c:
            L=[list(map(float,NUMRE.findall(p.get("d")))) for p in g if p.tag.endswith("path")]; L=[l for l in L if len(l)==4]
            if len(L)>=5: staves.append((min(l[0] for l in L)+off[0],max(l[2] for l in L)+off[0],sorted(l[1]+off[1] for l in L)[:5]))
        if "meterSig" in c:
            U=[]
            for u in g.iter():
                if u.tag.endswith("use"):
                    t=list(map(float,NUMRE.findall(u.get("transform")))); h=int((u.get(X) or u.get("href"))[1:].split("-")[0],16); U.append((t[0]+off[0],t[1]+off[1],SM.get(h,"?")))
            if U: sigs.append(U)
    return vb,staves,sigs
def decode(U):
    ys=sorted({round(u[1]) for u in U}); rows=["".join(u[2] for u in sorted(U) if round(u[1])==y) for y in ys]
    return rows
def degrade(im,r,rs):
    """im: gris 0-255, tira normalizada a más resolución"""
    h,w=im.shape
    if r.random()<.5: im=cv2.GaussianBlur(im,(0,0),r.uniform(.3,1.6))
    if r.random()<.3: im=(cv2.erode if r.random()<.5 else cv2.dilate)(im,np.ones((2,2),np.uint8))
    if r.random()<.5:
        a=r.uniform(-.012,.012); M=np.float32([[1,0,0],[a,1,-a*w/2*(r.random()<.5)]]); im=cv2.warpAffine(im,M,(w,h),borderValue=255) if w<900 else im
    im=im.astype(np.float32)
    if r.random()<.5: im=255-(255-im)*r.uniform(.45,1.)
    if r.random()<.5: im-=np.linspace(0,r.uniform(-60,60),w)[None]*.6+r.uniform(0,30)
    if r.random()<.6: im+=rs.normal(0,r.uniform(2,28),im.shape)
    if r.random()<.15: 
        for _ in range(r.randint(1,8)): cv2.circle(im,(r.randint(0,w),r.randint(0,h)),r.randint(1,3),r.choice([0,60,255]),-1)
    im=np.clip(im,0,255).astype(np.uint8)
    if r.random()<.15: im=((im>r.randint(120,190))*255).astype(np.uint8)
    if r.random()<.4: im=cv2.imdecode(cv2.imencode(".jpg",im,[1,r.randint(30,80)])[1],0)
    return im
SERIF=None
def serif():
    global SERIF
    if SERIF is None:
        import subprocess
        o=subprocess.run(["fc-list",":lang=es","file","family","style"],capture_output=True,text=True).stdout.splitlines()
        SERIF=[l.split(":")[0] for l in o if re.search("Bold|Black|Heavy",l) and re.search("Serif|Times|Tinos|Roman|Century|Schola|Bodoni|Playfair|Georgia|Garamond|Slab|Libre|Tex",l,re.I) and not re.search("Italic|Oblique|Condensed|Mono|CJK",l) and l.split(":")[0].endswith((".ttf",".otf"))]
    return SERIF
HP=56; PPS=8                # alto de la tira y píxeles por espacio
def sample(seed):
    r=random.Random(seed); rs=np.random.default_rng(seed)
    xml=score(r); svg=render(xml,r.choice(FONTS),r,0)
    if not svg: return []
    vb,staves,sigs=parse(svg)
    if not staves: return []
    sp=(staves[0][2][4]-staves[0][2][0])/4; k=r.uniform(9,22)/sp    # px por espacio al «escanear»
    png=cairosvg.svg2png(bytestring=svg.encode(),output_width=int(vb[2]*k),output_height=int(vb[3]*k),background_color="white")
    im=cv2.imdecode(np.frombuffer(png,np.uint8),0); out=[]
    rows={}
    for x0,x1,L in staves: rows.setdefault(round(L[0]),[]).append((x0,x1,L))
    for y,ss in rows.items():
        x0=min(s[0] for s in ss);x1=max(s[1] for s in ss);L=ss[0][2]; lab=[]
        for U in sigs:
            uy=np.mean([u[1] for u in U])
            if not(L[0]-sp<=uy<=L[4]+sp*1.5): continue
            R=decode(U); n=R[0]; d=R[1] if len(R)>1 else "-"
            if n not in NUM or d not in DEN: lab=None; break
            xs=[u[0] for u in U]; w=sp*1.75*(1 if n not in("C","cut") else 1.1); lab.append(((min(xs)+max(xs)+w)/2,NUM.index(n),DEN.index(d)))
        if lab is None: continue
        s=r.uniform(.93,1.07); top=(L[0]+L[4])/2*k; xa=x0*k-r.uniform(0,2.5)*sp*k; h=7*sp*k*s; dy=r.uniform(-.35,.35)*sp*k
        W=int((x1*k-xa+r.uniform(0,2)*sp*k)/(sp*k*s)*PPS); sc=PPS*2/(sp*k*s)
        M=np.float32([[sc,0,-xa*sc],[0,sc,-(top-h/2+dy)*sc]]); st=cv2.warpAffine(im,M,(W*2,HP*2),flags=cv2.INTER_AREA if sc<1 else cv2.INTER_LINEAR,borderValue=255)
        labs=[((x*k-xa)*sc/2,n,d) for x,n,d in lab]
        plain=[l for l in labs if l[2]>0 and NUM[l[1]] not in("C","cut") and "+" not in NUM[l[1]]]
        if len(plain)>1 and r.random()<float(os.environ.get("PAIR",".15")):   # amalgama: dos compases seguidos, 6/8 3/4 o 6/8 + 3/4
            A,B=r.sample(plain,2); half=lambda l:int((1.05+.55*(int(NUM[l[1]])>9))*PPS*2/s*r.uniform(1.,1.12))
            ha,hb=half(A),half(B); xa_,xb_=int(2*A[0]),int(2*B[0]); patch=st[:,max(0,xb_-hb):xb_+hb].copy(); plus=r.random()<.4; gap=int(PPS*2/s*(r.uniform(1.3,2.2) if plus else r.uniform(-.1,.7))); cut_=xa_+ha
            if patch.shape[1]==2*hb and 4<cut_<st.shape[1]-4:
                col=st[:,max(0,xa_-ha-3):max(1,xa_-ha-1)].min(1) if False else np.median(st[:,cut_-2:cut_+2],1)
                mid_=np.full((st.shape[0],max(0,gap)),255,np.uint8)
                for j in range(5):
                    yy=int(round(HP-dy*sc+(j-2)*PPS*2/s)); mid_[max(0,yy-1):yy+1]=0
                if plus and gap>14:
                    cy=int(HP-dy*sc); cxm=gap//2; a=int(PPS*.62/s*r.uniform(.8,1.2)); mid_[cy-a:cy+a,cxm-1:cxm+1]=0; mid_[cy-1:cy+1,cxm-a:cxm+a]=0
                if gap<0: patch=patch[:,-gap:]
                ins=np.concatenate([mid_,patch],1); w_=ins.shape[1]; st=np.concatenate([st[:,:cut_],ins,st[:,cut_:]],1); W=st.shape[1]//2; st=st[:,:W*2]
                labs=[(x+(w_/2 if 2*x>cut_ else 0),n,d) for x,n,d in labs]+[((cut_+gap+hb)/2,B[1],B[2])]
        elif serif() and labs and r.random()<.22:                       # cifras de otro tipo de letra: grabados antiguos
            f=r.choice(serif())
            for q,(x,n,d) in enumerate(labs):
                if d==0 or NUM[n] in("C","cut"): continue
                wd=int(26*(1+.45*max(0,len(NUM[n])-1))); bg=255
                a=int(max(0,2*x-wd)); b=int(min(st.shape[1],2*x+wd)); st[:,a:b]=255
                yt=HP-dy*sc*1
                for j in range(5): yy=int(round(HP-dy*sc+(j-2)*PPS*2/s)); st[max(0,yy-1):yy+1,a:b]=0
                pim=Image.fromarray(st); dr=ImageDraw.Draw(pim)
                for txt,cy in((NUM[n],-1),(DEN[d],1)):
                    fs=int(PPS*2*2.65*r.uniform(.9,1.08)); ft=ImageFont.truetype(f,fs); dr.text((2*x,HP-dy*sc+cy*PPS*2/s),txt,font=ft,fill=0,anchor="mm")
                st=np.array(pim)
        st=degrade(st,r,rs); st=cv2.resize(st,(st.shape[1]//2,HP),interpolation=cv2.INTER_AREA); out.append((st,labs))
    return out
if __name__=="__main__":
    import multiprocessing as mp
    n0,n1,o=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
    def job(s):
        try: return sample(s)
        except Exception as e: return repr(e)
    with mp.get_context("fork").Pool(int(sys.argv[4])) as p: R=p.map(job,range(n0,n1),chunksize=20)
    print(len([x for x in R if isinstance(x,str)]),[x for x in R if isinstance(x,str)][:3]); D=[y for x in R if isinstance(x,list) for y in x]; print(len(D),len(serif())); pickle.dump(D,open(o,"wb"))

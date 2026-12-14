import re,base64,io,sys
from fontTools.ttLib import TTFont
from fpdf import FPDF
import verovio,pathlib; css=(pathlib.Path(verovio.__file__).parent/"data"/"Leland.css").read_text()
f=TTFont(io.BytesIO(base64.b64decode(re.search(r"base64,([A-Za-z0-9+/=]+)",css).group(1)))); f.flavor=None
for n in f["name"].names: n.string="Leland"
f.save("Leland.otf")
p=FPDF(unit="pt",format=(595,842)); p.add_page(); p.add_font("Leland",fname="Leland.otf"); sp=5.0
C=lambda c,x,y:(p.set_font("Leland",size=sp*4),p.text(x,y,chr(c)))
def system(y,time,groups):
    """una voz en corcheas sueltas; groups = corcheas por compás"""
    p.set_line_width(.5)
    for k in range(5): p.line(50,y+k*sp,520,y+k*sp)
    C(0xE050,55,y+3*sp); x=80
    for n,d in time:
        if n=="+": C(0xE08C,x,y+2*sp); x+=12; continue
        w=0
        for ch in n:
            C(0xE08C if ch=="+" else 0xE080+int(ch),x+w,y+sp); w+=9 if ch!="+" else 8
        C(0xE080+int(d),x+(w-9)/2,y+3*sp); x+=w+4
    x+=8; step=(500-x)/sum(groups)
    for g in groups:
        for i in range(g):
            yy=y+2.5*sp+(i%3)*sp/2; C(0xE0A4,x,yy); p.set_line_width(.6); p.line(x+5.6,yy-1,x+5.6,yy-17.5); C(0xE240,x+5.3,yy-17.5); x+=step
        p.set_line_width(.8); p.line(x-3,y,x-3,y+4*sp)
system(80,[("3+2","8")],[5,5]); system(160,[("6","8"),("+",""),("3","4")],[12]); system(240,[("7","8")],[7,7])
p.output("aditivos.pdf")
p=FPDF(unit="pt",format=(595,842)); p.add_page(); p.add_font("Leland",fname="Leland.otf")
system(80,[],[6,6]); system(160,[],[6,6]); p.output("sin_compas.pdf")
p=FPDF(unit="pt",format=(595,842)); p.add_page(); p.add_font("Leland",fname="Leland.otf")
system(80,[("6","8"),("3","4")],[6,6]); system(160,[],[6,6]); system(240,[("2","4")],[4,4]); p.output("amalgama.pdf")

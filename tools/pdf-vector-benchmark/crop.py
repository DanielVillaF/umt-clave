"""Recorta el compás N (todo el sistema) de un PDF para revisarlo: python crop.py obra.pdf N salida.png"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core import pdf_vector as pv
import pypdfium2 as pdfium

pdf, n, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
pages = pv.load_pages(pdf)
b = pv.Builder(pages)
b.build()
k = 0
for sysm in b.r.vs.systems:
    st = sysm[0]
    nb = len(st.barlines)
    if k + nb >= n:
        i = n - k - 1
        xa = st.barlines[i - 1][0] if i > 0 else st.x0
        xb = st.barlines[i][0]
        doc = pdfium.PdfDocument(pdf)
        img = doc[st.page].render(scale=3).to_pil()
        sp = st.sp
        img.crop((int((xa - 4 * sp) * 3), int((sysm[0].top - 7 * sp) * 3), int((xb + 4 * sp) * 3),
                  int((sysm[-1].bottom + 7 * sp) * 3))).save(out)
        break
    k += nb

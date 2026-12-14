"""Banco OMR: partituras de verdad conocida → PDF limpio (300 ppp) + 'escaneo' degradado."""
import sys, io, random
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "src"))
from music21 import corpus, stream
from music21.musicxml.m21ToXml import GeneralObjectExporter
from PIL import Image, ImageFilter
import numpy as np
from partituras.core import open_document, Renderer, export

def first_measures(score, n):
    s = score.measures(1, n)
    return s

pieces = {
    "melodia": corpus.parse("essenFolksong/altdeu10", number=1),
    "coral": corpus.parse("bach/bwv66.6"),
    "piano": first_measures(corpus.parse("joplin/maple_leaf_rag"), 8),
}
for name, sc in pieces.items():
    xml = GeneralObjectExporter(sc).parse().decode()
    open(f"gt/{name}.musicxml", "w").write(xml)
    doc = open_document(f"gt/{name}.musicxml"); r = Renderer(doc)
    pdf = export(doc, "pdf", f"in/{name}_limpio.pdf", r)
    pages = r.pages
    # PNG 300 ppp de la página 1 (lo que vería un OMR que lee el PDF)
    from partituras.core.pagedoc import PageDoc
    pd = PageDoc(pdf)
    png = Image.open(io.BytesIO(pd.png(1, 2480))).convert("L")   # A4 a 300 ppp = 2480 px de ancho
    png.save(f"in/{name}_limpio.png")
    # Escaneo degradado: giro 0,8°, desenfoque, ruido, contraste bajo, JPEG calidad 60
    random.seed(1); np.random.seed(1)
    img = png.rotate(0.8, resample=Image.BICUBIC, expand=False, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(0.9))
    a = np.asarray(img).astype(np.float32)
    a = 30 + a * (215 / 255)                              # papel gris y tinta no negra pura
    a += np.random.normal(0, 9, a.shape)                    # ruido de escáner
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=60); img = Image.open(buf)
    img.save(f"in/{name}_escaneo.jpg", quality=95)
    print(f"{name}: {pages} página(s), {len(sc.parts)} parte(s), {len(list(sc.recurse().notes))} notas/acordes")

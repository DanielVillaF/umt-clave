"""Tests de las funciones nuevas: PDF/imagen, anotaciones, tempo, reproductor y API de la app."""
import io
import json
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader

from partituras.core import PageDoc, PageDocError, Renderer, export, open_document
from partituras.core import annotations as ann
from partituras.core.tempo import get_tempo, set_tempo

DATA = Path(__file__).parent / "data"
NOTES = {"version": 1, "pages": {"1": [
    {"t": "stroke", "tool": "pen", "color": "#C8323C", "w": 6, "pts": [[300, 700], [600, 760]]},
    {"t": "stroke", "tool": "marker", "color": "#F5D90A", "w": 34, "pts": [[300, 1300], [1800, 1300]]},
    {"t": "text", "color": "#2F6DB5", "size": 46, "x": 100, "y": 200, "text": "rit. <&>\nsegunda línea"},
]}}


@pytest.fixture
def score_pdf(tmp_path):
    s = open_document(DATA / "bach.mxl")
    return export(s, "pdf", tmp_path / "bach.pdf")


# ── PDF e imágenes ──────────────────────────────────
def test_pdf_is_real_a4(score_pdf):
    box = PdfReader(score_pdf).pages[0].mediabox
    assert (round(float(box.width)), round(float(box.height))) == (595, 842)


def test_open_pdf_and_render_png(score_pdf):
    d = open_document(score_pdf)
    assert isinstance(d, PageDoc) and d.pages == 1
    assert d.png(1, 400)[:8] == b"\x89PNG\r\n\x1a\n"
    assert d.png_data_url(1, 200).startswith("data:image/png;base64,")


def test_open_image(tmp_path, score_pdf):
    png = tmp_path / "foto.png"
    png.write_bytes(open_document(score_pdf).png(1, 600))
    d = open_document(png)
    assert d.pages == 1 and d.source_fmt == "image"


def test_corrupt_pdf(tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4 roto")
    with pytest.raises(PageDocError):
        open_document(tmp_path / "x.pdf")


def test_pagedoc_only_exports_pdf(tmp_path, score_pdf):
    d = open_document(score_pdf)
    with pytest.raises(ValueError, match="solo se puede exportar a PDF"):
        export(d, "midi", tmp_path / "x.mid")


def test_pagedoc_annotations_burned_in(tmp_path, score_pdf):
    d = open_document(score_pdf)
    out = export(d, "pdf", tmp_path / "anotado.pdf", notes={"pages": {"1": [
        {"t": "text", "color": "#C8323C", "size": 18, "x": 60, "y": 100, "text": "dolce"}]}})
    page = PdfReader(out).pages[0]
    assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (595, 842)
    assert "dolce" in page.extract_text()


# ── Anotaciones ─────────────────────────────────────
def test_annotations_sidecar_roundtrip(tmp_path):
    src = tmp_path / "obra.mxl"
    src.write_bytes(b"x")
    assert ann.load(src) == {"version": 1, "pages": {}}
    p = ann.save(src, NOTES)
    assert p.name == "obra.mxl.anotaciones.json"
    assert ann.load(src)["pages"]["1"][2]["text"].startswith("rit.")
    assert ann.save(src, {"pages": {"1": []}}) is None and not p.exists()  # vacío → se borra


def test_annotations_corrupt_sidecar(tmp_path):
    src = tmp_path / "obra.mxl"
    ann.sidecar(src).write_text("{no es json")
    assert ann.load(src) == {"version": 1, "pages": {}}


def test_annotation_svg_escapes_and_uses_inline_style():
    svg = ann.svg_elements(NOTES["pages"]["1"])
    assert "&lt;&amp;&gt;" in svg and "<&>" not in svg
    assert "stroke:#C8323C" in svg and "stroke-opacity:0.35" in svg
    assert svg.count("<tspan") == 2


def test_annotation_svg_rejects_bad_color():
    svg = ann.svg_elements([{"t": "stroke", "color": "red;}<script>", "w": 2, "pts": [[0, 0], [1, 1]]}])
    assert "<script>" not in svg and "stroke:#000" in svg


def test_score_pdf_with_annotations(tmp_path):
    s = open_document(DATA / "bach.mxl")
    out = export(s, "pdf", tmp_path / "a.pdf", notes=NOTES)
    assert "segunda" in PdfReader(out).pages[0].extract_text()


# ── Tempo ───────────────────────────────────────────
def test_tempo_insert_and_scale():
    s = open_document(DATA / "bach.musicxml")
    xml = set_tempo(s.musicxml(), 60)
    assert get_tempo(xml) == 60
    xml2 = set_tempo(xml, 90)
    assert get_tempo(xml2) == 90 and "<per-minute>90</per-minute>" in xml2


def test_tempo_changes_playback_duration():
    s = open_document(DATA / "bach.mxl")
    d96 = Renderer(s).playback()["duration"]
    s.replace_musicxml(set_tempo(s.musicxml(), 48))
    pb = Renderer(s).playback()
    assert pb["tempo"] == 48 and abs(pb["duration"] - d96 * 2) < 50


def test_tempo_on_abc_converts_to_musicxml():
    s = open_document(DATA / "tune.abc")
    s.replace_musicxml(set_tempo(s.musicxml(), 140))
    assert s.vrv_fmt == "musicxml" and Renderer(s).playback()["tempo"] == 140


@pytest.mark.parametrize("bpm", [0, 5, 1000])
def test_tempo_out_of_range(bpm):
    with pytest.raises(ValueError):
        set_tempo(open_document(DATA / "bach.musicxml").musicxml(), bpm)


# ── Reproductor ─────────────────────────────────────
def test_playback_events_match_svg_ids():
    r = Renderer(open_document(DATA / "bach.mxl"))
    pb = r.playback()
    assert len(pb["notes"]) > 100 and len(pb["measures"]) >= 9
    svg = r.svg(1)
    n = pb["notes"][0]
    assert f'id="{n["id"]}"' in svg and 0 < n["p"] < 128 and n["d"] > 0
    assert pb["notes"] == sorted(pb["notes"], key=lambda x: x["t"])


# ── API de la app (ventana simulada) ────────────────
class FakeWindow:
    title = ""

    def __init__(self, answer):
        self.answer = answer

    def create_file_dialog(self, *a, **k):
        return self.answer


@pytest.fixture
def api(tmp_path):
    pytest.importorskip("webview")
    from partituras.app import Api
    a = Api()
    a.bind(FakeWindow(str(tmp_path / "salida.pdf")))
    return a


def test_api_flow_score(api, tmp_path):
    src = tmp_path / "bach.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    meta = api.open_path(str(src))
    assert meta["kind"] == "score" and meta["pages"][0] == {"w": 2100, "h": 2970}
    assert "svg" in api.page(1)
    assert api.save_annotations(NOTES)["saved"].endswith(".anotaciones.json")
    assert api.set_tempo(70)["tempoEdited"] is True
    assert api.playback()["tempo"] == 70
    r = api.export_dialog("pdf")
    assert Path(r["path"]).exists() and "segunda" in PdfReader(r["path"]).pages[0].extract_text()
    # Reabrir recupera las anotaciones guardadas
    assert api.open_path(str(src))["annotations"]["pages"]["1"][0]["color"] == "#C8323C"


def test_api_flow_pdf(api, score_pdf):
    meta = api.open_path(str(score_pdf))
    assert meta["kind"] == "pages" and [o["id"] for o in meta["outputs"]] == ["pdf"]
    assert api.page(1)["img"].startswith("data:image/png")
    assert "error" in api.playback() and "error" in api.set_tempo(100)


def test_api_open_error(api, tmp_path):
    (tmp_path / "x.mscz").write_bytes(b"x")
    assert "MuseScore" in api.open_path(str(tmp_path / "x.mscz"))["error"]


def _glyph_png(family: str) -> bytes:
    import cairosvg
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120">'
           f'<text x="20" y="90" font-family="{family}" font-size="80">\ueca5</text></svg>')
    return cairosvg.svg2png(bytestring=svg.encode())


@pytest.mark.skipif(sys.platform == "win32", reason="en Windows el PDF no depende de esto (ver smufl.py)")
def test_pdf_tempo_glyph_has_smufl_font(tmp_path, monkeypatch):
    """Regresión: la figura de «♩ = 60» salía como «NO GLYPH» en el PDF (cairo no lee @font-face).
    Discriminante: con Leipzig registrada, el símbolo se dibuja distinto que con una fuente
    inexistente; sin registrar, cairo usa el mismo sustituto en ambos casos."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    from partituras.core import fonts
    monkeypatch.setattr(fonts, "_done", False)
    s = open_document(DATA / "bach.mxl")
    s.replace_musicxml(set_tempo(s.musicxml(), 60))
    export(s, "pdf", tmp_path / "t.pdf")
    assert fonts._done and list((tmp_path / "cache").rglob("Leipzig.otf"))
    assert _glyph_png("Leipzig") != _glyph_png("NoExisteEstaFuente")


def test_ui_script_syntax(tmp_path):
    """Regresión: un reemplazo de texto metió CSS dentro del <script> y la app no arrancaba.
    Comprueba la sintaxis del JS de la interfaz con Node (si está instalado)."""
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("Node no está instalado")
    html = (Path(__file__).parents[1] / "src/partituras/ui/index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 2      # el del tema, antes de pintar, y la interfaz
    for i, js in enumerate(scripts):
        (tmp_path / f"ui{i}.mjs").write_text(js, encoding="utf-8")
        r = subprocess.run([node, "--check", str(tmp_path / f"ui{i}.mjs")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_ui_assets_present():
    ui = Path(__file__).parents[1] / "src/partituras/ui"
    for f in ["vendor/spessasynth.js", "vendor/spessasynth_processor.min.js", "sounds/GeneralUserGS.sf3",
              "sounds/LICENSE-GeneralUserGS.txt", "vendor/LICENSE-spessasynth.txt", "fonts/OFL-Jakarta.txt", "fonts/jakarta-var.woff2"]:
        assert (ui / f).exists(), f
    assert (ui / "sounds/GeneralUserGS.sf3").read_bytes()[8:12] == b"sfbk"


def test_pdfium_is_thread_safe_under_stress(tmp_path):
    """Regresión: PDFium no admite hilos simultáneos. Antes, las páginas temporales se liberaban desde
    cualquier hilo y el reconocimiento leía el PDF sin cerrojo → memoria corrupta y abortos aleatorios.
    Con el código anterior este estrés abortaba el proceso 3 de 3 veces; se ejecuta en un subproceso
    para detectar la caída sin tumbar pytest."""
    import subprocess
    import sys
    from music21 import corpus
    from music21.musicxml.m21ToXml import GeneralObjectExporter
    src = tmp_path / "rag.musicxml"
    src.write_text(GeneralObjectExporter(corpus.parse("joplin/maple_leaf_rag").measures(1, 40)).parse().decode())
    pdf = export(open_document(src), "pdf", tmp_path / "rag.pdf")   # 2 páginas
    script = f"""
import gc, sys, threading, tempfile
from pathlib import Path
sys.path.insert(0, {str(Path(__file__).parents[1] / "src")!r})
from partituras.core import open_document
from partituras.core.omr import _page_images
pdf = {str(pdf)!r}
docs = [open_document(pdf) for _ in range(3)]
def render(d):
    for i in range(60): d.png(1 + i % 2, 900)
def churn():
    for i in range(60):
        d = open_document(pdf); d.png(2, 400); del d
        if i % 5 == 0: gc.collect()
def raster():
    for _ in range(10):
        with tempfile.TemporaryDirectory() as t: _page_images(Path(pdf), Path(t))
ts = ([threading.Thread(target=render, args=(d,)) for d in docs] + [threading.Thread(target=churn) for _ in range(3)]
      + [threading.Thread(target=raster) for _ in range(2)])
[t.start() for t in ts]; [t.join() for t in ts]
print("OK")
"""
    r = subprocess.run([sys.executable, "-X", "faulthandler", "-c", script], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0 and "OK" in r.stdout, (r.returncode, r.stderr[-1500:])


def test_tempo_glyph_is_drawn_as_vector_in_pdf():
    """La figura de «♩ = 60» va al PDF como trazado: no depende de fuentes del sistema (Windows)."""
    from partituras.core.smufl import glyphs_to_paths
    s = open_document(DATA / "bach.mxl")
    s.replace_musicxml(set_tempo(s.musicxml(), 60))
    svg = Renderer(s).svg(1)
    assert "\ueca5" in svg
    out = glyphs_to_paths(svg)
    assert "\ueca5" not in out and 'transform="scale(1,-1)" d="M203 126' in out
    assert ">60</tspan>" in out and "<tspan dx=" in out   # el resto del texto sigue, desplazado
    import xml.etree.ElementTree as ET
    ET.fromstring(out)   # sigue siendo SVG válido

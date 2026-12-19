"""Recientes, miniaturas, guardar / guardar como / cerrar / salir y formas en anotaciones."""
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfReader

from partituras.core import annotations as ann
from partituras.core import open_document, recent, thumbs
from partituras.core.export import export
from partituras.core.tempo import get_tempo

DATA = Path(__file__).parent / "data"


# ── Recientes ───────────────────────────────────────
def test_recent_order_pin_remove(tmp_path):
    files = []
    for i in range(3):
        f = tmp_path / f"o{i}.mxl"
        f.write_bytes(b"x")
        files.append(f)
        recent.add(f, "mxl", 1)
    names = [e["name"] for e in recent.list_items()]
    assert names == ["o2.mxl", "o1.mxl", "o0.mxl"]           # el último abierto, primero
    recent.set_pinned(str(files[0].resolve()), True)
    items = recent.list_items()
    assert items[0]["name"] == "o0.mxl" and items[0]["pinned"]  # fijado arriba
    recent.add(files[0], "mxl", 1)
    assert recent.list_items()[0]["pinned"]                   # reabrir no lo desfija
    recent.remove(str(files[1].resolve()))
    assert "o1.mxl" not in [e["name"] for e in recent.list_items()]
    recent.clear(keep_pinned=True)
    assert [e["name"] for e in recent.list_items()] == ["o0.mxl"]


def test_recent_missing_and_limit(tmp_path):
    for i in range(recent.MAX + 5):
        recent.add(tmp_path / f"f{i}.mxl", "mxl", 1)  # no existen
    items = recent.list_items()
    assert len(items) == recent.MAX and not any(e["exists"] for e in items)


def test_recent_corrupt_file_is_ignored():
    f = recent._file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{basura")
    assert recent.list_items() == []


# ── Miniaturas ──────────────────────────────────────
def test_thumbnail_score_and_cache_invalidation(tmp_path):
    from partituras.core import Renderer
    src = tmp_path / "bach.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    doc = open_document(src)
    assert thumbs.cached(src) is None
    out = thumbs.make(src, doc, Renderer(doc))
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert thumbs.cached(src).startswith("data:image/png;base64,")
    ann.save(src, {"pages": {"1": [{"t": "rect", "color": "#C8323C", "w": 6, "x": 100, "y": 100, "width": 500, "height": 300}]}})
    assert thumbs.cached(src) is None  # las anotaciones cambiaron → miniatura nueva


def test_thumbnail_pdf(tmp_path):
    pdf = export(open_document(DATA / "bach.mxl"), "pdf", tmp_path / "b.pdf")
    doc = open_document(pdf)
    assert thumbs.make(pdf, doc).exists()


# ── Formas ──────────────────────────────────────────
SHAPES = [
    {"t": "line", "color": "#C8323C", "w": 6, "x1": 200, "y1": 200, "x2": 900, "y2": 200, "arrow": True},
    {"t": "rect", "color": "#2F6DB5", "w": 6, "x": 300, "y": 600, "width": 800, "height": 300, "fill": True},
    {"t": "ellipse", "color": "#2E8B57", "w": 6, "cx": 1500, "cy": 1500, "rx": 300, "ry": 150},
]


def test_shapes_svg():
    svg = ann.svg_elements(SHAPES)
    assert svg.count("<line") == 1 and "<polygon" in svg and "<rect" in svg and "<ellipse" in svg
    assert "fill-opacity:0.18" in svg  # el rectángulo va relleno
    # La línea de la flecha se acorta para que su extremo redondeado no asome por la punta
    assert 'x2="900.0"' not in svg.split("<polygon")[0]


def test_arrow_head_geometry():
    pts = ann.arrow_head(0, 0, 100, 0, 6)
    assert pts[0] == (100, 0) and pts[1][0] < 100 and pts[1][1] == -pts[2][1]


NEW_SHAPES = [
    {"t": "line", "color": "#2f6db5", "w": 6, "x1": 100, "y1": 100, "x2": 500, "y2": 100, "arrow": True, "arrow2": True},
    {"t": "rect", "color": "#c8323c", "w": 6, "x": 100, "y": 300, "width": 400, "height": 120, "fill": True, "hl": True},
    {"t": "brace", "color": "#3b3b3b", "w": 6, "x": 600, "y": 200, "width": 60, "height": 400, "dir": "r"},
    {"t": "bracket", "color": "#3b3b3b", "w": 6, "x": 100, "y": 700, "width": 400, "height": 50, "dir": "u"},
]


def test_new_shapes_svg():
    svg = ann.svg_elements(NEW_SHAPES)
    assert svg.count("<polygon") == 2  # flecha doble: una punta en cada extremo
    line = svg.split("<line")[1].split("/>")[0]
    assert 'x1="100.0"' not in line and 'x2="500.0"' not in line  # la línea se acorta por los dos lados
    hl = svg.split("<rect")[1].split("/>")[0]
    assert "fill-opacity:0.3" in hl and "stroke:none" in hl  # resaltado: sin borde
    assert svg.count("<path") == 2
    # Una forma de una versión más nueva no rompe la exportación
    assert ann.svg_elements([{"t": "nube", "x": 1}]) == ""


@pytest.mark.parametrize("d, axis, back", [("r", 0, 660), ("l", 0, 600), ("d", 1, 600), ("u", 1, 200)])
def test_brace_points_back_side(d, axis, back):
    """El lomo (la punta de la llave) queda en el lado que dice «dir», y la forma no se sale de su caja."""
    box = {"t": "brace", "x": 600, "y": 200, "width": 60 if d in "rl" else 400, "height": 400 if d in "rl" else 400, "dir": d}
    if d in "ud":
        box.update(x=100, height=400, width=400)
    pts = ann.bracket_points(box)
    vals = [p[axis] for p in pts]
    far = max(vals, key=lambda v: abs(v - (vals[0])))
    assert abs(far - back) < 1e-6
    assert pts[0][axis] == pts[-1][axis]  # los dos extremos, en el lado abierto
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    assert min(xs) >= box["x"] - 1e-6 and max(xs) <= box["x"] + box["width"] + 1e-6
    assert min(ys) >= box["y"] - 1e-6 and max(ys) <= box["y"] + box["height"] + 1e-6


def test_bracket_points():
    pts = ann.bracket_points({"t": "bracket", "x": 0, "y": 0, "width": 20, "height": 100, "dir": "l"})
    assert pts == [(20, 0), (0, 0), (0, 100), (20, 100)]  # «[»: el lado cerrado a la izquierda


def test_shapes_in_exported_pdf(tmp_path):
    out = export(open_document(DATA / "bach.mxl"), "pdf", tmp_path / "s.pdf", notes={"pages": {"1": SHAPES + NEW_SHAPES}})
    assert PdfReader(out).pages[0].mediabox.width > 590


# ── Guardar / Guardar como / Cerrar / Salir (API con ventana simulada) ──
class FakeWindow:
    title = ""

    def __init__(self, answer=None):
        self.answer, self.destroyed, self.js = answer, False, []

    def create_file_dialog(self, *a, **k):
        return self.answer

    def destroy(self):
        self.destroyed = True

    def evaluate_js(self, code):
        self.js.append(code)


@pytest.fixture
def api():
    pytest.importorskip("webview")
    from partituras.app import Api
    a = Api()
    a.bind(FakeWindow())
    return a


def test_save_in_place_with_backup(api, tmp_path):
    src = tmp_path / "obra.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    original = src.read_bytes()
    api.open_path(str(src))
    assert api.save()["note"]                     # sin cambios: no escribe nada
    api.set_tempo(72)
    assert api.is_dirty() and api._window.title.startswith("• ")
    r = api.save()
    assert Path(r["backup"]).read_bytes() == original and not api.is_dirty()
    assert not api._window.title.startswith("• ")
    with zipfile.ZipFile(src) as z:  # sigue siendo un MXL válido, con el tempo nuevo
        xml = z.read("score.musicxml").decode()
    assert get_tempo(xml) == 72
    api.set_tempo(80)
    api.save()
    assert Path(r["backup"]).read_bytes() == original  # la copia de seguridad es la del original


def test_save_non_musicxml_needs_save_as(api, tmp_path):
    src = tmp_path / "tune.abc"
    src.write_text((DATA / "tune.abc").read_text())
    api.open_path(str(src))
    api.set_tempo(100)
    assert api.save() == {"needsSaveAs": True}
    assert src.read_text() == (DATA / "tune.abc").read_text()  # el ABC no se toca


def test_save_as_moves_work_and_annotations(api, tmp_path):
    src = tmp_path / "tune.abc"
    src.write_text((DATA / "tune.abc").read_text())
    api.open_path(str(src))
    api.save_annotations({"pages": {"1": SHAPES}})
    api.set_tempo(90)
    api._window.answer = str(tmp_path / "nueva")
    r = api.save_as()
    target = tmp_path / "nueva.mxl"
    assert r["saved"] == str(target) and target.exists()
    assert ann.load(target)["pages"]["1"][0]["t"] == "line"
    assert r["meta"]["file"] == "nueva.mxl" and not api.is_dirty()
    assert recent.list_items()[0]["name"] == "nueva.mxl"


def test_pdf_save_is_a_noop(api, tmp_path):
    pdf = export(open_document(DATA / "bach.mxl"), "pdf", tmp_path / "b.pdf")
    api.open_path(str(pdf))
    assert "note" in api.save() and "error" in api.save_as()


def test_quit_and_closing_flow(api, tmp_path):
    src = tmp_path / "obra.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    api.open_path(str(src))
    api.set_tempo(70)
    assert api.quit() == {"dirty": True}           # con cambios no sale sin confirmar
    assert api.on_closing() is False               # la ✕ de la ventana tampoco
    import time
    time.sleep(0.1)
    assert any("requestQuit" in c for c in api._window.js)
    assert api.quit(force=True)["quitting"]
    time.sleep(0.1)
    assert api._window.destroyed and api.on_closing() is True


def test_close_doc_and_recents_api(api, tmp_path):
    src = tmp_path / "obra.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    api.open_path(str(src))
    assert api.recent_list()[0]["path"] == str(src.resolve())
    assert api.close_doc()["closed"] and api.page(1) == {}
    assert api.recent_pin(str(src.resolve()), True)[0]["pinned"]
    assert api.recent_remove(str(src.resolve())) == []


def test_recent_order_with_a_coarse_clock(monkeypatch, tmp_path):
    """En Windows dos aperturas seguidas pueden tener la misma hora: el último abierto va primero."""
    from partituras.core import recent
    monkeypatch.setattr(recent.time, "time", lambda: 1000.0)
    for i in range(4):
        recent.add(tmp_path / f"o{i}.mxl", "musicxml", 1)
    assert [e["name"] for e in recent.list_items()] == ["o3.mxl", "o2.mxl", "o1.mxl", "o0.mxl"]

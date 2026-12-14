import threading
import zipfile
from pathlib import Path

import pytest

from partituras.core import OUTPUT, LoadError, Renderer, UnsupportedFormat, export, load

DATA = Path(__file__).parent / "data"
INPUTS = ["bach.musicxml", "bach.mxl", "bach.mid", "tune.abc"]


@pytest.mark.parametrize("name", INPUTS)
def test_load_and_render(name):
    s = load(DATA / name)
    r = Renderer(s)
    assert r.pages >= 1
    assert r.svg(1).lstrip().startswith("<svg")


@pytest.mark.parametrize("name", INPUTS)
@pytest.mark.parametrize("fmt", list(OUTPUT))
def test_every_export(tmp_path, name, fmt):
    out = export(load(DATA / name), fmt, tmp_path / "out")
    assert out.exists() and out.stat().st_size > 100
    magic = out.read_bytes()[:4]
    expected = {"pdf": b"%PDF", "midi": b"MThd", "mxl": b"PK\x03\x04", "sibelius": b"PK\x03\x04"}
    if fmt in expected:
        assert magic == expected[fmt]


def test_mxl_spec(tmp_path):
    out = export(load(DATA / "bach.musicxml"), "mxl", tmp_path / "x")
    with zipfile.ZipFile(out) as z:
        assert z.namelist()[0] == "mimetype"
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert "META-INF/container.xml" in z.namelist()


def test_roundtrip_mei(tmp_path):
    mei = export(load(DATA / "bach.musicxml"), "mei", tmp_path / "b")
    assert Renderer(load(mei)).pages >= 1
    assert "<score-partwise" in load(mei).musicxml()


def test_renderer_in_worker_thread():
    """Regresión: Verovio pierde la ruta de fuentes fuera del hilo principal."""
    s, res = load(DATA / "bach.mxl"), {}
    t = threading.Thread(target=lambda: res.update(pages=Renderer(s).pages))
    t.start()
    t.join()
    assert res["pages"] >= 1


@pytest.mark.parametrize("name,exc", [("x.mscz", UnsupportedFormat), ("x.sib", UnsupportedFormat),
                                      ("x.docx", UnsupportedFormat)])
def test_unsupported(tmp_path, name, exc):
    (tmp_path / name).write_bytes(b"x")
    with pytest.raises(exc):
        load(tmp_path / name)


def test_corrupt_mxl(tmp_path):
    (tmp_path / "bad.mxl").write_bytes(b"no soy un zip")
    with pytest.raises(LoadError):
        load(tmp_path / "bad.mxl")


@pytest.mark.parametrize("name", INPUTS)
def test_svg_has_no_use_elements(name):
    """Regresión: algunos motores web ignoran el transform de <use> → glifos apilados en el origen."""
    svg = Renderer(load(DATA / name)).svg(1)
    assert "<use" not in svg
    assert 'transform="translate(' in svg


def test_comma_decimal_locale():
    """Regresión: con locale es_ES Verovio escribía "scale(0,72, 0,72)" → SVG inválido."""
    import locale
    import re
    try:
        prev = locale.setlocale(locale.LC_NUMERIC)
        locale.setlocale(locale.LC_NUMERIC, "es_ES.UTF-8")
    except locale.Error:
        pytest.skip("locale es_ES.UTF-8 no instalado")
    try:
        svg = Renderer(load(DATA / "bach.mxl")).svg(1)
    finally:
        locale.setlocale(locale.LC_NUMERIC, prev)
    assert not re.search(r"\(\s*-?\d+,\d+\s*,", svg), "números con coma decimal en el SVG"
    assert locale.setlocale(locale.LC_NUMERIC) == prev


def test_file_dialog_filter_is_valid():
    """Regresión: pywebview rechaza filtros con extensiones separadas por espacios."""
    webview_util = pytest.importorskip("webview.util")
    from partituras.core.formats import INPUT
    webview_util.parse_file_type("Partituras (" + ";".join(f"*{e}" for e in INPUT) + ")")

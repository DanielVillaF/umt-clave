"""Lectura exacta de PDF vectoriales (MuseScore 3.6, fuente Leland) frente a la partitura de origen."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data" / "vector"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "pdf-vector-benchmark"))

pdfium = pytest.importorskip("pypdfium2")


def _read(name):
    from partituras.core import pdf_vector as pv
    res = pv.read(DATA / f"{name}.pdf")
    assert res is not None, "debería leerse como PDF vectorial"
    return res


@pytest.mark.parametrize("name,min_f1", [("coral", 0.99), ("piano", 0.95), ("cambios", 0.9)])
def test_notes_match_reference(name, min_f1):
    from bench import compare
    res = _read(name)
    r = compare(res.musicxml, DATA / f"{name}.ref.musicxml")
    assert r["parts"][0] == r["parts"][1]
    assert r["measures"][0] == r["measures"][1]
    assert r["time_ok"] == 1.0
    assert r["key_ok"] >= 0.98
    assert r["stems"] >= 0.98
    assert r["f1"] >= min_f1, r


def test_meter_changes_and_system_breaks():
    res = _read("cambios")
    root = ET.fromstring(res.musicxml)
    times = {f"{t.findtext('beats')}/{t.findtext('beat-type')}" for t in root.iter("time")}
    assert len(times) >= 4                      # la pieza cambia de compás muchas veces
    assert root.find(".//software").text == "Partituras OMR"   # el render respeta los saltos originales
    assert root.find(".//print[@new-system='yes']") is not None


def test_piano_is_one_part_with_two_staves():
    res = _read("piano")
    root = ET.fromstring(res.musicxml)
    assert len(root.findall("part")) == 1
    assert root.findtext(".//staves") == "2"
    stems = {n.findtext("stem") for n in root.iter("note") if n.find("stem") is not None}
    assert stems == {"up", "down"}


def test_scanned_or_plain_pdf_is_not_vector(tmp_path):
    """Un PDF sin fuente musical (p. ej. escaneado) no se lee así: se usa el OMR por imagen."""
    from PIL import Image

    from partituras.core import pdf_vector as pv
    img = Image.new("RGB", (600, 800), "white")
    p = tmp_path / "escaneo.pdf"
    img.save(p)
    assert pv.read(p) is None


def test_recognize_uses_vector_reader_without_homr(monkeypatch):
    """omr.recognize no necesita el motor de imagen para un PDF vectorial (ni descargar modelos)."""
    from partituras.core import omr
    monkeypatch.setattr(omr, "available", lambda: False)
    res = omr.recognize(DATA / "coral.pdf")
    assert "Lectura exacta" in res.warnings[0]
    assert "<part " in res.musicxml or "<part id" in res.musicxml


def test_additive_and_summed_meters():
    """3+2/8, 6/8 + 3/4 (un compás que es la suma de dos) y 7/8, con los compases completos."""
    res = _read("aditivos")
    root = ET.fromstring(res.musicxml)
    times = [[(b.text, t.text) for b, t in zip(e.findall("beats"), e.findall("beat-type"))]
             for e in root.iter("time")]
    assert times == [[("3+2", "8")], [("6", "8"), ("3", "4")], [("7", "8")]]
    assert res.ok_ratio == 1.0


def test_score_without_time_signature():
    """Sin cifra en el PDF: se deduce de lo que duran los compases (6 corcheas) y no se dibuja ninguna."""
    res = _read("sin_compas")
    times = list(ET.fromstring(res.musicxml).iter("time"))
    assert len(times) == 1 and times[0].get("print-object") == "no"
    assert (times[0].findtext("beats"), times[0].findtext("beat-type")) == ("3", "4")
    assert res.ok_ratio == 1.0


def test_alternating_meters():
    """«6/8 3/4» juntos: un compás de cada; las dos primeras cifras se ven y las demás solo cuentan."""
    res = _read("amalgama")
    times = [(t.findtext("beats"), t.findtext("beat-type"), t.get("print-object"))
             for t in ET.fromstring(res.musicxml).iter("time")]
    assert times == [("6", "8", None), ("3", "4", None), ("6", "8", "no"), ("3", "4", "no"), ("2", "4", None)]
    assert res.ok_ratio == 1.0

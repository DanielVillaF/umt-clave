"""Partituras desde cero (core/newscore.py, etapa 4 de la 2.0): plantillas, hoja en blanco y asistente."""
import xml.etree.ElementTree as ET
from fractions import Fraction as F

import pytest

from partituras.core import newscore as NS
from partituras.core import notes as N


def tree(xml):
    return ET.fromstring(xml.split("\n", 1)[1].encode())


def names(root):
    return [sp.findtext("part-name") for sp in root.find("part-list").findall("score-part")]


def first_key(part):
    return part.find("measure").findtext("attributes/key/fifths")


@pytest.mark.parametrize("tid", [t["id"] for t in NS.TEMPLATES])
def test_every_template_is_valid_and_full(tid):
    """Cada plantilla: lo leen music21 y Verovio, cada compás de cada pentagrama está lleno y los ids son únicos."""
    import music21
    import verovio
    from partituras.core.render import RESOURCES
    xml = NS.create({"template": tid, "title": "Obra", "composer": "Autor"})
    root = tree(xml)
    t = NS.BY_ID[tid]
    assert len(root.findall("part")) == len(t["parts"])
    n = t.get("measures", 32)
    for pi, part in enumerate(root.findall("part")):
        ms = part.findall("measure")
        assert len(ms) == n
        for k in range(n):
            bar = N.Bar(root, pi, k)
            assert bar.length == 4, (tid, pi, k)                   # 4/4 por defecto
    ids = [e.get("id") for e in root.iter() if e.tag in ("note", "measure")]
    assert len(ids) == len(set(ids))
    s = music21.converter.parseData(xml, format="musicxml")
    assert s.metadata.composer == "Autor"
    tk = verovio.toolkit(False)
    tk.setResourcePath(RESOURCES)
    tk.setInputFrom("musicxml")
    assert tk.loadData(xml)
    svg = tk.renderToSVG(1)
    assert ">Obra<" in svg and ">Autor<" in svg


def test_repeated_instruments_are_numbered_and_named_ones_kept():
    root = tree(NS.create({"template": "banda"}))
    nm = names(root)
    assert nm[5:8] == ["Clarinete en Si♭ 1", "Clarinete en Si♭ 2", "Clarinete en Si♭ 3"]
    assert "Caja" in nm and "Bombo y platos" in nm and len(set(nm)) == len(nm)
    root = tree(NS.create({"template": "cuarteto"}))
    assert names(root) == ["Violín I", "Violín II", "Viola", "Violonchelo"]
    groups = root.find("part-list").findall("part-group")
    assert [g.get("type") for g in groups] == ["start", "stop"] and groups[0].findtext("group-symbol") == "bracket"


def test_key_is_concert_pitch_and_transposing_parts_write_theirs():
    root = tree(NS.create({"parts": [{"key": "flauta"}, {"key": "clarinete"}, {"key": "saxo_alto"}, {"key": "trompa"},
                                     {"key": "percusion"}], "fifths": -2}))
    keys = [first_key(p) for p in root.findall("part")]
    assert keys == ["-2", "0", "1", "-1", None]                    # Si♭ mayor: Do, Sol, Fa; la percusión, sin armadura


def test_time_pickup_tempo_and_title():
    xml = NS.create({"parts": [{"key": "piano"}], "time": "6/8", "fifths": 3, "mode": "minor", "measures": 8,
                     "pickup": "1/2", "tempo": 72, "tempo_text": "Andante", "title": "Barcarola"})
    root = tree(xml)
    m0 = root.find("part").find("measure")
    assert m0.get("implicit") == "yes" and N.Bar(root, 0, 0).length == F(1, 2)
    t = m0.find("attributes/time")
    assert (t.findtext("beats"), t.findtext("beat-type")) == ("6", "8")
    assert m0.findtext("attributes/key/mode") == "minor"
    me = root.find(".//metronome")
    assert me.findtext("beat-unit") == "quarter" and me.find("beat-unit-dot") is not None   # negra con puntillo
    assert me.findtext("per-minute") == "72" and root.find(".//direction/sound").get("tempo") == "108"
    assert root.findtext("work/work-title") == "Barcarola"
    last = root.find("part").findall("measure")[-1]
    assert last.find("barline/bar-style").text == "light-heavy"


@pytest.mark.parametrize("text,beats,symbol", [("C", ("4", "4"), "common"), ("C|", ("2", "2"), "cut"),
                                               ("3+2/8", ("3+2", "8"), None), ("7/8", ("7", "8"), None)])
def test_time_signatures(text, beats, symbol):
    root = tree(NS.create({"parts": [{"key": "pentagrama"}], "time": text, "measures": 2}))
    t = root.find(".//time")
    assert (t.findtext("beats"), t.findtext("beat-type")) == beats and t.get("symbol") == symbol


def test_amalgam_time():
    root = tree(NS.create({"parts": [{"key": "pentagrama"}], "time": "6/8+3/4", "measures": 2}))
    t = root.find(".//time")
    assert [x.text for x in t.findall("beats")] == ["6", "3"] and N.Bar(root, 0, 0).length == 6


@pytest.mark.parametrize("spec", [{}, {"parts": [{"key": "kazoo"}]}, {"template": "nada"},
                                  {"template": "piano", "measures": 0}, {"template": "piano", "measures": 9999},
                                  {"template": "piano", "fifths": 9}, {"template": "piano", "time": "4/5"},
                                  {"template": "piano", "time": "cuatro"}, {"template": "piano", "pickup": "x"}])
def test_bad_specs_give_a_clear_error(spec):
    with pytest.raises(N.NoteError):
        NS.create(spec)


def test_api_new_score_opens_unsaved_and_saves_where_asked(tmp_path):
    """Por la app: se abre sin guardar (no escribe nada ni con anotaciones), se escribe en ella y Ctrl+S pide dónde."""
    pytest.importorskip("webview")
    from partituras.app import Api

    class Win:
        title = ""

        def create_file_dialog(self, *a, **k):
            return str(tmp_path / "Mi obra.mxl")
    api = Api()
    api.bind(Win())
    meta = api.new_score({"template": "voz_piano", "title": "Mi obra", "fifths": 1})
    assert meta["kind"] == "score" and meta["isNew"] and meta["dirty"] and meta["name"] == "Mi obra"
    assert len(meta["parts"]) == 2 and "svg" in api.page(1)
    assert api.save_annotations({"version": 1, "pages": {"1": [{"t": "line"}]}})["saved"] is None
    assert api.save() == {"needsSaveAs": True}
    assert api.notes_begin()["ok"]
    rest = api._doc.tree().find("part").find("measure").find("note").get("id")
    r = api.note_edit("enter", {"id": rest, "step": "G", "type": "quarter", "dots": 0})
    assert "error" not in r and r["info"]["pitch"].startswith("Sol")
    r = api.save_as()
    assert r["saved"].endswith("Mi obra.mxl") and not r["meta"]["isNew"]
    assert (tmp_path / "Mi obra.mxl").exists()
    assert api.open_path(str(tmp_path / "Mi obra.mxl"))["parts"][0]["name"] == "Voz"
    assert "error" in api.new_score({"parts": []})


def test_templates_as_the_wizard_sends_them_back():
    """El asistente devuelve las partes de la plantilla tal cual (nombre None = el del instrumento, numerado)."""
    t = next(x for x in NS.templates() if x["id"] == "charanga")
    root = tree(NS.create({"parts": t["parts"]}))
    assert names(root)[2:4] == ["Trompeta en Si♭ 1", "Trompeta en Si♭ 2"] and names(root)[-1] == "Bombo y platos"


def test_blank_sheet_has_a_hidden_name():
    root = tree(NS.create({"template": "blanco"}))
    pn = root.find("part-list/score-part/part-name")
    assert pn.text == "Pentagrama" and pn.get("print-object") == "no" and len(root.find("part").findall("measure")) == 48


@pytest.mark.parametrize("tid,measures", [("banda", 40), ("charanga", 120), ("coro_piano", 60)])
def test_every_page_has_its_staves_and_nothing_falls_off(tid, measures):
    """Una obra nueva es toda silencio: con los pentagramas en silencio ocultos (lo que hacía Verovio por defecto) la
    página 2 salía en blanco, y la banda (27 pentagramas) no cabía en la página y se salía por abajo."""
    from partituras.core import render
    from partituras.core.render import Renderer, _staff_bottom
    from partituras.core.score import Score
    r = Renderer(Score("x", "nuevo", NS.create({"template": tid, "time": "3/4", "measures": measures}), "musicxml"))
    n = len(NS.BY_ID[tid]["parts"]) + (1 if any(k == "piano" for k, _, _ in NS.BY_ID[tid]["parts"]) else 0)
    room = (render.A4["pageHeight"] - render.A4["pageMarginTop"] - render.A4["pageMarginBottom"]) * 10
    for page in range(1, r.pages + 1):
        svg = r.svg(page)
        assert svg.count('class="measure"') and svg.count('class="staff"') == svg.count('class="measure"') * n, page
        assert _staff_bottom(svg) <= room, page


def test_hiding_silent_staves_is_a_setting():
    from partituras.core import render
    from partituras.core.render import Renderer
    from partituras.core.score import Score
    xml = NS.create({"template": "charanga", "measures": 120})   # Verovio solo condensa a partir de unas cuantas partes
    staves = lambda r: sum(r.svg(p).count('class="staff"') for p in range(1, r.pages + 1))   # la 1.ª página no se condensa
    shown = staves(Renderer(Score("x", "nuevo", xml, "musicxml")))
    render.CONDENSE = True
    try:
        hidden = staves(Renderer(Score("x", "nuevo", xml, "musicxml")))
    finally:
        render.CONDENSE = False
    assert hidden < shown

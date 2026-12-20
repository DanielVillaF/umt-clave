"""Particellas, número de compás impreso en la reproducción y archivos dañados (mejora visual de la 2.0)."""
import xml.etree.ElementTree as ET
from pathlib import Path

from partituras.core import newscore, notes, particellas as P, signs, structure as S
from partituras.core.notes import Patch, _parts
from partituras.core.render import Renderer
from partituras.core.score import Score


def _band() -> Score:
    """Charanga nueva con tempo, letra de ensayo y D.C. (todo eso va en la primera parte)."""
    xml = newscore.create({"template": "charanga", "measures": 8, "time": "4/4"})
    doc = Score("Pasodoble", "musicxml", xml, "musicxml")
    root = doc.tree()
    assert signs.tempo(root, None, 100, "quarter", 0, "Tempo de pasodoble", Patch(root), measure=0)
    signs.rehearsal(root, 3, "A", Patch(root))
    signs.jump(root, 7, "dc", Patch(root))
    doc.touched()
    return doc


def _kinds(part: ET.Element) -> set[str]:
    out = set()
    for d in part.iter("direction"):
        if d.find(".//rehearsal") is not None:
            out.add("ensayo")
        if d.find(".//metronome") is not None:
            out.add("tempo")
        s = d.find("sound")
        if s is not None and s.get("dacapo"):
            out.add("dc")
    return out


def test_every_part_gets_what_belongs_to_the_whole_piece():
    doc = _band()
    root = doc.tree()
    names = P.part_names(root)
    assert len(names) == len(_parts(root)) > 3
    assert _kinds(_parts(root)[0]) == {"ensayo", "tempo", "dc"}
    for i in range(len(names)):
        one = P.extract(root, i)
        parts = _parts(one)
        assert len(parts) == 1 and len(one.findall("part-list/score-part")) == 1
        assert one.find("part-list/part-group") is None
        assert _kinds(parts[0]) == {"ensayo", "tempo", "dc"}, names[i]
        # la letra de ensayo sigue en el compás 4 (índice 3)
        m = parts[0].findall("measure")[3]
        assert m.find("direction/direction-type/rehearsal") is not None
    assert _kinds(_parts(root)[1]) == set()          # la obra abierta no se toca


def test_part_pdf_is_written_with_a_safe_unique_name(tmp_path):
    doc = _band()
    a = P.export_part(doc, 2, tmp_path)
    b = P.export_part(doc, 2, tmp_path)
    assert a.exists() and b.exists() and a != b and b.name.endswith("(2).pdf")
    assert a.read_bytes()[:5] == b"%PDF-"
    assert P.safe_name('Trompeta 1/2: "solo"?') == "Trompeta 1-2- -solo--"


def test_playback_measures_carry_printed_number_pass_and_rehearsal():
    xml = newscore.create({"template": "piano", "measures": 6, "time": "4/4"})
    doc = Score("Repetida", "musicxml", xml, "musicxml")
    root = doc.tree()
    assert S.repeat_range(root, 1, 2) is True        # compases 2 y 3 (índices 1-2) se repiten
    signs.rehearsal(root, 4, None, Patch(root))        # la primera letra: A
    doc.touched()
    ms = Renderer(doc).playback(notes.sounding_pitches(doc.tree()))["measures"]
    got = [(m["n"], m["vez"], m["reh"]) for m in ms]
    assert got == [("1", 1, ""), ("2", 1, ""), ("3", 1, ""), ("2", 2, ""), ("3", 2, ""), ("4", 1, ""),
                   ("5", 1, "A"), ("6", 1, "")]


def test_damaged_file_gives_a_clear_error(tmp_path):
    from partituras.app import Api
    f = tmp_path / "rota.musicxml"
    f.write_text('<?xml version="1.0"?><score-partwise><part-list><score-part id="P1"')
    r = Api.__new__(Api).open_path(str(f))
    assert "dañado" in r["error"] and "rota.musicxml" in r["error"]

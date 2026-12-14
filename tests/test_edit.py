"""Intercambiar compases entre partes (core/edit.py)."""
import pytest

from partituras.core.edit import (EditError, clear_measures, copy_measures, move_measures, outline,
                                  paste_measures, swap_measures)


def note(step, octave, dur, typ):
    return f'<note><pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{dur}</duration><type>{typ}</type></note>'


def rest(dur):
    return f'<note><rest measure="yes"/><duration>{dur}</duration></note>'


def score(a_measures, b_measures, div_a=1, div_b=4, transpose_b=False, staves_b=1):
    def part(pid, ms, div, extra=""):
        body = ""
        for i, content in enumerate(ms, 1):
            at = (f'<attributes><divisions>{div}</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
                  f'{extra}<clef><sign>G</sign><line>2</line></clef></attributes>') if i == 1 else ""
            tempo = '<direction><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>94</per-minute></metronome></direction-type><sound tempo="94"/></direction>' if i == 1 and pid == "P1" else ""
            body += f'<measure number="{i}">{at}{tempo}{content}</measure>'
        return f'<part id="{pid}">{body}</part>'
    extra_b = ("<transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose>" if transpose_b else "") + \
              (f"<staves>{staves_b}</staves>" if staves_b > 1 else "")
    return ('<?xml version="1.0"?><score-partwise version="4.0"><part-list>'
            '<score-part id="P1"><part-name>Trompeta</part-name></score-part>'
            '<score-part id="P2"><part-name>Clarinete</part-name></score-part></part-list>'
            + part("P1", a_measures, div_a) + part("P2", b_measures, div_b, extra_b) + '</score-partwise>')


def pitches(xml, pid, number):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    m = [m for m in root.find(f"part[@id='{pid}']").findall("measure") if m.get("number") == str(number)][0]
    return [(n.findtext("pitch/step") or "R") + "/" + n.findtext("duration") for n in m.findall("note")]


MEL = note("D", 5, 2, "half") + note("A", 4, 2, "half")
X = score([MEL, note("C", 5, 4, "whole")], [rest(16), note("E", 4, 16, "whole")])


def test_swap_moves_notes_and_rescales_durations():
    out = swap_measures(X, "P1", "P2", "1", "1")
    assert pitches(out, "P1", 1) == ["R/4"]                       # 16 divisiones de 4 → 4 de 1
    assert pitches(out, "P2", 1) == ["D/8", "A/8"]                # 2 de 1 → 8 de 4
    assert pitches(out, "P1", 2) == ["C/4"] and pitches(out, "P2", 2) == ["E/16"]   # el 2 no se toca
    assert "<per-minute>94</per-minute>" in out.split('<part id="P2"')[0]          # el tempo se queda


def test_swap_twice_is_undo():
    once = swap_measures(X, "P1", "P2", "1", "2")
    twice = swap_measures(once, "P1", "P2", "1", "2")
    for pid in ("P1", "P2"):
        for n in (1, 2):
            assert pitches(twice, pid, n) == pitches(X, pid, n)


def test_swap_refuses_what_makes_no_sense():
    with pytest.raises(EditError, match="transportada"):
        swap_measures(score([MEL], [rest(16)], transpose_b=True), "P1", "P2", "1", "1")
    with pytest.raises(EditError, match="dos pentagramas"):
        swap_measures(score([MEL], [rest(16)], staves_b=2), "P1", "P2", "1", "1")
    with pytest.raises(EditError, match="no existen"):
        swap_measures(X, "P1", "P2", "1", "9")
    with pytest.raises(EditError, match="distintas"):
        swap_measures(X, "P1", "P1", "1", "1")


def test_outline():
    o = outline(X)
    assert [p["name"] for p in o["parts"]] == ["Trompeta", "Clarinete"] and o["measures"] == ["1", "2"]


def test_swap_on_band_score_loads_in_music21():
    """Partitura de banda sintética (sin obras con derechos en el repo): la melodía de la introducción, mal
    asignada a la trompeta, vuelve al clarinete; el resultado sigue siendo un MusicXML válido para music21."""
    import music21
    s = music21.stream.Score()
    for name, prog, melody_first in (("Clarinete 1", 71, False), ("Trompeta 1", 56, True), ("Tuba 1", 58, False)):
        p = music21.stream.Part()
        p.partName = name
        p.insert(0, music21.instrument.instrumentFromMidiProgram(prog))
        for i in range(8):
            m = music21.stream.Measure(number=i + 1)
            if i == 0:
                m.insert(0, music21.meter.TimeSignature("4/4"))
            if (i < 4) == melody_first or name == "Tuba 1":
                for k in range(4):
                    m.append(music21.note.Note(62 + (k * 2 + i) % 7 if name != "Tuba 1" else 38, quarterLength=1))
            else:
                m.append(music21.note.Rest(quarterLength=4))
            p.append(m)
        s.insert(0, p)
    xml = music21.musicxml.m21ToXml.GeneralObjectExporter(s).parse().decode()
    o = outline(xml)
    ids = {p["name"]: p["id"] for p in o["parts"]}
    out = swap_measures(xml, ids["Trompeta 1"], ids["Clarinete 1"], o["measures"][0], o["measures"][3])
    parts = {p.partName: p for p in music21.converter.parse(out, format="musicxml").parts}
    first = lambda name: min(float(n.offset) for n in parts[name].flatten().notes)   # noqa: E731
    assert first("Clarinete 1") == 0 and len(parts["Clarinete 1"].flatten().notes) == 32
    assert len(parts["Trompeta 1"].flatten().notes) == 0                              # solo tocaba la intro
    assert len(parts["Tuba 1"].flatten().notes) == 32                                 # la tuba, intacta


# ───────────────────── selección con el ratón: mover, copiar, pegar, vaciar ─────────────────────

def test_drag_to_other_part_swaps_and_to_other_bar_moves():
    out = move_measures(X, ["P1"], 0, 0, "P2", 0)                 # misma columna: intercambio
    assert out == swap_measures(X, "P1", "P2", "1", "1")
    out = move_measures(X, ["P1"], 0, 0, "P2", 1)                 # otra columna: se lleva y deja silencio
    assert pitches(out, "P1", 1) == ["R/4"] and pitches(out, "P2", 2) == ["D/8", "A/8"]
    assert pitches(out, "P2", 1) == ["R/16"] and pitches(out, "P1", 2) == ["C/4"]
    assert "<per-minute>94</per-minute>" in out.split('<part id="P2"')[0]


def test_copy_paste_and_clear():
    clip = copy_measures(X, ["P1", "P2"], 0, 0)
    out = paste_measures(X, clip, "P1", 1)
    assert pitches(out, "P1", 2) == ["D/2", "A/2"] and pitches(out, "P2", 2) == ["R/16"]
    assert pitches(out, "P1", 1) == ["D/2", "A/2"]
    out = clear_measures(X, ["P1"], 0, 1)
    assert pitches(out, "P1", 1) == ["R/4"] == pitches(out, "P1", 2)
    with pytest.raises(EditError, match="se acaba antes"):
        paste_measures(X, copy_measures(X, ["P1"], 0, 1), "P1", 1)
    with pytest.raises(EditError, match="No caben tantas partes"):
        paste_measures(X, clip, "P2", 0)


def test_block_of_parts_moves_one_row():
    """Bajar una fila un bloque de dos partes que se solapa consigo mismo no pierde ninguna."""
    import xml.etree.ElementTree as ET
    three = X.replace("</part-list>", '<score-part id="P3"><part-name>Tuba</part-name></score-part></part-list>')
    p3 = X[X.index('<part id="P2">'):X.index("</score-partwise>")].replace('"P2"', '"P3"').replace("<step>E", "<step>G")
    three = three.replace("</score-partwise>", p3 + "</score-partwise>")
    down = move_measures(three, ["P1", "P2"], 1, 1, "P2", 1)
    assert [pitches(down, p, 2)[0][0] for p in ("P1", "P2", "P3")] == ["G", "C", "E"]
    up = move_measures(down, ["P2", "P3"], 1, 1, "P1", 1)
    assert [pitches(up, p, 2)[0][0] for p in ("P1", "P2", "P3")] == ["C", "E", "G"]
    assert ET.fromstring(up) is not None


def test_paste_refuses_other_bar_length():
    short = X.replace("<beats>4</beats>", "<beats>3</beats>").replace(MEL, note("D", 5, 3, "half"))
    with pytest.raises(EditError, match="no duran lo mismo"):
        paste_measures(X, copy_measures(short, ["P1"], 0, 0), "P1", 0)


def test_two_staff_part_clears_both():
    two = score([MEL], [rest(16)], staves_b=2)
    out = clear_measures(two, ["P2"], 0, 0)
    part = out.split('<part id="P2"')[1]
    assert part.count("<rest") == 2 and "<backup>" in part and "<staff>2</staff>" in part


def test_undo_and_redo_restore_the_exact_score(tmp_path):
    from partituras.app import Api

    class Win:
        title = ""
    f = tmp_path / "x.musicxml"
    f.write_text(X)
    api = Api()
    api.bind(Win())
    meta = api.open_path(str(f))
    assert not meta["canUndo"]
    start = api._doc.musicxml()
    assert api.move_measures(["P1"], 0, 0, "P2", 0)["dirty"]
    moved = api._doc.musicxml()
    assert "error" not in api.set_tempo(60)
    assert "error" not in api.set_instrument("P1", 40)
    assert "error" in api.move_measures(["P1"], 0, 0, "P2", 7)          # falla y no deja rastro
    for _ in range(2):
        api.undo_score()
    assert api._doc.musicxml() == moved
    back = api.undo_score()
    assert api._doc.musicxml() == start and not back["dirty"] and not back["canUndo"] and back["canRedo"]
    assert "error" in api.undo_score()
    assert api.redo_score()["dirty"] and api._doc.musicxml() == moved
    api.save()
    assert api.undo_score()["dirty"]                                      # distinto de lo que hay en el disco
    assert len(api.score_grid()["ids"]) == 2

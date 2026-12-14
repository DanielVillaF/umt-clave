"""Intercambiar compases entre partes (core/edit.py)."""
import pytest

from partituras.core.edit import EditError, outline, swap_measures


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

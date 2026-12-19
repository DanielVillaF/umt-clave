"""Estructura de la partitura (core/structure.py): compases, barras, repeticiones, casillas, clave, armadura,
compás y partes, con partituras sintéticas."""
import xml.etree.ElementTree as ET
from fractions import Fraction as F

import pytest

from partituras.core import notes as N
from partituras.core import structure as S

NOTE = ('<note><pitch><step>{s}</step>{alter}<octave>{o}</octave></pitch><duration>{d}</duration><voice>1</voice>'
        '<type>{t}</type>{dot}</note>')
MREST = '<note><rest measure="yes"/><duration>{d}</duration><voice>1</voice></note>'
TYPES = {1: "eighth", 2: "quarter", 4: "half", 8: "whole", 3: "quarter", 6: "half"}


def n(s, o=4, d=2, alter=0):
    return NOTE.format(s=s, o=o, d=d, t=TYPES[d], alter=f"<alter>{alter}</alter>" if alter else "",
                       dot="<dot/>" if d in (3, 6) else "")


def score(*measures, second=None, fifths=0, beats=4, beat_type=4, div=2):
    """Flauta (y, si se da `second`, clarinete en Si♭ escrito un tono más alto) con esos compases."""
    def part(pid, bodies, extra, f):
        ms = []
        for k, body in enumerate(bodies):
            at = (f'<attributes><divisions>{div}</divisions><key><fifths>{f}</fifths></key><time><beats>{beats}'
                  f'</beats><beat-type>{beat_type}</beat-type></time><clef><sign>G</sign><line>2</line></clef>'
                  f'{extra}</attributes>') if k == 0 else ""
            ms.append(f'<measure number="{k + 1}">{at}{body}</measure>')
        return f'<part id="{pid}">' + "".join(ms) + "</part>"
    plist = '<score-part id="P1"><part-name>Flauta</part-name></score-part>'
    parts = part("P1", measures, "", fifths)
    if second is not None:
        plist += '<score-part id="P2"><part-name>Clarinete</part-name></score-part>'
        parts += part("P2", second, "<transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose>",
                      fifths + 2)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list>' + plist +
           "</part-list>" + parts + "</score-partwise>")
    root = ET.fromstring(xml.encode())
    N.ensure_ids(root)
    return root


def bar4(*steps):
    return "".join(n(s) for s in steps)


def measures(root, pi=0):
    return root.findall("part")[pi].findall("measure")


def seq(root, mi, pi=0):
    out = []
    for e in measures(root, pi)[mi].findall("note"):
        if e.find("rest") is not None:
            name = "r"
        else:
            p = N.pitch_of(e)
            name = p[0] + {1: "#", -1: "b", 0: ""}[p[1]] + str(p[2])
        ties = {t.get("type") for t in e.findall("tie")}
        out.append(f"{name}:{e.findtext('type') or 'measure'}" + "." * len(e.findall("dot"))
                   + ("~" if "start" in ties else ""))
    return out


def check(root):
    """Lo que tiene que cumplir siempre: ids únicos, los mismos compases en cada parte, cada compás dura lo que
    dice su cifra (salvo la anacrusa), music21 la lee y Verovio la dibuja."""
    N.ensure_ids(root)
    all_ids = [e.get("id") for e in root.iter() if e.tag in ("note", "measure")]
    assert len(all_ids) == len(set(all_ids))
    counts = {len(p.findall("measure")) for p in root.findall("part")}
    assert len(counts) == 1
    for pi, part in enumerate(root.findall("part")):
        for mi, m in enumerate(part.findall("measure")):
            bar = N.Bar(root, pi, mi)
            nominal = N.bar_length(bar.ctx)
            for staff in {k[0] for k in bar.voices}:            # cada pentagrama llena su compás
                end = max((evs[-1].end for k, evs in bar.voices.items() if evs and k[0] == staff), default=F(0))
                if m.get("implicit") == "yes":
                    assert end <= nominal
                else:
                    assert end == nominal, (pi, mi, staff, end, nominal)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    import music21
    s = music21.converter.parse(xml, format="musicxml")
    assert len(s.parts) == sum(S._staves(p, 0) for p in root.findall("part"))    # music21: un piano son dos
    import verovio
    tk = verovio.toolkit()
    tk.setOptions({"xmlIdChecksum": False})
    assert tk.loadData(xml)
    assert tk.getPageCount() >= 1
    return xml


# ───────────────────────────── compases ─────────────────────────────

def test_insert_measures_in_every_part_with_full_rests():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), second=[bar4("D", "E", "F", "G"), bar4("A", "B", "C", "D")])
    assert S.insert_measures(root, 1, 2) == (1, 2)
    for pi in (0, 1):
        assert len(measures(root, pi)) == 4
        assert [m.get("number") for m in measures(root, pi)] == ["1", "2", "3", "4"]
        assert seq(root, 1, pi) == seq(root, 2, pi) == ["r:measure"]
    assert seq(root, 3) == ["G4:quarter", "A4:quarter", "B4:quarter", "C4:quarter"]
    check(root)


def test_insert_at_the_start_moves_what_rules_from_the_start():
    root = score(n("C") + n("D") + n("E"), beats=3)
    S.insert_measures(root, 0, 1)
    first, second = measures(root)[:2]
    assert first.find("attributes/time/beats").text == "3"
    assert second.find("attributes") is None
    assert seq(root, 0) == ["r:measure"]
    assert measures(root)[0].find("note/duration").text == "6"            # 3 negras con divisions 2
    check(root)


def test_insert_breaks_a_tie_that_no_longer_reaches():
    a = n("E", d=8).replace("<voice>", '<tie type="start"/><voice>')
    b = n("E", d=8).replace("<voice>", '<tie type="stop"/><voice>')
    root = score(a, b)
    S.insert_measures(root, 1, 1)
    assert seq(root, 0) == ["E4:whole"]
    assert not measures(root)[2].find("note").findall("tie")
    check(root)


def test_delete_keeps_what_changed_inside():
    k = '<attributes><key><fifths>1</fifths></key></attributes>'
    tempo = '<direction><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>90</per-minute>' \
            '</metronome></direction-type><sound tempo="90"/></direction>'
    root = score(bar4("C", "D", "E", "F"), k + tempo + bar4("G", "A", "B", "C"), bar4("F", "G", "A", "B"))
    S.delete_measures(root, 1, 1)
    assert len(measures(root)) == 2
    second = measures(root)[1]
    assert second.find("attributes/key/fifths").text == "1"            # sigue en Sol mayor
    assert second.find("direction/sound").get("tempo") == "90"
    assert [m.get("number") for m in measures(root)] == ["1", "2"]
    check(root)


def test_delete_the_first_measure_keeps_its_attributes():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), beats=4)
    S.delete_measures(root, 0, 0)
    at = measures(root)[0].find("attributes")
    assert at.findtext("divisions") == "2" and at.find("time") is not None and at.find("clef") is not None
    check(root)


def test_cannot_delete_every_measure():
    root = score(bar4("C", "D", "E", "F"))
    with pytest.raises(S.StructureError):
        S.delete_measures(root, 0, 0)


def test_pickup_keeps_the_end_of_the_bar():
    root = score('<note><rest/><duration>6</duration><voice>1</voice><type>half</type><dot/></note>' + n("G"),
                 bar4("C", "D", "E", "F"), second=[MREST.format(d=8), bar4("D", "E", "F", "G")])
    S.set_pickup(root, F(1))
    assert measures(root)[0].get("implicit") == "yes"
    assert [m.get("number") for m in measures(root)] == ["0", "1"]
    assert seq(root, 0) == ["G4:quarter"]
    assert seq(root, 0, 1) == ["r:quarter"]
    check(root)
    S.set_pickup(root, None)                                     # deja de serlo: los silencios vuelven delante
    assert measures(root)[0].get("implicit") is None
    assert seq(root, 0)[-1] == "G4:quarter" and len(seq(root, 0)) > 1
    check(root)


def test_pickup_refuses_to_drop_notes():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"))
    with pytest.raises(S.StructureError):
        S.set_pickup(root, F(1))


# ───────────────────────────── barras, repeticiones y casillas ─────────────────────────────

def test_barlines_repeats_and_endings_in_every_part():
    root = score(*[bar4("C", "D", "E", "F")] * 4, second=[bar4("D", "E", "F", "G")] * 4)
    S.set_barline(root, 3, "light-heavy")
    S.set_barline(root, 1, "light-light")
    for pi in (0, 1):
        assert measures(root, pi)[3].find("barline/bar-style").text == "light-heavy"
        assert measures(root, pi)[1].find("barline/bar-style").text == "light-light"
    S.set_barline(root, 1, "regular")
    assert measures(root)[1].find("barline") is None
    assert S.repeat_range(root, 1, 2) is True
    for pi in (0, 1):
        assert measures(root, pi)[1].find("barline[@location='left']/repeat").get("direction") == "forward"
        assert measures(root, pi)[2].find("barline[@location='right']/repeat").get("direction") == "backward"
    xml = check(root)
    assert S.repeat_range(root, 1, 2) is False                     # otra vez: se quita
    assert measures(root)[1].find("barline") is None and measures(root)[2].find("barline") is None
    S.set_ending(root, 2, 2, "1")
    m = measures(root)[2]
    assert m.find("barline[@location='left']/ending").get("type") == "start"
    assert m.find("barline[@location='right']/ending").get("type") == "stop"
    assert m.find("barline[@location='right']/repeat") is not None          # la 1.ª vuelve a empezar
    S.set_ending(root, 3, 3, "2")
    assert measures(root)[3].find("barline[@location='right']/ending").get("type") == "discontinue"
    check(root)
    assert S.remove_ending(root, 3)
    assert measures(root)[3].find("barline[@location='left']") is None
    assert measures(root)[2].find("barline[@location='left']/ending") is not None   # la otra sigue
    assert xml


def test_repeats_play_twice():
    """La reproducción (MIDI de Verovio) toca dos veces lo que se repite."""
    import verovio
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"))
    S.repeat_range(root, 0, 1)
    xml = check(root)
    tk = verovio.toolkit()
    tk.setOptions({"xmlIdChecksum": False})
    tk.loadData(xml)
    times = tk.renderToTimemap()
    ons = sum(len(e.get("on", [])) for e in times)
    assert ons == 16


# ───────────────────────────── clave, armadura y compás ─────────────────────────────

def test_clef_change_from_a_measure_and_back():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), bar4("C", "D", "E", "F"))
    S.set_clef(root, 0, 1, 1, "bass")
    assert measures(root)[1].find("attributes/clef/sign").text == "F"
    S.set_clef(root, 0, 1, 1, "treble")                    # la misma que regía: no se repite
    assert measures(root)[1].find("attributes") is None
    check(root)


def test_key_is_written_for_each_transposing_part_and_redoes_accidentals():
    root = score(bar4("C", "D", "E", "F"), bar4("F", "G", "A", "B"),
                 second=[bar4("D", "E", "F", "G"), bar4("G", "A", "B", "C")])
    S.set_key(root, 1, 1)                                   # Sol mayor desde el compás 2
    assert measures(root, 0)[1].find("attributes/key/fifths").text == "1"
    assert measures(root, 1)[1].find("attributes/key/fifths").text == "3"    # clarinete: La mayor
    fa = measures(root, 0)[1].find("note")
    assert N.pitch_of(fa) == ("F", 0, 4) and fa.findtext("accidental") == "natural"   # sigue sonando Fa
    check(root)


def test_time_change_rebars_with_ties():
    root = score(bar4("C", "D", "E", "F"), n("G", d=4) + n("A", d=4), bar4("C", "D", "E", "F"),
                 second=[bar4("D", "E", "F", "G"), MREST.format(d=8), bar4("D", "E", "F", "G")])
    first, last = S.set_time(root, 0, "3", 4)
    assert (first, last) == (0, 3)                          # 12 negras → 4 compases de 3/4
    assert [seq(root, k) for k in range(4)] == [
        ["C4:quarter", "D4:quarter", "E4:quarter"],
        ["F4:quarter", "G4:half"],
        ["A4:half", "C4:quarter"],
        ["D4:quarter", "E4:quarter", "F4:quarter"]]
    assert seq(root, 1, 1) == ["G4:quarter", "r:quarter", "r:quarter"]   # en 3/4, tiempos 2 y 3 por separado
    check(root)


def test_time_change_ties_what_crosses_the_new_barline():
    root = score(n("C", d=8), bar4("D", "E", "F", "G"))
    S.set_time(root, 0, "3", 4)
    assert seq(root, 0) == ["C4:half.~"]
    assert seq(root, 1) == ["C4:quarter", "D4:quarter", "E4:quarter"]
    assert seq(root, 2) == ["F4:quarter", "G4:quarter", "r:quarter"]
    check(root)


def test_time_change_to_six_eight_and_back_keeps_the_music():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"))
    before = [N.pitch_of(e) for e in root.iter("note") if e.find("pitch") is not None]
    S.set_time(root, 0, "6", 8)
    check(root)
    S.set_time(root, 0, "4", 4)
    check(root)
    after = [N.pitch_of(e) for e in root.iter("note") if e.find("pitch") is not None
             and not any(t.get("type") == "stop" for t in e.findall("tie"))]
    assert after == before


def test_time_change_stops_at_the_next_time_change():
    t = '<attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>'
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), t + n("D") + n("E"))
    S.set_time(root, 0, "2", 4)
    assert len(measures(root)) == 5
    assert measures(root)[4].find("attributes/time/beats").text == "2"
    check(root)


def test_time_change_in_the_middle():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), bar4("D", "E", "F", "G"))
    S.set_time(root, 1, "5", 8)
    m = measures(root)
    assert m[0].find("attributes/time/beats").text == "4"
    assert m[1].find("attributes/time/beats").text == "5"
    check(root)


# ───────────────────────────── partes ─────────────────────────────

def test_add_a_transposing_part_with_the_score_structure():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), fifths=-1)
    S.repeat_range(root, 0, 1)
    S.add_part(root, "clarinete", 1)
    parts = root.findall("part")
    assert len(parts) == 2 and len(root.find("part-list").findall("score-part")) == 2
    new = parts[1]
    at = new.find("measure/attributes")
    assert at.find("key/fifths").text == "1"                # Fa mayor suena: el clarinete escribe Sol mayor
    assert at.find("transpose/chromatic").text == "-2"
    assert new.findall("measure")[1].find("barline/repeat") is not None
    assert root.find("part-list").findall("score-part")[1].findtext("part-name") == "Clarinete en Si♭"
    check(root)


def test_add_piano_at_the_top_and_drums():
    root = score(bar4("C", "D", "E", "F"))
    S.add_part(root, "piano", 0)
    S.add_part(root, "bateria", 5)
    names = [sp.findtext("part-name") for sp in root.find("part-list").findall("score-part")]
    assert names == ["Piano", "Flauta", "Batería"]
    piano = root.findall("part")[0]
    assert piano.find("measure/attributes/staves").text == "2"
    assert len(piano.find("measure").findall("note")) == 2
    drums = root.findall("part")[2]
    assert drums.find("measure/attributes/clef/sign").text == "percussion"
    check(root)


def test_remove_and_move_parts():
    root = score(bar4("C", "D", "E", "F"), second=[bar4("D", "E", "F", "G")])
    assert S.move_part(root, 1, -1) == 0
    assert [p.get("id") for p in root.findall("part")] == ["P2", "P1"]
    assert [sp.get("id") for sp in root.find("part-list").findall("score-part")] == ["P2", "P1"]
    S.remove_part(root, 0)
    assert [p.get("id") for p in root.findall("part")] == ["P1"]
    with pytest.raises(S.StructureError):
        S.remove_part(root, 0)
    check(root)


def test_change_instrument_keeps_the_sound():
    root = score(bar4("C", "D", "E", "F"))
    S.change_instrument(root, 0, "saxo_alto")
    part = root.find("part")
    assert part.find("measure/attributes/key/fifths").text == "3"     # Do suena: el saxo alto escribe La
    assert [N.pitch_of(e) for e in part.iter("note")][0] == ("A", 0, 4)
    assert part.find("measure/attributes/transpose/chromatic").text == "-9"
    sp = root.find("part-list/score-part")
    assert sp.findtext("part-name") == "Saxo alto"
    S.change_instrument(root, 0, "flauta")                  # y de vuelta, como estaba
    assert [N.pitch_of(e) for e in part.iter("note")][0] == ("C", 0, 4)
    assert part.find("measure/attributes/transpose") is None
    check(root)


def test_change_instrument_refuses_other_staves():
    root = score(bar4("C", "D", "E", "F"))
    with pytest.raises(S.StructureError):
        S.change_instrument(root, 0, "piano")


def test_sounding_pitch_is_kept_through_transposition_catalogue():
    """Todo el catálogo: la parte nueva escribe la armadura que suena como la de la obra."""
    root = score(bar4("C", "D", "E", "F"), fifths=-2)
    for k, ins in enumerate(S.INSTRUMENTS):
        if ins.program < 0:
            continue
        S.add_part(root, ins.key, 1)
        part = root.findall("part")[1]
        written = int(part.find("measure/attributes/key/fifths").text)
        assert S._wrap(written + S._fifths_shift(ins.diatonic, ins.chromatic)) == -2, ins.key
        S.remove_part(root, 1)


def test_api_structure_with_undo(tmp_path):
    """La app: cada cambio de estructura se dibuja entero y Ctrl+Z vuelve a la partitura de antes."""
    from partituras.app import Api
    from partituras.core.render import Renderer
    from partituras.core.score import load
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), second=[bar4("D", "E", "F", "G")] * 2)
    path = tmp_path / "obra.musicxml"
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode"))
    api = Api()
    api._window = type("W", (), {"title": ""})()
    assert "error" not in api.open_path(str(path))
    original = api._doc.data
    r = api.structure("time", {"measure": 0, "beats": "3", "beatType": 4})
    assert "error" not in r and r["select"] == [0, 2] and r["pages"]
    r = api.structure("part_add", {"instrument": "saxo_alto", "at": 2})
    assert len(r["parts"]) == 3 and r["parts"][2]["name"] == "Saxo alto"
    r = api.structure("part_change", {"part": 0, "instrument": "oboe"})
    assert r["parts"][0]["name"] == "Oboe" and r["parts"][0]["program"] == 68
    assert "error" in api.structure("delete", {"from": 0, "to": 2})        # todos: no deja rastro
    info = api.structure_info(1, 0)
    assert info["beats"] == "3" and info["fifths"] == 0 and len(info["instruments"]) == len(S.INSTRUMENTS)
    for _ in range(3):
        assert "error" not in api.undo_score()
    assert api._doc.data == original
    assert "error" not in api.redo_score()
    assert len(Renderer(api._doc).measure_ids()) == 3                  # 8 negras en 3/4


def test_endings_play_first_then_second():
    """|: A B [1. C] :| [2. D] suena A B C A B D (lo que hace el MIDI de Verovio)."""
    import verovio
    root = score(bar4("A", "A", "A", "A"), bar4("B", "B", "B", "B"), bar4("C", "C", "C", "C"), bar4("D", "D", "D", "D"))
    S.repeat_range(root, 0, 1)                       # el fin de la repetición pasa a la 1.ª casilla
    S.set_repeat(root, 1, "backward", False)
    S.set_ending(root, 2, 2, "1")
    S.set_ending(root, 3, 3, "2")
    xml = check(root)
    tk = verovio.toolkit()
    tk.setOptions({"xmlIdChecksum": False})
    tk.loadData(xml)
    names = {}
    for m in measures(root):
        for e in m.findall("note"):
            names[e.get("id")] = N.pitch_of(e)[0]
    played = [names[i.split("-rend")[0]] for ev in tk.renderToTimemap() for i in ev.get("on", [])]
    assert "".join(played[::4]) == "ABCABD"


def test_amalgam_and_additive_meters():
    root = score(bar4("C", "D", "E", "F"), bar4("G", "A", "B", "C"), bar4("D", "E", "F", "G"))
    S.set_time(root, 0, "6/8+3/4", 4)                 # 6 negras por compás
    t = measures(root)[0].find("attributes/time")
    assert [x.text for x in t.findall("beats")] == ["6", "3"] and [x.text for x in t.findall("beat-type")] == ["8", "4"]
    assert len(measures(root)) == 2
    check(root)
    S.set_time(root, 1, "3+2", 8)
    assert measures(root)[1].find("attributes/time/beats").text == "3+2"
    check(root)
    with pytest.raises(S.StructureError):
        S.set_time(root, 0, "6/8+3", 4)

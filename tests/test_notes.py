"""Escribir y cambiar notas sueltas (core/notes.py), con partituras sintéticas."""
import xml.etree.ElementTree as ET
from fractions import Fraction as F

import pytest

from partituras.core import notes as N
from partituras.core.score import Score

NOTE = '<note{chord}><pitch><step>{s}</step>{alter}<octave>{o}</octave></pitch><duration>{d}</duration><voice>1</voice>' \
       '<type>{t}</type>{dot}</note>'
REST = '<note><rest/><duration>{d}</duration><voice>1</voice><type>{t}</type></note>'
MREST = '<note><rest measure="yes"/><duration>{d}</duration><voice>1</voice></note>'
TYPES = {1: "eighth", 2: "quarter", 4: "half", 8: "whole", 3: "quarter", 6: "half"}


def n(s, o=4, d=2, alter=0, chord=False):
    return NOTE.format(s=s, o=o, d=d, t=TYPES[d], alter=f"<alter>{alter}</alter>" if alter else "",
                       dot="<dot/>" if d in (3, 6) else "", chord="><chord/" if chord else "")


def score(*measures, fifths=0, beats=4, beat_type=4, div=2):
    ms = []
    for k, body in enumerate(measures):
        at = (f'<attributes><divisions>{div}</divisions><key><fifths>{fifths}</fifths></key><time><beats>{beats}'
              f'</beats><beat-type>{beat_type}</beat-type></time><clef><sign>G</sign><line>2</line></clef>'
              '</attributes>') if k == 0 else ""
        ms.append(f'<measure number="{k + 1}">{at}{body}</measure>')
    xml = ('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list><score-part id="P1">'
           '<part-name>Flauta</part-name></score-part></part-list><part id="P1">' + "".join(ms) + '</part></score-partwise>')
    root = ET.fromstring(xml.encode())
    N.ensure_ids(root)
    return root


def notes_of(root, mi=0):
    m = root.find("part").findall("measure")[mi]
    return [e for e in m.findall("note")]


def ids(root, mi=0):
    return [e.get("id") for e in notes_of(root, mi)]


def seq(root, mi=0):
    """Cada nota como texto: 'C4:quarter', 'r:half', 'F#4:eighth.' …"""
    out = []
    for e in notes_of(root, mi):
        if e.find("rest") is not None:
            name = "r"
        else:
            p = N.pitch_of(e)
            name = p[0] + {1: "#", -1: "b", 0: ""}[p[1]] + str(p[2])
        if e.find("chord") is not None:
            name = "+" + name
        out.append(f"{name}:{e.findtext('type') or 'measure'}" + "." * len(e.findall("dot")))
    return out


def voice_total(root, mi=0):
    m = root.find("part").findall("measure")[mi]
    div = int(N.context(root.find("part"), mi).divisions)
    return sum(F(int(e.findtext("duration")), div) for e in m.findall("note") if e.find("chord") is None)


def acc(root, mi=0):
    return [e.findtext("accidental") for e in notes_of(root, mi)]


def test_ids_are_unique_and_stable():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    all_ids = [e.get("id") for e in root.iter() if e.tag in ("note", "measure")]
    assert len(all_ids) == len(set(all_ids)) == 7
    assert not N.ensure_ids(root)                       # ya los tiene: no cambia nada
    dup = notes_of(root)[1]
    dup.set("id", notes_of(root)[0].get("id"))         # un id repetido (p. ej. al pegar compases)
    assert N.ensure_ids(root)
    assert len({e.get("id") for e in root.iter("note")}) == 5


def test_chromatic_step_writes_accidentals():
    root = score(n("C") + n("D") + n("C") + n("E"))
    p = N.Patch(root)
    N.move_pitch(root, ids(root)[0], "chromatic", 1, p)
    assert seq(root)[0] == "C#4:quarter"
    assert acc(root) == ["sharp", None, "natural", None]      # el Do siguiente necesita becuadro


def test_diatonic_step_follows_the_key():
    root = score(n("E") + n("G") + n("A") + n("B"), fifths=1)   # Sol mayor
    N.move_pitch(root, ids(root)[0], "diatonic", 1, N.Patch(root))
    assert seq(root)[0] == "F#4:quarter" and acc(root)[0] is None   # Fa♯ lo da la armadura
    N.move_pitch(root, ids(root)[0], "octave", 1, N.Patch(root))
    assert seq(root)[0] == "F#5:quarter"


def test_lengthening_eats_what_follows_and_shortening_leaves_rests():
    root = score(n("C") + n("D") + n("E") + n("F"))
    first = ids(root)[0]
    N.set_length(root, first, "half", 0, N.Patch(root))
    assert seq(root) == ["C4:half", "E4:quarter", "F4:quarter"]
    N.set_length(root, first, "eighth", 0, N.Patch(root))
    assert seq(root) == ["C4:eighth", "r:eighth", "r:quarter", "E4:quarter", "F4:quarter"]
    assert voice_total(root) == 4
    with pytest.raises(N.NoteError):
        N.set_length(root, ids(root)[-1], "half", 0, N.Patch(root))   # no cabe en lo que queda


def test_rests_follow_the_meter():
    root = score(MREST.format(d=6), beats=3)               # 3/4 en silencio
    N.enter(root, ids(root)[0], "C", "quarter", 0, N.Patch(root))
    assert seq(root) == ["C5:quarter", "r:quarter", "r:quarter"]   # en 3/4, nunca blanca tras la primera negra
    assert voice_total(root) == 3
    N.to_rest(root, ids(root)[0], N.Patch(root))
    assert seq(root) == ["r:measure"]                     # todo en silencio: silencio de compás


def test_note_input_moves_the_cursor_and_picks_the_nearest_octave():
    root = score(MREST.format(d=8), MREST.format(d=8))
    cur = ids(root)[0]
    for step in "CDEFG":
        r = N.enter(root, cur, step, "quarter", 0, N.Patch(root))
        cur = r.cursor
    assert seq(root) == ["C5:quarter", "D5:quarter", "E5:quarter", "F5:quarter"]
    assert seq(root, 1) == ["G5:quarter", "r:quarter", "r:half"]        # el cursor pasó al compás siguiente
    r = N.enter(root, cur, "B", "quarter", 0, N.Patch(root))
    assert seq(root, 1)[1] == "B5:quarter"                              # de Sol5, el Si más cercano es el de arriba
    r = N.enter(root, r.cursor, "D", "quarter", 0, N.Patch(root))
    assert seq(root, 1)[2] == "D6:quarter"                              # de Si5 al Re: una tercera arriba
    N.enter(root, r.cursor, "A", "quarter", 0, N.Patch(root))
    assert seq(root, 1)[3] == "A5:quarter"                              # de Re6 al La: una cuarta abajo


def test_beams_by_beat():
    root = score(MREST.format(d=8))
    cur = ids(root)[0]
    for step in "CDEFGA":
        cur = N.enter(root, cur, step, "eighth", 0, N.Patch(root)).cursor
    beams = [e.findtext("beam") for e in notes_of(root)]
    assert beams == ["begin", "end", "begin", "end", "begin", "end", None]


def test_compound_and_irregular_beams():
    root = score(MREST.format(d=6), beats=6, beat_type=8)
    cur = ids(root)[0]
    for step in "CDEFGA":
        cur = N.enter(root, cur, step, "eighth", 0, N.Patch(root)).cursor
    assert [e.findtext("beam") for e in notes_of(root)] == ["begin", "continue", "end"] * 2
    root = score(MREST.format(d=7), beats=7, beat_type=8)              # 7/8 = 2+2+3
    cur = ids(root)[0]
    for step in "CDEFGAB":
        cur = N.enter(root, cur, step, "eighth", 0, N.Patch(root)).cursor
    assert [e.findtext("beam") for e in notes_of(root)] == ["begin", "end", "begin", "end", "begin", "continue", "end"]


def test_undo_patch_restores_exactly():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    before = ET.tostring(root)
    p = N.Patch(root)
    N.set_length(root, ids(root)[0], "whole", 0, p)
    N.move_pitch(root, ids(root)[0], "chromatic", 1, p)
    assert ET.tostring(root) != before
    p.swap()
    assert ET.tostring(root) == before
    p.swap()                                              # rehacer
    assert seq(root) == ["C#4:whole"]


def test_tied_notes_move_together():
    a = n("E").replace("<voice>", '<tie type="start"/><voice>')
    b = n("E").replace("<voice>", '<tie type="stop"/><voice>')
    root = score(n("C") + n("D") + n("E") + a, b + n("F") + n("G") + n("A"))
    N.move_pitch(root, ids(root)[3], "diatonic", 1, N.Patch(root))
    assert seq(root)[3] == "F4:quarter" and seq(root, 1)[0] == "F4:quarter"
    assert notes_of(root)[3].find("tie").get("type") == "start"
    N.move_pitch(root, ids(root, 1)[0], "chromatic", 1, N.Patch(root))   # se mueven las dos, siguen ligadas
    assert notes_of(root, 1)[0].find("tie") is not None


def test_broken_ties_are_removed():
    a = n("E").replace("<voice>", '<tie type="start"/><voice>')
    b = n("E").replace("<voice>", '<tie type="stop"/><voice>')
    root = score(n("C") + n("D") + n("E") + a, b + n("F") + n("G") + n("A"))
    N.to_rest(root, ids(root, 1)[0], N.Patch(root))       # se borra la segunda: la primera ya no liga con nada
    assert notes_of(root)[3].find("tie") is None


def test_divisions_grow_when_needed():
    root = score(n("C") + n("D") + n("E") + n("F"), div=2)
    N.set_length(root, ids(root)[0], "16th", 0, N.Patch(root))
    part = root.find("part")
    assert int(N.context(part, 0).divisions) == 4
    assert voice_total(root) == 4 and seq(root)[0] == "C4:16th"


def test_chords():
    root = score(n("C") + n("D") + n("E") + n("F"))
    r = N.add_to_chord(root, ids(root)[0], interval=3, patch=N.Patch(root))
    assert seq(root)[:2] == ["C4:quarter", "+E4:quarter"]
    N.add_to_chord(root, r.select, step="G", patch=N.Patch(root))
    assert seq(root)[2] == "+G4:quarter"
    N.to_rest(root, ids(root)[0], N.Patch(root))            # borrar una nota del acorde deja las otras
    assert seq(root)[:2] == ["E4:quarter", "+G4:quarter"]


def test_respell():
    root = score(n("C", alter=1) + n("D") + n("E") + n("F"))
    N.respell(root, ids(root)[0], N.Patch(root))
    assert seq(root)[0] == "Db4:quarter" and acc(root)[0] == "flat"


def test_transpose_whole_score():
    root = score(n("C") + n("F", alter=1) + n("G") + n("B", alter=-1), n("C", o=5, d=8))
    N.transpose(root, None, 0, 1, 2, 1, N.Patch(root))       # una segunda mayor arriba
    assert root.find(".//key/fifths").text == "2"           # Re mayor
    assert seq(root) == ["D4:quarter", "G#4:quarter", "A4:quarter", "C5:quarter"]
    assert acc(root) == [None, "sharp", None, "natural"]


def test_transpose_a_passage_restores_the_key_after():
    root = score(n("C", d=8), n("C", d=8), n("C", d=8))
    N.transpose(root, None, 1, 1, -3, -2, N.Patch(root))     # el compás 2, una tercera menor abajo
    keys = [k.findtext("fifths") for k in root.iter("key")]
    assert keys == ["0", "3", "0"] and seq(root, 1) == ["A3:whole"]


def test_info_for_the_status_bar():
    root = score(n("F", alter=1, d=3) + n("G", d=1) + n("A", d=4), fifths=1)
    i = N.info(root, ids(root)[0])
    assert i["pitch"] == "Fa♯4" and i["figure"] == "negra con puntillo" and i["midi"] == 66


def test_neighbors_cross_the_barline():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    assert N.neighbor(root, ids(root)[3], 1) == ids(root, 1)[0]
    assert N.neighbor(root, ids(root, 1)[0], -1) == ids(root)[3]
    assert N.neighbor(root, ids(root, 1)[0], 1) is None


def test_directions_keep_their_place():
    dyn = '<direction><direction-type><dynamics><p/></dynamics></direction-type></direction>'
    root = score(n("C") + n("D") + dyn + n("E") + n("F"))
    N.set_length(root, ids(root)[0], "half", 0, N.Patch(root))     # la negra del Re desaparece; el p sigue en el 3
    m = root.find("part").findall("measure")[0]
    kids = [c.tag if c.tag != "note" else N.pitch_of(c)[0] for c in m if c.tag != "attributes"]
    assert kids == ["C", "direction", "E", "F"]


def test_redraw_page_matches_ids(tmp_path):
    """Una página redibujada tras escribir lleva los ids de las notas, y la obra entera sigue cargando."""
    from partituras.core.render import Renderer
    root = score(*([n("C") + n("D") + n("E") + n("F")] * 12))
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    sc = Score("t", "musicxml", xml, "musicxml")
    r = Renderer(sc)
    tree = sc.tree()
    first = tree.find("part").find("measure").find("note").get("id")
    N.set_length(tree, first, "half", 0, N.Patch(tree))
    sc.touched()
    svg = r.redraw_page(tree, 1)
    assert f'id="{first}"' in svg
    assert Renderer(sc).pages >= 1


def test_api_write_undo_mixed_with_measure_edits(tmp_path):
    """Por la app: escribir redibuja solo su página; deshacer mezcla pasos de notas y de compases; al
    reproducir se maqueta de nuevo; lo guardado lleva las notas nuevas."""
    from partituras.app import Api

    class Win:
        title = ""
    root = score(*([n("C") + n("D") + n("E") + n("F")] * 40))
    for el in root.iter():
        if el.tag in ("note", "measure"):
            el.attrib.pop("id", None)                   # como un archivo cualquiera: sin ids
    f = tmp_path / "x.musicxml"
    f.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode"))
    api = Api()
    api.bind(Win())
    meta = api.open_path(str(f))
    assert meta["pages"] and api.notes_begin()["ok"]
    start = api._doc.musicxml()
    tree = api._doc.tree()
    first = tree.find("part").find("measure").find("note").get("id")
    assert first and f'id="{first}"' in api.page(1)["svg"]          # el dibujo lleva los ids de las notas
    r = api.note_edit("pitch", {"id": first, "how": "chromatic", "amount": 1})
    assert r["select"] == first and r["info"]["pitch"] == "Do♯4" and r["dirty"]
    assert [p["n"] for p in r["pages"]] == [1] and "meta" not in r     # solo su página
    r = api.note_edit("length", {"id": first, "type": "half"})
    assert "error" not in r and api.note_edit("next", {"id": first})["info"]["pitch"] == "Mi4"
    tail = tree.find("part").findall("measure")[-1].findall("note")[-1].get("id")
    assert "error" in api.note_edit("length", {"id": tail, "type": "breve"})    # fin de la obra: no deja rastro
    after_notes = api._doc.musicxml()
    assert "error" not in api.clear_measures(["P1"], 39, 39)          # una edición de compases en medio
    assert api.notes_begin()["ok"]
    last = api._doc.tree().find("part").findall("measure")[0].findall("note")[-1].get("id")
    api.note_edit("rest", {"id": last})
    assert api.undo_score()["patch"]                                    # deshace la nota
    assert "kind" in api.undo_score()                                   # deshace los compases (copia entera)
    assert api._doc.musicxml() == after_notes
    api.undo_score(); api.undo_score()
    assert api._doc.musicxml() == start and not api.is_dirty()
    api.redo_score()
    assert api._doc.musicxml() != start
    ev = api.playback()
    assert ev["meta"] and ev["notes"]                                    # se maquetó de nuevo para sonar
    assert "meta" not in api.playback()
    assert api.save().get("saved")
    assert "<alter>1</alter>" in f.read_text()


def test_a_long_note_continues_tied_in_the_next_bar():
    root = score(MREST.format(d=6), MREST.format(d=6), beats=3)          # 3/4
    cur = ids(root)[0]
    cur = N.enter(root, cur, "C", "half", 0, N.Patch(root)).cursor
    r = N.enter(root, cur, "D", "half", 0, N.Patch(root))                # en 3/4 solo cabe una negra
    assert seq(root) == ["C5:half", "D5:quarter"]
    assert seq(root, 1)[0] == "D5:quarter"
    a, b = notes_of(root)[1], notes_of(root, 1)[0]
    assert a.find("tie").get("type") == "start" and b.find("tie").get("type") == "stop"
    assert r.select == b.get("id") and voice_total(root) == voice_total(root, 1) == 3
    N.move_pitch(root, r.select, "diatonic", 1, N.Patch(root))           # la ligadura se mueve entera
    assert seq(root)[1] == "E5:quarter" and seq(root, 1)[0] == "E5:quarter"


def test_a_note_that_needs_two_figures_is_split_and_tied():
    root = score(MREST.format(d=8), MREST.format(d=8))
    cur = N.enter(root, ids(root)[0], "C", "quarter", 1, N.Patch(root)).cursor
    N.enter(root, cur, "D", "whole", 0, N.Patch(root))                   # quedan 2,5 pulsos: corchea + blanca
    ties = lambda mi: [[t.get("type") for t in e.findall("tie")] for e in notes_of(root, mi)]
    assert seq(root) == ["C5:quarter.", "D5:eighth", "D5:half"] and ties(0) == [[], ["start"], ["stop", "start"]]
    assert seq(root, 1) == ["D5:quarter.", "r:eighth", "r:half"] and ties(1)[0] == ["stop"]
    root = score(MREST.format(d=8))                                       # al final de la obra: lo que cabe
    cur = N.enter(root, ids(root)[0], "C", "half", 0, N.Patch(root)).cursor
    r = N.enter(root, cur, "E", "whole", 0, N.Patch(root))
    assert seq(root) == ["C5:half", "E5:half"] and r.cursor is None


def test_paste_a_chord_at_the_cursor():
    root = score(n("C") + n("E", chord=True) + n("G", chord=True) + n("D") + n("E") + n("F"), MREST.format(d=8))
    i = N.info(root, ids(root)[0])
    assert i["pitches"] == [["C", 0, 4], ["E", 0, 4], ["G", 0, 4]]
    r = N.enter(root, ids(root)[3], None, "half", 0, N.Patch(root), pitches=i["pitches"])    # sobre el Re
    assert seq(root) == ["C4:quarter", "+E4:quarter", "+G4:quarter", "C4:half", "+E4:half", "+G4:half", "F4:quarter"]
    N.enter(root, ids(root)[6], None, "half", 0, N.Patch(root), pitches=i["pitches"])        # no cabe: sigue ligado
    assert seq(root, 1)[:3] == ["C4:quarter", "+E4:quarter", "+G4:quarter"]
    assert all(e.find("tie").get("type") == "stop" for e in notes_of(root, 1)[:3])
    N.enter(root, ids(root, 1)[-1], None, "quarter", 0, N.Patch(root), pitches=[])          # silencio
    assert voice_total(root, 1) == 4


def test_cut_turns_the_whole_chord_into_a_rest():
    root = score(n("C") + n("E", chord=True) + n("D") + n("E") + n("F"))
    N.to_rest(root, ids(root)[1], N.Patch(root), whole=True)
    assert seq(root) == ["r:quarter", "D4:quarter", "E4:quarter", "F4:quarter"]


def test_lengthening_past_the_barline_ties_into_the_next_bar():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    last = ids(root)[3]
    r = N.set_length(root, last, "half", 0, N.Patch(root))
    assert r.select == last
    assert seq(root) == ["C4:quarter", "D4:quarter", "E4:quarter", "F4:quarter"]
    assert seq(root, 1) == ["F4:quarter", "r:quarter", "r:half"]
    assert notes_of(root)[3].find("tie").get("type") == "start"


def test_every_operation_undoes_and_redoes_exactly():
    """Con notas ligadas entre compases (y una ligadura rota de antes, que las reglas arreglan al pasar), cada
    operación deshecha deja la partitura idéntica, y rehecha, igual que tras hacerla."""
    a = n("E").replace("<voice>", '<tie type="start"/><voice>')
    b = n("E").replace("<voice>", '<tie type="stop"/><voice>')
    broken = n("A", d=8).replace("<voice>", '<tie type="start"/><voice>')    # en el compás vecino, no liga con nada
    def fresh():
        return score(n("C") + n("D") + n("E") + a, b + n("F") + n("G") + n("A"), broken)
    ops = [lambda r, p: N.add_to_chord(r, ids(r, 1)[1], interval=3, patch=p),
           lambda r, p: N.set_length(r, ids(r, 1)[1], "half", 0, p),
           lambda r, p: N.set_length(r, ids(r)[3], "half", 0, p),             # pasa de compás: ligada
           lambda r, p: N.to_rest(r, ids(r, 1)[0], p),
           lambda r, p: N.enter(r, ids(r, 1)[2], "B", "whole", 0, p),
           lambda r, p: N.move_pitch(r, ids(r)[3], "chromatic", 1, p),
           lambda r, p: N.respell(r, ids(r)[0], p),
           lambda r, p: N.transpose(r, None, 0, 1, 7, 4, p),
           lambda r, p: N.enter(r, ids(r)[0], None, "16th", 0, p, pitches=[("C", 1, 4), ("E", 0, 4)])]
    for k, op in enumerate(ops):
        root = fresh()
        before = ET.tostring(root)
        p = N.Patch(root)
        op(root, p)
        after = ET.tostring(root)
        p.swap()
        assert ET.tostring(root) == before, f"operación {k}: deshacer"
        p.swap()
        assert ET.tostring(root) == after, f"operación {k}: rehacer"

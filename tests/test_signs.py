"""Signos (core/signs.py, etapa 3 de la 2.0), con partituras sintéticas: articulaciones, ligaduras, matices que
suenan, reguladores, tresillos, adornos, letra, cifrados, textos, tempo, letras de ensayo y saltos."""
import base64
import io
import xml.etree.ElementTree as ET

import pytest

from partituras.core import notes as N
from partituras.core import signs as S
from test_notes import ids, n, notes_of, score, seq


def P(root):
    return N.Patch(root)


def vrv(root):
    """El toolkit de Verovio con la partitura cargada (para el dibujo y la reproducción)."""
    import verovio
    from partituras.core.render import RESOURCES
    tk = verovio.toolkit(False)
    tk.setResourcePath(RESOURCES)
    tk.setInputFrom("musicxml")
    assert tk.loadData(ET.tostring(root, encoding="unicode"))
    return tk


def midi_notes(root):
    import mido
    tk = vrv(root)
    mid = mido.MidiFile(file=io.BytesIO(base64.b64decode(tk.renderToMIDI())))
    out, tempos = [], []
    for t in mid.tracks:
        for m in t:
            if m.type == "note_on" and m.velocity:
                out.append(m.velocity)
            elif m.type == "set_tempo":
                tempos.append(round(mido.tempo2bpm(m.tempo)))
    return out, tempos


def played_measures(root):
    tk = vrv(root)
    tm = tk.renderToTimemap({"includeMeasures": True, "includeRests": True})
    mids = [m.get("id") for m in root.find("part").findall("measure")]
    return [mids.index(ev["measureOn"].split("-rend")[0]) + 1 for ev in tm if ev.get("measureOn")]


def notations(el):
    nt = el.find("notations")
    return [c.tag for c in nt.iter() if c is not nt] if nt is not None else []


# ───────────────────────── articulaciones y adornos ─────────────────────────

def test_articulation_toggles_on_a_range_and_replaces_its_group():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a, b, c, d = ids(root)
    S.articulation(root, a, "staccato", P(root), to=c)
    assert [("staccato" in notations(e)) for e in notes_of(root)] == [True, True, True, False]
    S.articulation(root, b, "staccatissimo", P(root))           # mismo grupo: sustituye
    assert "staccato" not in notations(notes_of(root)[1]) and "staccatissimo" in notations(notes_of(root)[1])
    S.articulation(root, a, "accent", P(root))                  # otro grupo: se suma
    assert {"staccato", "accent"} <= set(notations(notes_of(root)[0]))
    S.articulation(root, a, "staccato", P(root), to=c)          # no lo tenían todas: se pone a las que faltan
    S.articulation(root, a, "staccato", P(root), to=c)          # ahora sí: se quita
    assert not any("staccato" in notations(e) for e in notes_of(root))
    assert notes_of(root)[2].find("notations") is None          # sin <notations> vacíos


def test_fermata_on_a_rest_but_not_an_accent():
    root = score(n("C") + '<note><rest/><duration>2</duration><voice>1</voice><type>quarter</type></note>'
                 + n("E", d=4))
    r = ids(root)[1]
    S.articulation(root, r, "fermata", P(root))
    assert "fermata" in notations(notes_of(root)[1])
    with pytest.raises(N.NoteError):
        S.articulation(root, r, "accent", P(root))


def test_ornaments_are_one_at_a_time():
    root = score(n("C", d=8))
    a = ids(root)[0]
    S.articulation(root, a, "trill-mark", P(root))
    S.articulation(root, a, "mordent", P(root))
    assert notations(notes_of(root)[0]) == ["ornaments", "mordent"]
    vrv(root)


# ───────────────────────── ligaduras de expresión ─────────────────────────

def test_slur_to_the_next_note_across_the_barline_and_back_off():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    last = ids(root)[3]
    S.slur(root, last, P(root))
    start = notes_of(root)[3].find("notations/slur")
    stop = notes_of(root, 1)[0].find("notations/slur")
    assert start.get("type") == "start" and stop.get("type") == "stop" and start.get("number") == stop.get("number")
    S.slur(root, last, P(root))                                   # otra vez en la misma nota: se quita
    assert not root.findall(".//slur")


def test_overlapping_slurs_get_different_numbers():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a, b, c, d = ids(root)
    S.slur(root, a, P(root), to=c)
    S.slur(root, b, P(root), to=d)
    nums = {s.get("number") for s in root.findall(".//slur")}
    assert nums == {"1", "2"}
    vrv(root)


# ───────────────────────── matices y reguladores ─────────────────────────

def test_dynamics_are_written_before_the_note_and_are_heard():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G") + n("A") + n("B") + n("C", o=5))
    first, third = ids(root)[0], ids(root)[2]
    S.dynamic(root, first, "p", P(root))
    S.dynamic(root, third, "f", P(root))
    m = root.find("part/measure")
    kids = [c.tag for c in m if c.tag in ("direction", "note")]
    assert kids[:2] == ["direction", "note"]
    vel, _ = midi_notes(root)
    assert vel[:2] == [vel[0]] * 2 and vel[0] < 60                 # p
    assert all(v > 85 for v in vel[2:])                            # f, también en el compás siguiente
    S.dynamic(root, third, "f", P(root))                           # el mismo otra vez: se quita y vuelve a p
    vel, _ = midi_notes(root)
    assert max(vel) < 60


def test_dynamics_do_not_touch_what_comes_before_the_first_mark():
    root = score(n("C") + n("D") + n("E") + n("F"))
    notes_of(root)[0].set("dynamics", "77")                        # intensidad medida en un audio
    S.dynamic(root, ids(root)[2], "pp", P(root))
    assert notes_of(root)[0].get("dynamics") == "77" and notes_of(root)[1].get("dynamics") is None
    assert notes_of(root)[2].get("dynamics") == notes_of(root)[3].get("dynamics")


def test_sforzando_is_one_note_and_back():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a, b, c, d = ids(root)
    S.dynamic(root, a, "p", P(root))
    S.dynamic(root, c, "sfz", P(root))
    vel, _ = midi_notes(root)
    assert vel[2] > vel[1] + 30 and vel[3] == vel[1]


def test_crescendo_rises_to_the_next_mark():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    a, b, c, d = ids(root)
    S.dynamic(root, a, "p", P(root))
    S.dynamic(root, ids(root, 1)[0], "f", P(root))
    S.hairpin(root, a, "crescendo", P(root), to=d)
    assert len(root.findall(".//wedge")) == 2
    vel, _ = midi_notes(root)
    assert vel == sorted(vel) and vel[0] < vel[3] < vel[4]
    S.hairpin(root, a, "diminuendo", P(root))                      # en la misma nota, del otro tipo: se cambia
    assert {w.get("type") for w in root.iter("wedge")} == {"diminuendo", "stop"}
    S.hairpin(root, a, "diminuendo", P(root))                      # del mismo: se quita
    assert not root.findall(".//wedge")


# ───────────────────────── tresillos ─────────────────────────

def test_triplet_is_filled_with_letters_and_can_be_undone():
    root = score(n("C") + n("D") + n("E") + n("F"))
    b = ids(root)[1]
    res = S.make_tuplet(root, b, 3, P(root))
    assert res.cursor == b
    assert seq(root)[1:4] == ["D4:eighth", "r:eighth", "r:eighth"]
    assert all(e.findtext("time-modification/actual-notes") == "3" for e in notes_of(root)[1:4])
    cur = b
    for step in "EFG":
        r = N.enter(root, cur, step, "whole", 0, P(root))           # la figura la da el tresillo
        cur = r.cursor
    assert seq(root) == ["C4:quarter", "E4:eighth", "F4:eighth", "G4:eighth", "E4:quarter", "F4:quarter"]
    assert cur == ids(root)[4]
    marks = [notations(e) for e in notes_of(root)[1:4]]
    assert marks[0] == ["tuplet"] and marks[1] == [] and marks[2] == ["tuplet"]
    tk = vrv(root)
    assert "tuplet" in tk.renderToSVG(1)
    S.remove_tuplet(root, ids(root)[2], P(root))
    assert seq(root) == ["C4:quarter", "E4:quarter", "E4:quarter", "F4:quarter"]


def test_a_rest_inside_a_triplet_keeps_the_bracket():
    root = score(n("C", d=4) + n("E", d=4))
    S.make_tuplet(root, ids(root)[0], 3, P(root))             # tresillo de negras
    last = ids(root)[2]
    N.enter(root, last, "G", "quarter", 0, P(root))
    N.to_rest(root, last, P(root))
    assert notations(notes_of(root)[2]) == ["tuplet"]
    assert seq(root)[:3] == ["C4:quarter", "r:quarter", "r:quarter"]


def test_quintuplet_and_duplet_rules():
    root = score(n("C", d=4) + n("E", d=4))
    S.make_tuplet(root, ids(root)[0], 5, P(root))
    assert [e.findtext("type") for e in notes_of(root)[:5]] == ["eighth"] * 5
    with pytest.raises(N.NoteError, match="puntillo"):
        S.make_tuplet(root, ids(root)[5], 2, P(root))
    with pytest.raises(N.NoteError):
        S.make_tuplet(root, ids(root)[1], 3, P(root))            # ya está en un grupo
    root = score(n("C", d=3) + n("D", d=3), beats=6, beat_type=8)
    S.make_tuplet(root, ids(root)[0], 2, P(root))                  # dosillo en 6/8
    assert seq(root)[:2] == ["C4:eighth", "r:eighth"]
    assert notes_of(root)[0].findtext("time-modification/normal-notes") == "3"
    vrv(root)


def test_tuplets_keep_the_measure_full_for_music21():
    from music21 import converter
    root = score(n("C") + n("D") + n("E") + n("F"))
    S.make_tuplet(root, ids(root)[0], 3, P(root))
    S.make_tuplet(root, ids(root)[3], 5, P(root))                  # el Re: ids cambian de sitio, buscamos D
    s = converter.parseData(ET.tostring(root, encoding="unicode"), format="musicxml")
    assert s.parts[0].getElementsByClass("Measure")[0].duration.quarterLength == 4


# ───────────────────────── notas de adorno ─────────────────────────

def test_grace_note_before_and_delete():
    root = score(n("C") + n("D") + n("E") + n("F"))
    b = ids(root)[1]
    res = S.grace(root, b, True, P(root))
    g = notes_of(root)[1]
    assert g.find("grace").get("slash") == "yes" and g.get("id") == res.select and g.find("duration") is None
    N.move_pitch(root, res.select, "diatonic", 1, P(root))          # se cambia con las flechas
    assert N.pitch_of(notes_of(root)[1])[0] == "E"
    vrv(root)
    r = N.to_rest(root, res.select, P(root))
    assert r.select == b and len(notes_of(root)) == 4


# ───────────────────────── letra y cifrados ─────────────────────────

def test_lyrics_hyphenate_and_skip_rests():
    rest = '<note><rest/><duration>2</duration><voice>1</voice><type>quarter</type></note>'
    root = score(n("C") + n("D") + rest + n("F"), n("G", d=8))
    a = ids(root)[0]
    r1 = S.lyric(root, a, "Ma", True, 1, P(root))
    r2 = S.lyric(root, r1.cursor, "rí", True, 1, P(root))
    assert r2.cursor == ids(root)[3]                               # salta el silencio
    r3 = S.lyric(root, r2.cursor, "a", False, 1, P(root))
    S.lyric(root, r3.cursor, "va", False, 1, P(root))
    syl = [(e.findtext("lyric/text"), e.findtext("lyric/syllabic")) for e in notes_of(root) + notes_of(root, 1)
           if e.find("lyric") is not None]
    assert syl == [("Ma", "begin"), ("rí", "middle"), ("a", "end"), ("va", "single")]
    S.lyric(root, a, "", False, 1, P(root))
    assert notes_of(root)[0].find("lyric") is None
    with pytest.raises(N.NoteError):
        S.lyric(root, ids(root)[2], "x", False, 1, P(root))


@pytest.mark.parametrize("text,step,alter,kind,bass", [
    ("Cm7", "C", 0, "minor-seventh", None), ("F#maj7/A", "F", 1, "major-seventh", "A"),
    ("Sib7", "B", -1, "dominant", None), ("Lam", "A", 0, "minor", None), ("Do/Mi", "C", 0, "major", "E"),
    ("Bb", "B", -1, "major", None), ("Ebm7b5", "E", -1, "half-diminished", None), ("G7sus4", "G", 0, "other", None),
    ("Solm", "G", 0, "minor", None), ("Ab°7", "A", -1, "diminished-seventh", None),
])
def test_chord_symbols(text, step, alter, kind, bass):
    h = S.parse_chord(text)
    assert h.findtext("root/root-step") == step and N._int(h.findtext("root/root-alter")) == alter
    assert h.findtext("kind") == kind and h.findtext("bass/bass-step") == bass
    assert S.chord_text(h) == text


def test_chord_symbol_errors():
    for bad in ("", "H7", "Xm"):
        with pytest.raises(N.NoteError):
            S.parse_chord(bad)


def test_harmony_is_replaced_and_the_cursor_moves_on():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a = ids(root)[0]
    r = S.harmony(root, a, "Do", P(root))
    assert r.cursor == ids(root)[1]
    S.harmony(root, a, "Lam7", P(root))
    hs = root.findall(".//harmony")
    assert len(hs) == 1 and S.chord_text(hs[0]) == "Lam7"
    assert "Lam7" in vrv(root).renderToSVG(1)
    S.harmony(root, a, "", P(root))
    assert not root.findall(".//harmony")


# ───────────────────────── textos, tempo y ensayo ─────────────────────────

def test_text_above_and_below_replaces_itself():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a = ids(root)[1]
    S.text(root, a, "dolce", "below", True, P(root))
    S.text(root, a, "cantabile", "below", True, P(root))
    ws = root.findall(".//words")
    assert [w.text for w in ws] == ["cantabile"] and ws[0].get("font-style") == "italic"
    assert S.marks(root, a)["text"] == "cantabile"
    S.text(root, a, "", "below", True, P(root))
    assert not root.findall(".//words")


def two_parts():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8), n("A", d=8))
    part = root.find("part")
    p2 = ET.fromstring(ET.tostring(part))
    p2.set("id", "P2")
    root.append(p2)
    sp = ET.fromstring('<score-part id="P2"><part-name>Clarinete</part-name></score-part>')
    root.find("part-list").append(sp)
    N.ensure_ids(root)
    return root


def test_tempo_goes_on_the_first_part_and_changes_playback():
    root = two_parts()
    second = root.findall("part")[1]
    target = second.findall("measure")[0].findall("note")[2].get("id")     # tercera negra de la 2.ª parte
    S.tempo(root, target, 90, "quarter", 0, "Andante", P(root))
    d = root.find("part/measure").findall("direction")
    assert len(d) == 1 and d[0].find(".//per-minute").text == "90" and d[0].find("sound").get("tempo") == "90"
    kids = [c for c in root.find("part/measure") if c.tag in ("direction", "note")]
    assert kids.index(d[0]) == 2                                        # justo antes de la tercera nota
    assert second.find(".//direction") is None
    assert S.marks(root, target)["tempo"]["bpm"] == "90"
    _, tempos = midi_notes(root)
    assert 90 in tempos
    S.tempo(root, target, 60, "quarter", 1, "", P(root))                # negra con puntillo = 60 → 90 negras
    d = root.find("part/measure").findall("direction")
    assert len(d) == 1 and d[0].find("sound").get("tempo") == "90" and d[0].find(".//beat-unit-dot") is not None
    S.tempo(root, target, None, "quarter", 0, "", P(root))
    assert root.find("part/measure").find("direction") is None


def test_rehearsal_letters_stay_in_order():
    root = score(*([n("C", d=8)] * 5))
    S.rehearsal(root, 3, None, P(root))
    assert S.rehearsal_in(root, 3) == "A"
    S.rehearsal(root, 1, None, P(root))
    assert (S.rehearsal_in(root, 1), S.rehearsal_in(root, 3)) == ("A", "B")
    S.rehearsal(root, 4, "Trío", P(root))                                # lo escrito a mano se respeta
    S.rehearsal(root, 1, None, P(root))                                  # quitar
    assert (S.rehearsal_in(root, 1), S.rehearsal_in(root, 3), S.rehearsal_in(root, 4)) == (None, "A", "Trío")
    vrv(root)


# ───────────────────────── saltos ─────────────────────────

def test_da_capo_al_fine_is_played():
    root = score(n("C", d=8), n("D", d=8), n("E", d=8))
    S.jump(root, 1, "fine", P(root))
    S.jump(root, 2, "dc_fine", P(root))
    assert played_measures(root) == [1, 2, 3, 1, 2]
    assert S.jumps_in(root, 2) == ["dc_fine"]


def test_dal_segno_al_coda_is_played_in_every_part():
    root = two_parts()
    for k in range(3):                                                   # 6 compases
        for part in root.findall("part"):
            part.append(ET.fromstring(f'<measure number="{4 + k}">{n("F", d=8)}</measure>'))
    N.ensure_ids(root)
    S.jump(root, 1, "segno", P(root))
    S.jump(root, 2, "tocoda", P(root))
    S.jump(root, 3, "ds_coda", P(root))
    S.jump(root, 4, "coda", P(root))
    assert played_measures(root) == [1, 2, 3, 4, 2, 3, 5, 6]
    tk = vrv(root)
    tm = tk.renderToTimemap({"includeMeasures": False, "includeRests": True})
    second = {e.get("id") for e in root.findall("part")[1].iter("note")}
    heard = [i.split("-rend")[0] for ev in tm for i in ev.get("on", []) if i.split("-rend")[0] in second]
    assert len(heard) == 4 + 7                                           # la 2.ª parte también salta


def test_jumps_toggle_and_one_return_per_measure():
    root = score(n("C", d=8), n("D", d=8))
    S.jump(root, 1, "dc", P(root))
    S.jump(root, 1, "ds", P(root))
    assert S.jumps_in(root, 1) == ["ds"]
    S.jump(root, 1, "ds", P(root))
    assert S.jumps_in(root, 1) == []


# ───────────────────────── deshacer ─────────────────────────

def test_every_sign_undoes_and_redoes_exactly():
    a = n("E").replace("<voice>", '<tie type="start"/><voice>')
    b = n("E").replace("<voice>", '<tie type="stop"/><voice>')

    def fresh():
        return score(n("C") + n("D") + n("E") + a, b + n("F") + n("G") + n("A"), n("B", d=8))
    ops = [lambda r, p: S.articulation(r, ids(r)[0], "accent", p, to=ids(r, 1)[1]),
           lambda r, p: S.slur(r, ids(r)[2], p, to=ids(r, 1)[2]),
           lambda r, p: S.dynamic(r, ids(r)[1], "mf", p),
           lambda r, p: S.hairpin(r, ids(r)[0], "crescendo", p, to=ids(r, 1)[3]),
           lambda r, p: S.make_tuplet(r, ids(r)[3], 3, p),                  # nota ligada al compás siguiente
           lambda r, p: S.grace(r, ids(r, 1)[0], False, p),
           lambda r, p: S.lyric(r, ids(r)[0], "la", True, 1, p),
           lambda r, p: S.harmony(r, ids(r, 1)[0], "G7", p),
           lambda r, p: S.text(r, ids(r)[0], "dolce", "below", True, p),
           lambda r, p: S.tempo(r, ids(r)[2], 100, "quarter", 0, "Allegro", p),
           lambda r, p: S.rehearsal(r, 1, None, p),
           lambda r, p: S.jump(r, 2, "dc", p)]
    for k, op in enumerate(ops):
        root = fresh()
        before = ET.tostring(root)
        p = N.Patch(root)
        op(root, p)
        after = ET.tostring(root)
        assert after != before, f"operación {k}: no cambia nada"
        p.swap()
        assert ET.tostring(root) == before, f"operación {k}: deshacer"
        p.swap()
        assert ET.tostring(root) == after, f"operación {k}: rehacer"


def test_marks_for_the_menus():
    root = score(n("C") + n("D") + n("E") + n("F"))
    a = ids(root)[0]
    S.articulation(root, a, "tenuto", P(root))
    S.dynamic(root, a, "mp", P(root))
    S.slur(root, a, P(root))
    S.lyric(root, a, "sol", False, 1, P(root))
    m = S.marks(root, a)
    assert m["marks"] == ["tenuto"] and m["dynamic"] == "mp" and m["slur"] and m["lyrics"] == {"1": "sol"}


def test_api_signs_redraw_their_page_undo_and_sound(tmp_path):
    """Por la app: un signo redibuja solo su página y la nota elegida trae sus signos; los saltos van por
    compás; deshacer vuelve atrás; al reproducir, D.C. repite y el matiz suena; lo guardado los lleva."""
    from partituras.app import Api

    class Win:
        title = ""
    root = score(*([n("C") + n("D") + n("E") + n("F")] * 30))
    f = tmp_path / "x.musicxml"
    f.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode"))
    api = Api()
    api.bind(Win())
    assert api.open_path(str(f))["pages"] and api.notes_begin()["ok"]
    start = api._doc.musicxml()
    tree = api._doc.tree()
    first = tree.find("part").find("measure").find("note").get("id")
    third = tree.find("part").find("measure").findall("note")[2].get("id")
    r = api.note_edit("articulation", {"id": first, "kind": "staccato", "to": third})
    assert r["info"]["marks"] == ["staccato"] and [p["n"] for p in r["pages"]] == [1]
    assert api.note_edit("span", {"id": first, "to": third})["ids"] == [e.get("id") for e in
                                                                         tree.find("part/measure").findall("note")[:3]]
    r = api.note_edit("dynamic", {"id": first, "kind": "pp"})
    assert r["info"]["dynamic"] == "pp"
    r = api.note_edit("jump", {"id": "", "measure": 1, "kind": "dc"})
    assert "error" not in r and api.note_edit("measure_signs", {"id": "", "measure": 1})["jumps"] == ["dc"]
    assert "error" in api.note_edit("tuplet", {"id": first, "n": 8})
    ev = api.playback()
    assert len(ev["notes"]) == 30 * 4 + 2 * 4                          # D.C. tras el compás 2: 2 compases más
    vel, _ = midi_notes(api._doc.tree())
    assert max(vel) < 45                                                # pp desde el principio, en toda la obra
    for _ in range(3):
        assert api.undo_score()["patch"]
    assert api._doc.musicxml() == start
    api.redo_score()
    assert api.save().get("saved") and "<staccato" in f.read_text()


# ───────────────────────── con el ratón: estirar y mover ─────────────────────────

def _sid(root, tag, kind):
    return next(e.get("id") for e in root.iter(tag) if e.get("type") == kind)


def test_drag_the_end_of_a_slur_to_another_note_and_across_its_start():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    a, b, c, d = ids(root)
    S.slur(root, a, P(root), to=b)
    sid = _sid(root, "slur", "start")
    S.span_end(root, sid, "stop", ids(root, 1)[0], P(root))         # el final, al compás siguiente
    assert notes_of(root)[0].find("notations/slur").get("type") == "start"
    assert notes_of(root, 1)[0].find("notations/slur").get("type") == "stop"
    assert notes_of(root)[1].find("notations") is None
    S.span_end(root, sid, "start", c, P(root))                       # el principio, más adelante
    assert notes_of(root)[2].find("notations/slur").get("id") == sid  # sigue siendo la misma: se puede volver a agarrar
    assert len(root.findall(".//slur")) == 2
    S.span_end(root, sid, "stop", a, P(root))                        # el final antes del principio: se dan la vuelta
    assert notes_of(root)[0].find("notations/slur").get("type") == "start"
    assert notes_of(root)[2].find("notations/slur").get("type") == "stop"
    with pytest.raises(N.NoteError):
        S.span_end(root, sid, "stop", a, P(root))                    # de una nota a ella misma, no
    vrv(root)


def test_drag_the_end_of_a_hairpin_keeps_the_sound_right():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G") + n("A") + n("B") + n("C", o=5))
    a, b, c, d = ids(root)
    S.dynamic(root, a, "p", P(root))
    S.dynamic(root, ids(root, 1)[3], "f", P(root))
    S.hairpin(root, a, "crescendo", P(root), to=b)
    wid = _sid(root, "wedge", "crescendo")
    S.span_end(root, wid, "stop", ids(root, 1)[2], P(root))
    assert len(root.findall(".//wedge")) == 2
    vel, _ = midi_notes(root)
    assert vel == sorted(vel) and vel[0] < vel[3] < vel[6]          # sube de forma continua hasta el f
    stop_measure = [m for m in root.find("part").findall("measure") if m.find(".//wedge[@type='stop']") is not None]
    assert len(stop_measure) == 1 and stop_measure[0] is root.find("part").findall("measure")[1]


def test_move_a_dynamic_a_text_and_a_chord_to_another_note():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    a, b, c, d = ids(root)
    S.dynamic(root, a, "p", P(root))
    S.text(root, a, "dolce", "above", True, P(root))
    S.harmony(root, a, "Do7", P(root))
    S.dynamic(root, c, "f", P(root))
    S.move_mark(root, a, "dynam", "", ids(root, 1)[0], P(root))     # p, al compás siguiente
    S.move_mark(root, a, "dir", "dolce", b, P(root))
    S.move_mark(root, a, "harm", "Do7", d, P(root))
    assert S.marks(root, ids(root, 1)[0])["dynamic"] == "p" and S.marks(root, a)["dynamic"] is None
    m0 = root.find("part").findall("measure")[0]
    kids = list(m0)
    assert kids.index(next(x for x in m0.findall("direction") if x.find(".//words") is not None)) == kids.index(notes_of(root)[1]) - 1
    assert kids.index(m0.find("harmony")) < kids.index(notes_of(root)[3])
    vel, _ = midi_notes(root)
    assert vel[2] == vel[3] > vel[4]                                 # el f rige hasta el p que ahora va detrás
    with pytest.raises(N.NoteError):
        S.move_mark(root, a, "tempo", "", b, P(root))                # en ese compás no hay tempo


def test_move_tempo_and_undo_exactly():
    root = score(n("C") + n("D") + n("E") + n("F"), n("G", d=8))
    a, b, c, d = ids(root)
    S.tempo(root, a, 90, "quarter", 0, "Andante", P(root))
    before = ET.tostring(root)
    p = P(root)
    S.move_mark(root, a, "tempo", "Andante ♩ = 90", ids(root, 1)[0], p)
    after = ET.tostring(root)
    assert root.find("part").findall("measure")[1].find(".//metronome") is not None
    assert root.find("part").findall("measure")[0].find(".//metronome") is None
    p.swap()
    assert ET.tostring(root) == before
    p.swap()
    assert ET.tostring(root) == after
    _, tempos = midi_notes(root)
    assert 90 in tempos


def _two_parts(*measures):
    """Dos partes iguales (copia de la primera, con ids nuevos)."""
    import copy
    root = score(*measures)
    pl, p1 = root.find("part-list"), root.find("part")
    sp = copy.deepcopy(pl.find("score-part")); sp.set("id", "P2"); pl.append(sp)
    p2 = copy.deepcopy(p1); p2.set("id", "P2")
    for el in p2.iter():
        el.attrib.pop("id", None)
    p2.set("id", "P2"); root.append(p2)
    N.ensure_ids(root)
    return root


def test_move_a_text_between_two_staves_stays_in_its_part():
    """En el dibujo, un texto debajo de la 1.ª parte queda entre dos pentagramas: la interfaz manda una nota de cada uno
    y el archivo decide (va debajo: es de la de encima)."""
    root = _two_parts(n("C") + n("D") + n("E") + n("F"))
    up, down = ids(root), [e.get("id") for e in root.findall("part")[1].find("measure").findall("note")]
    S.text(root, up[0], "dolce", "below", True, P(root))
    S.harmony(root, down[1], "Sol7", P(root))                         # va encima: es de la de debajo
    S.move_mark(root, {"below": up[0], "above": down[0]}, "dir", "dolce", {"below": up[2], "above": down[2]}, P(root))
    assert S.marks(root, up[2])["text"] == "dolce" and not any(S.marks(root, i)["text"] for i in down)
    S.move_mark(root, {"below": up[1], "above": down[1]}, "harm", "Sol7", {"below": up[3], "above": down[3]}, P(root))
    assert S.marks(root, down[3])["harmony"] == "Sol7" and not S.marks(root, up[3])["harmony"]
    vrv(root)

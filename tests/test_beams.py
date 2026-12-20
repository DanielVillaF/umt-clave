"""Barras de las corcheas (core/notes.py y la orden «beams» de core/signs.py): por pulsos o de medio compás (en 4/4,
de 4 en 4, como se escribe la batería), unir y separar a mano, y que la elección se mantenga al editar."""
import xml.etree.ElementTree as ET

import pytest

from partituras.core import notes as N
from partituras.core import signs as S

TYPE = {1: "16th", 2: "eighth", 4: "quarter", 8: "half"}


def note(d, step="C", rest=False):
    """Una nota (o silencio) de d semicorcheas (divisions = 4)."""
    body = "<rest/>" if rest else f"<pitch><step>{step}</step><octave>5</octave></pitch>"
    return f"<note>{body}<duration>{d}</duration><voice>1</voice><type>{TYPE[d]}</type></note>"


def score(*measures, beats=4, drums=True):
    clef = "<sign>percussion</sign>" if drums else "<sign>G</sign><line>2</line>"
    ms = []
    for k, body in enumerate(measures):
        at = (f"<attributes><divisions>4</divisions><time><beats>{beats}</beats><beat-type>4</beat-type></time>"
              f"<clef>{clef}</clef></attributes>") if k == 0 else ""
        ms.append(f'<measure number="{k + 1}">{at}{body}</measure>')
    root = ET.fromstring('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Batería</part-name>'
                         '</score-part></part-list><part id="P1">' + "".join(ms) + "</part></score-partwise>")
    N.ensure_ids(root)
    return root


def notes(root, mi=0):
    return root.find("part").findall("measure")[mi].findall("note")


def groups(root, mi=0):
    """Tamaño de cada grupo de barra 1 del compás: [4, 4] = dos grupos de cuatro; 0 = nota sin barra."""
    out, cur = [], 0
    for el in notes(root, mi):
        b = N._beam1(el)
        if b is None:
            if cur:
                out.append(cur)
            out.append(0)
            cur = 0
            continue
        cur += 1
        if b == "end":
            out.append(cur)
            cur = 0
    return out


def rebeam(root, mi=0, mode=None):
    bar = N.Bar(root, 0, mi)
    for k in bar.order:
        N.fix_beams(bar, k, mode)


EIGHTS = note(2) * 8


def test_drums_default_to_half_bar_and_other_parts_to_beats():
    drums, flute = score(EIGHTS), score(EIGHTS, drums=False)
    rebeam(drums)
    rebeam(flute)
    assert groups(drums) == [4, 4]
    assert groups(flute) == [2, 2, 2, 2]


def test_half_bar_keeps_sixteenths_by_beat_and_never_crosses_the_middle():
    root = score(note(2) * 4 + note(1) * 4 + note(2) * 2)
    rebeam(root, mode="medio")
    assert groups(root) == [4, 4, 2]
    assert [b.text for b in notes(root)[4].findall("beam")] == ["begin", "begin"]


def test_three_four_joins_the_whole_bar():
    root = score(note(2) * 6, beats=3)
    rebeam(root, mode="medio")
    assert groups(root) == [6]


def test_the_choice_survives_an_edit_of_the_bar():
    root = score(EIGHTS, EIGHTS)
    S.beams(root, notes(root)[0].get("id"), "pulso", N.Patch(root), to=notes(root, 1)[-1].get("id"))
    assert groups(root) == groups(root, 1) == [2, 2, 2, 2]
    N.to_rest(root, notes(root)[0].get("id"), N.Patch(root))         # se rehacen las barras: siguen por pulsos
    assert groups(root) == [0, 0, 2, 2, 2]
    S.beams(root, notes(root)[1].get("id"), "medio", N.Patch(root))
    assert groups(root) == [0, 3, 4]
    N.to_rest(root, notes(root)[-1].get("id"), N.Patch(root))        # y ahora, de medio compás
    assert groups(root) == [0, 3, 3, 0]
    # una parte sin barras de pista en su compás mira el de antes
    root = score(EIGHTS, note(2) * 4 + note(4) * 2, drums=False)        # el 2.º, sin barras
    S.beams(root, notes(root)[0].get("id"), "medio", N.Patch(root))
    N.to_rest(root, notes(root, 1)[-1].get("id"), N.Patch(root))
    assert groups(root, 1) == [4, 0, 0]


def test_join_and_split_by_hand_and_undo():
    root = score(EIGHTS, drums=False)
    rebeam(root)
    ids = [e.get("id") for e in notes(root)]
    p = N.Patch(root)
    S.beams(root, ids[1], "unir", p, to=ids[4])
    assert groups(root) == [0, 4, 0, 2]
    S.beams(root, ids[2], "separar", N.Patch(root))
    assert groups(root) == [0, 0, 0, 2, 0, 2]
    p.swap()
    assert groups(root) == [2, 2, 2, 2]
    with pytest.raises(N.NoteError):
        S.beams(root, ids[0], "unir", N.Patch(root))             # una sola nota: nada que unir


def test_join_refuses_rests_in_between():
    root = score(note(2) * 2 + note(2, rest=True) + note(2) * 5, drums=False)
    rebeam(root)
    ids = [e.get("id") for e in notes(root)]
    with pytest.raises(N.NoteError):
        S.beams(root, ids[0], "unir", N.Patch(root), to=ids[3])


def test_transcribed_drums_get_half_bar_beams():
    from partituras.core.transcribe import _drum_beams_xml
    root = score(EIGHTS)
    rebeam(root, mode="pulso")
    xml = _drum_beams_xml(ET.tostring(root, encoding="unicode"))
    assert groups(ET.fromstring(xml)) == [4, 4]

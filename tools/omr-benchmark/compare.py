"""Compara un MusicXML reconocido por OMR con el original (verdad conocida).

Por cada pentagrama: secuencia de notas en orden temporal (los acordes se separan en sus notas, de grave
a agudo). Se alinean con distancia de edición (Levenshtein), que cuenta notas sobrantes, faltantes y erróneas.
  · altura    = acierto de la nota (MIDI), sin mirar la duración
  · completa  = acierto de nota + duración
Los pentagramas reconocidos se emparejan con los originales por máxima similitud (el OMR puede ordenar
o agrupar las partes de otra forma)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")
from music21 import converter, note, chord  # noqa: E402


def staves(path):
    sc = converter.parse(path)
    out = []
    for p in sc.parts:
        toks = []
        for el in p.flatten().notes:
            pitches = [el.pitch] if isinstance(el, note.Note) else sorted(el.pitches, key=lambda x: x.midi)
            for pt in pitches:
                toks.append((float(el.offset), pt.midi, round(float(el.quarterLength), 3)))
        toks.sort()
        out.append(toks)
    return out


def ed(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return prev[-1]


def score(gt_path, rec_path):
    gt, rec = staves(gt_path), staves(rec_path)
    total = sum(len(s) for s in gt)
    res = {}
    for kind, key in (("altura", lambda t: t[1]), ("completa", lambda t: (t[1], t[2]))):
        g = [[key(t) for t in s] for s in gt]
        r = [[key(t) for t in s] for s in rec]
        used, err = set(), 0
        for gs in g:  # emparejamiento voraz: cada original con el reconocido más parecido aún libre
            best, bi = len(gs), None
            for i, rs in enumerate(r):
                if i in used:
                    continue
                d = ed(gs, rs)
                if d < best:
                    best, bi = d, i
            if bi is not None:
                used.add(bi)
            err += best
        res[kind] = max(0.0, 1 - err / total)
    res["notas_orig"] = total
    res["notas_rec"] = sum(len(s) for s in rec)
    res["pentagramas"] = f"{len(rec)}/{len(gt)}"
    return res


if __name__ == "__main__":
    import sys
    print(score(sys.argv[1], sys.argv[2]))

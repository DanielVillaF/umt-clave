"""Grabación real frente a su partitura (referencia simbólica, p. ej. badinerie_ref.py).

Métricas sobre la PARTITURA resultante (no sobre el audio):
  * notas: F1 de la alineación de secuencias de alturas (orden respetado, como un músico leería)
  * compás: de las notas acertadas, % que caen en el mismo punto del compás (anacrusa y tiempo fuerte bien)
  * figura: de las notas acertadas, % con la misma duración escrita (a la escala global elegida)
  * compases: nº de compases de la transcripción frente al de la referencia

Uso: python eval_real.py audio.mp3 [instrumento] [--compas 2/4]
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pdf-vector-benchmark"))


def score_notes(xml: str):
    """[(inicio absoluto en negras, midi, duración)], [(inicio, duración) por compás] de la 1.ª parte."""
    from bench import notes_of
    root = ET.fromstring(xml)
    notes, meta = notes_of(root)
    part = root.find("part")
    div, starts, t = 1, [], Fraction(0)
    for m in part.findall("measure"):
        a = m.find("attributes/divisions")
        if a is not None:
            div = int(a.text)
        pos = mx = Fraction(0)
        for el in m:
            if el.tag == "backup":
                pos -= Fraction(int(el.findtext("duration")), div)
            elif el.tag == "forward":
                pos += Fraction(int(el.findtext("duration")), div)
                mx = max(mx, pos)
            elif el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
                pos += Fraction(int(el.findtext("duration") or 0), div)
                mx = max(mx, pos)
        starts.append((t, mx))
        t += mx
    out = []
    for pi, ns in notes.items():
        for mi, on, midi, d, _ in ns:
            out.append((starts[mi][0] + on, midi, d))
    out.sort()
    # notas atadas: el MusicXML las da por separado; se unen (misma altura, contiguas)
    merged = []
    for n in out:
        if merged and merged[-1][1] == n[1] and merged[-1][0] + merged[-1][2] == n[0] and \
                getattr(n, "tie", False):
            merged[-1] = (merged[-1][0], n[1], merged[-1][2] + n[2])
        else:
            merged.append(n)
    return merged, starts


def align(ref, est):
    """Alineación de secuencias por altura (programación dinámica, coste 1 por hueco). → pares (i, j)."""
    n, m = len(ref), len(est)
    import numpy as np
    D = np.zeros((n + 1, m + 1), dtype=np.int32)
    D[:, 0] = np.arange(n + 1)
    D[0, :] = np.arange(m + 1)
    rp = [r[1] for r in ref]
    ep = [e[1] for e in est]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sub = D[i - 1, j - 1] + (0 if rp[i - 1] == ep[j - 1] else 2)
            D[i, j] = min(sub, D[i - 1, j] + 1, D[i, j - 1] + 1)
    i, j, pairs = n, m, []
    while i > 0 and j > 0:
        if rp[i - 1] == ep[j - 1] and D[i, j] == D[i - 1, j - 1]:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif D[i, j] == D[i - 1, j] + 1:
            i -= 1
        elif D[i, j] == D[i, j - 1] + 1:
            j -= 1
        else:
            i, j = i - 1, j - 1
    return pairs[::-1]


def evaluate(ref, ref_meas, est, est_meas):
    pairs = align(ref, est)
    tp = len(pairs)
    p = tp / max(1, len(est))
    r = tp / max(1, len(ref))
    f1 = 2 * p * r / (p + r) if p + r else 0
    best = None
    ref_starts = [s for s, _ in ref_meas]
    est_starts = [s for s, _ in est_meas]

    # referencia: compases incompletos (anacrusa + final de cada mitad) se emparejan: posición = métrica
    # continua desde la anacrusa (la anacrusa de 1 negra en 2/4 empieza en el 2.º tiempo)
    full = max(d for _, d in ref_meas)
    ref_off = (full - ref_meas[0][1]) % full

    def pos_in_bar(t, starts):
        if starts is ref_starts:
            return (t + ref_off) % full
        k = max(i for i, s in enumerate(starts) if s <= t)
        return t - starts[k]
    for k in (Fraction(1, 2), Fraction(1), Fraction(2)):
        dur_ok = sum(1 for i, j in pairs if est[j][2] * k == ref[i][2])
        bar_ok = sum(1 for i, j in pairs if pos_in_bar(est[j][0], est_starts) * k == pos_in_bar(ref[i][0], ref_starts))
        cand = (dur_ok + bar_ok, k, dur_ok, bar_ok)
        if best is None or cand > best:
            best = cand
    _, k, dur_ok, bar_ok = best
    return {"f1": f1, "p": p, "r": r, "bar": bar_ok / max(1, tp), "dur": dur_ok / max(1, tp), "k": k,
            "measures": (len(est_meas), len(ref_meas)), "n": (len(est), len(ref))}


def main():
    import badinerie_ref as REF
    from partituras.core import transcribe as T
    audio = sys.argv[1]
    inst = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else "todos"
    ts = sys.argv[sys.argv.index("--compas") + 1] if "--compas" in sys.argv else "2/4"
    res = T.transcribe(audio, T.Options(instrument=inst, time_signature=ts))
    est, est_meas = score_notes(res.musicxml)
    ref = REF.notes(repeats=True)
    ref_meas = REF.measures(repeats=True)
    r = evaluate(ref, ref_meas, est, est_meas)
    print(f"{inst:12} notas F1 {r['f1']:.3f} (P {r['p']:.2f} R {r['r']:.2f})  en su sitio del compás {r['bar']:.2f}"
          f"  figura {r['dur']:.2f} (escala {r['k']})  compases {r['measures'][0]}/{r['measures'][1]}"
          f"  notas {r['n'][0]}/{r['n'][1]}  tempo {res.tempo:.0f}  tonalidad {res.key}  partes {res.parts}")
    if "--xml" in sys.argv:
        Path(sys.argv[sys.argv.index("--xml") + 1]).write_text(res.musicxml)
    return r


if __name__ == "__main__":
    main()

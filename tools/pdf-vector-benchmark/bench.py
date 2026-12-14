"""Banco de pruebas de la lectura vectorial de PDF.

Para cada «obra.pdf» con su «obra.ref.musicxml» (ambos exportados por MuseScore desde la misma partitura),
lee el PDF con core/pdf_vector.py y compara nota a nota con la referencia:
  * F1 de notas (misma parte, mismo compás, mismo inicio, misma altura y misma duración)
  * F1 de alturas (misma parte, compás e inicio; sin mirar la duración)
  * compases, cambios de compás y de armadura iguales; plicas con la misma dirección.

Uso:  python bench.py carpeta [--verbose]
"""
from __future__ import annotations

import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def notes_of(root):
    """{parte: [(compás, inicio, midi, duración, plica)]}, {parte: [(compás, compás_str, armadura)]}."""
    out, meta = {}, {}
    for pi, part in enumerate(root.findall("part")):
        div = 1
        notes, mm = [], []
        time_sig, key = None, None
        for mi, m in enumerate(part.findall("measure")):
            pos = Fraction(0)
            last_start = Fraction(0)
            for el in m:
                if el.tag == "attributes":
                    if el.find("divisions") is not None:
                        div = int(el.findtext("divisions"))
                    t = el.find("time")
                    if t is not None:
                        time_sig = f"{t.findtext('beats')}/{t.findtext('beat-type')}"
                    k = el.find("key")
                    if k is not None and k.find("fifths") is not None:
                        key = int(k.findtext("fifths"))
                elif el.tag == "backup":
                    pos -= Fraction(int(el.findtext("duration")), div)
                elif el.tag == "forward":
                    pos += Fraction(int(el.findtext("duration")), div)
                elif el.tag == "note":
                    if el.find("grace") is not None:
                        continue
                    d = Fraction(int(el.findtext("duration") or 0), div)
                    chord = el.find("chord") is not None
                    start = last_start if chord else pos
                    if el.find("pitch") is not None:
                        p = el.find("pitch")
                        midi = (int(p.findtext("octave")) + 1) * 12 + STEP[p.findtext("step")] + \
                            int(float(p.findtext("alter") or 0))
                        notes.append((mi, start, midi, d, el.findtext("stem")))
                    elif el.find("unpitched") is not None:
                        u = el.find("unpitched")
                        notes.append((mi, start, (int(u.findtext("display-octave")) + 1) * 12 +
                                      STEP[u.findtext("display-step")], d, el.findtext("stem")))
                    if not chord:
                        last_start = pos
                        pos += d
            mm.append((mi, time_sig, key))
        out[pi], meta[pi] = notes, mm
    return out, meta


def f1(a, b):
    ca, cb = Counter(a), Counter(b)
    tp = sum((ca & cb).values())
    p = tp / max(1, sum(ca.values()))
    r = tp / max(1, sum(cb.values()))
    return (2 * p * r / (p + r) if p + r else 0.0), p, r


def compare(res_xml: str, ref_path: Path):
    ref, refm = notes_of(ET.parse(ref_path).getroot())
    got, gotm = notes_of(ET.fromstring(res_xml))
    full_a, full_b, pit_a, pit_b, stem_ok, stem_n = [], [], [], [], 0, 0
    for pi in ref:
        g = got.get(pi, [])
        full_a += [(pi, *n[:4]) for n in g]
        full_b += [(pi, *n[:4]) for n in ref[pi]]
        pit_a += [(pi, *n[:3]) for n in g]
        pit_b += [(pi, *n[:3]) for n in ref[pi]]
        gs = {(n[0], n[1], n[2]): n[4] for n in g}
        for n in ref[pi]:
            k = (n[0], n[1], n[2])
            if k in gs and n[4] in ("up", "down"):
                stem_n += 1
                stem_ok += gs[k] == n[4]
    meas_ref = len(refm.get(0, []))
    meas_got = len(gotm.get(0, []))
    ts_ok = sum(1 for a, b in zip(refm.get(0, []), gotm.get(0, [])) if a[1] == b[1])
    key_ok = sum(1 for a, b in zip(refm.get(0, []), gotm.get(0, [])) if a[2] == b[2])
    return {
        "f1": f1(full_a, full_b)[0], "f1_pitch": f1(pit_a, pit_b)[0],
        "parts": (len(got), len(ref)), "measures": (meas_got, meas_ref),
        "time_ok": ts_ok / max(1, meas_ref), "key_ok": key_ok / max(1, meas_ref),
        "stems": stem_ok / max(1, stem_n), "notes": len(full_b),
    }


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from partituras.core import pdf_vector as pv
    folder = Path(sys.argv[1])
    verbose = "--verbose" in sys.argv
    rows = []
    for pdf in sorted(folder.glob("*.pdf")):
        ref = pdf.with_suffix(".ref.musicxml")
        if not ref.exists():
            continue
        t = time.time()
        pages = pv.load_pages(pdf)
        b = pv.Builder(pages, pdf.stem)
        try:
            root = b.build()
        except Exception as e:  # noqa: BLE001
            print(f"{pdf.stem:45} ERROR {type(e).__name__}: {e}")
            rows.append((pdf.stem, None))
            continue
        if root is None:
            print(f"{pdf.stem:45} no leído ({b.warnings})")
            rows.append((pdf.stem, None))
            continue
        xml = ET.tostring(root, encoding="unicode")
        if verbose:
            (folder / (pdf.stem + ".vec.musicxml")).write_text(xml)
        r = compare(xml, ref)
        r["t"] = time.time() - t
        rows.append((pdf.stem, r))
        print(f"{pdf.stem:45} F1 {r['f1']:.3f}  alturas {r['f1_pitch']:.3f}  partes {r['parts'][0]}/{r['parts'][1]}"
              f"  compases {r['measures'][0]}/{r['measures'][1]}  compás {r['time_ok']:.2f}  armadura "
              f"{r['key_ok']:.2f}  plicas {r['stems']:.2f}  {r['notes']} notas  {r['t']:.1f}s")
    good = [r for _, r in rows if r]
    if good:
        tot = sum(r["notes"] for r in good)
        w = lambda k: sum(r[k] * r["notes"] for r in good) / tot  # noqa: E731
        print(f"\n{len(good)}/{len(rows)} leídos · {tot} notas · F1 {w('f1'):.3f} · alturas {w('f1_pitch'):.3f} · "
              f"plicas {w('stems'):.3f}")


if __name__ == "__main__":
    main()

"""Banco del detector de percusión (etapa 6 de la 2.0).

    python bench_drums.py sinteticos MODELO.npz CARPETA [CARPETA…]
        Clips de gen_drums.py: F1 por instrumento (±50 ms, tubería completa con filtros), clips sin batería con golpes
        inventados y pequeña percusión que sale sin estar.
    python bench_drums.py canciones CARPETA nombre=modelo.npz [nombre=modelo.npz…]
        Canciones reales frente a MuScriptor grande (referencia, no verdad absoluta). CARPETA tiene cN.flac, cN.mid
        (salida de MuScriptor) y nombres.txt («cN Título» por línea). F1 en bombo, caja, charles (cerrado + abierto),
        platos (plato + ride) y toms, y golpes por minuto de pequeña percusión que MuScriptor no oye.
        Las canciones tienen derechos: solo en /tmp, nunca en el repositorio ni para entrenar.
"""
import collections
import glob
import json
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import mido
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core import drums as dr, transcribe as tr  # noqa: E402
from partituras.core.drums import DRUM_CLASSES, GM_TO_CLASS  # noqa: E402

SMALL = {"conga", "timbal", "cencerro", "claves", "pandereta", "maracas", "guiro", "triangulo"}
TOL = 0.05


def one_clip(job):
    f, model = job
    dr._model_path = lambda: Path(model); dr._model.cache_clear()
    meta = json.load(open(f[:-4] + ".json"))
    a, _ = tr.load_audio(f)
    hits = dr.transcribe_drums(a)
    tp, fp, fn = collections.Counter(), collections.Counter(), collections.Counter()
    truth = collections.defaultdict(list)
    for t, _, k in meta["hits"]:
        truth[k].append(t)
    real = set(truth)
    pred = collections.defaultdict(list)
    for h in hits:
        pred[h.kind].append(h.time)
    for k in set(truth) | set(pred):
        used = set()
        for t in pred[k]:
            m = [i for i, g in enumerate(truth[k]) if i not in used and abs(g - t) <= TOL]
            if m:
                used.add(m[0]); tp[k] += 1
            else:
                fp[k] += 1
        fn[k] += len(truth[k]) - len(used)
    none = not meta["hits"]
    small_fp = sum(fp[k] for k in SMALL if k not in real)
    return tp, fp, fn, none, bool(hits) if none else False, small_fp, len(a) / 22050 / 60


def synthetic(model, folders):
    for folder in folders:
        files = sorted(f for f in glob.glob(f"{folder}/*.wav") if Path(f[:-4] + ".json").exists())
        with Pool(12) as p:
            res = p.map(one_clip, [(f, model) for f in files])
        TP, FP, FN = collections.Counter(), collections.Counter(), collections.Counter()
        nones = invented = 0
        small = mins = 0.0
        for tp, fp, fn, none, inv, sfp, m in res:
            TP.update(tp); FP.update(fp); FN.update(fn); nones += none; invented += inv; small += sfp; mins += m
        print(f"== {Path(folder).name} ({len(files)} clips, {mins:.0f} min)")
        tot = [0, 0, 0]
        for k in dr.KEYS:
            if TP[k] + FN[k] == 0 and FP[k] == 0:
                continue
            f1 = 2 * TP[k] / max(1, 2 * TP[k] + FP[k] + FN[k])
            print(f"  {k:16} F1 {f1:.3f}  (acierta {TP[k]}, inventa {FP[k]}, pierde {FN[k]})")
            tot[0] += TP[k]; tot[1] += FP[k]; tot[2] += FN[k]
        print(f"  {'TODOS':16} F1 {2 * tot[0] / max(1, 2 * tot[0] + tot[1] + tot[2]):.3f}")
        print(f"  sin batería con golpes inventados: {invented} de {nones};  pequeña percusión inventada: {small / max(mins, 1e-9):.1f}/min")


GROUP = {"bombo": "bombo", "caja": "caja", "charles": "charles", "charles_abierto": "charles", "plato": "platos",
         "ride": "platos", "tom": "tom"}
COLS = ["bombo", "caja", "charles", "platos", "tom"]
gm_name = {d.gm: d.key for d in DRUM_CLASSES}


def group(k):
    return GROUP.get(k, k)


def ref_hits(path):
    out = defaultdict(list); t = 0
    for m in mido.MidiFile(path):
        t += m.time
        if m.type == "note_on" and m.velocity and m.channel == 9:
            out[group(GM_TO_CLASS.get(m.note, gm_name.get(m.note, m.note)))].append(t)
    return {k: np.array(sorted(v)) for k, v in out.items()}


def match(pred, ref, tol=0.05):
    if not len(pred) or not len(ref):
        return 0
    used = np.zeros(len(ref), bool); tp = 0
    for t in pred:
        i = int(np.searchsorted(ref, t))
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(ref) and not used[j] and abs(ref[j] - t) <= tol:
                used[j] = True; tp += 1; break
    return tp


def one_song(job):
    song, models = job
    audio, dur = tr.load_audio(str(song))
    ref = ref_hits(song.with_suffix(".mid"))
    mins = dur / 60
    res = {}
    for name, path in models:
        dr._model_path = lambda p=path: Path(p); dr._model.cache_clear()
        d = defaultdict(list)
        for h in dr.transcribe_drums(audio):
            d[group(h.kind)].append(h.time)
        row = {}
        for c in COLS:
            P, R = np.array(sorted(d.get(c, []))), ref.get(c, np.array([]))
            tp = match(P, R)
            row[c] = (2 * tp / max(1, len(P) + len(R)), len(P) / mins, len(R) / mins)
        row["peq"] = sum(len(v) for k, v in d.items() if k in SMALL and len(ref.get(k, [])) < 2 * mins) / mins
        res[name] = row
    return song.stem, res


def songs(folder, models):
    names = dict(l.split(" ", 1) for l in (folder / "nombres.txt").read_text().splitlines() if l.strip())
    files = sorted(folder.glob("c*.flac"), key=lambda p: int(p.stem[1:]))
    with Pool(min(8, len(files))) as p:
        out = dict(p.map(one_song, [(s, models) for s in files]))
    tot = {n: defaultdict(list) for n, _ in models}
    for s in files:
        r = out[s.stem]
        print(f"== {s.stem} {names.get(s.stem, '')[:50]}")
        print(f"   {'':10}" + "".join(f"{c:>15}" for c in COLS) + f"{'peq./min':>10}")
        print(f"   {'MuScr./min':10}" + "".join(f"{next(iter(r.values()))[c][2]:15.0f}" for c in COLS))
        for n, _ in models:
            print(f"   {n:10}" + "".join(f"  F1 {r[n][c][0]:.2f} ({r[n][c][1]:3.0f})" for c in COLS) + f"{r[n]['peq']:10.1f}")
            for c in COLS:
                if r[n][c][2] >= 5:          # solo donde MuScriptor oye ese instrumento con constancia
                    tot[n][c].append(r[n][c][0])
            tot[n]["peq"].append(r[n]["peq"])
    print("== MEDIA (instrumentos que MuScriptor oye ≥ 5/min)")
    for n, _ in models:
        print(f"   {n:10}" + "".join(f"  F1 {np.mean(tot[n][c]) if tot[n][c] else 0:.2f}      " for c in COLS)
              + f"{np.mean(tot[n]['peq']):10.1f}")


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("sinteticos", "canciones"):
        sys.exit(__doc__)
    models = [sys.argv[2]] if sys.argv[1] == "sinteticos" else [a.split("=", 1)[-1] for a in sys.argv[3:]]
    missing = [m for m in models if not Path(m).is_file()]
    if missing:                 # sin modelo, transcribe_drums no da nada y todo saldría a cero sin avisar
        sys.exit(f"No existe el modelo: {', '.join(missing)}")
    if sys.argv[1] == "sinteticos":
        synthetic(sys.argv[2], sys.argv[3:])
    else:
        songs(Path(sys.argv[2]), [a.split("=", 1) for a in sys.argv[3:]])

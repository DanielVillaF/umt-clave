"""Audio sintetizado (gen.py) → rasgos por nota detectada + etiqueta (clase o «_falsa»).

    python features.py CARPETA SALIDA.npz [--shard i/n]
"""
import argparse
import glob
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core import instrument_id as iid  # noqa: E402
from partituras.core import transcribe as tr  # noqa: E402


def label(notes, gt, tol=0.07):
    labs = []
    for n in notes:
        best, bd = "_falsa", tol
        for s, e, p, k in gt:
            if p == n.pitch and abs(s - n.start) <= bd:
                best, bd = k, abs(s - n.start)
        labs.append(best)
    return labs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("out")
    ap.add_argument("--shard", default="0/1")
    a = ap.parse_args()
    k, n = map(int, a.shard.split("/"))
    files = sorted(glob.glob(f"{a.folder}/*.wav"))[k::n]
    X, Y, G, P = [], [], [], []
    for i, f in enumerate(files):
        meta = json.load(open(f[:-4] + ".json"))
        audio, _ = tr.load_audio(f)
        out = tr.run_model(audio)
        notes = [x for x in tr.decode_notes(out) if x.attack >= 0.2]
        if not notes:
            continue
        X.append(iid.note_features(audio, notes, out["contour"], out["onset"]))
        Y += label(notes, meta["notes"])
        G += [Path(f).stem] * len(notes)
        P += [x.pitch for x in notes]
        if i % 25 == 0:
            print(i, len(files), flush=True)
    np.savez_compressed(a.out, X=np.concatenate(X), y=np.array(Y), clip=np.array(G), pitch=np.array(P))
    print("hecho", sum(len(x) for x in X))

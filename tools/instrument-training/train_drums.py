"""Rasgos + entrenamiento + evaluación del detector de percusión.

    python train_drums.py feats CARPETA SALIDA.npz             (rasgos de cada candidato y etiquetas)
    python train_drums.py train train.npz val.npz --out drums_id.npz
    python train_drums.py eval CARPETA                          (F1 por instrumento a ±50 ms)
"""
import collections
import glob
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core import drums as dr  # noqa: E402
from partituras.core import transcribe as tr  # noqa: E402

TOL = 0.035


def feats(folder, out):
    X, Y, C = [], [], []
    files = [f for f in sorted(glob.glob(f"{folder}/*.wav")) if Path(f[:-4] + ".json").exists()]
    for i, f in enumerate(files):
        meta = json.load(open(f[:-4] + ".json"))
        a, _ = tr.load_audio(f)
        S = dr.spectrogram(a)
        P = dr.percussive(S)
        fr = dr.candidates(P)
        if len(fr) == 0:
            continue
        X.append(dr.features(S, P, fr))
        times = fr / dr.FPS
        for t in times:
            lab = np.zeros(len(dr.KEYS), np.float32)
            for ht, _, k in meta["hits"]:
                if abs(ht - t) <= TOL:
                    lab[dr.KEYS.index(k)] = 1
            Y.append(lab)
            C.append(Path(f).stem)
        if i % 50 == 0:
            print(i, len(files), flush=True)
    np.savez_compressed(out, X=np.concatenate(X), Y=np.stack(Y), clip=np.array(C))


def train(trp, vap, out):
    from sklearn.neural_network import MLPClassifier
    from sklearn.preprocessing import StandardScaler
    z = np.load(trp)
    clips = z["clip"]
    uniq = sorted(set(clips))
    val_clips = set(uniq[::7])        # 1 de cada 7 clips de entrenamiento: validación para los umbrales
    va = np.array([c in val_clips for c in clips])
    X, Y = z["X"][~va], z["Y"][~va]
    Xv, Yv = z["X"][va], z["Y"][va]
    sc = StandardScaler().fit(X)
    clf = MLPClassifier(hidden_layer_sizes=(256, 128), alpha=1e-3, max_iter=200, early_stopping=True,
                        random_state=0, batch_size=256)
    clf.fit(sc.transform(X), Y)
    pv = clf.predict_proba(sc.transform(Xv))
    thr = []
    for c, k in enumerate(dr.KEYS):
        best, bt = -1, 0.5
        for t in np.arange(0.2, 0.9, 0.05):
            pr = pv[:, c] >= t
            tp = (pr & (Yv[:, c] > 0)).sum()
            f1 = 2 * tp / max(1, pr.sum() + (Yv[:, c] > 0).sum())
            if f1 > best:
                best, bt = f1, t
        thr.append(bt)
        print(f"{k:16} umbral {bt:.2f}  F1 (candidatos) {best:.3f}  n={int(Yv[:, c].sum())}")
    arrays = {"mean": sc.mean_.astype(np.float32), "scale": sc.scale_.astype(np.float32),
              "classes": np.array(dr.KEYS), "thresholds": np.array(thr, np.float32)}
    for i, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
        arrays[f"W{i}"] = W.astype(np.float32)
        arrays[f"b{i}"] = b.astype(np.float32)
    np.savez_compressed(out, **arrays)


def evaluate(folder):
    """F1 por instrumento a ±50 ms con la tubería completa (incluye golpes que ni son candidatos)."""
    import importlib
    importlib.reload(dr)
    tp = collections.Counter()
    fp = collections.Counter()
    fn = collections.Counter()
    for f in sorted(glob.glob(f"{folder}/*.wav")):
        if not Path(f[:-4] + ".json").exists():
            continue
        meta = json.load(open(f[:-4] + ".json"))
        a, _ = tr.load_audio(f)
        hits = dr.transcribe_drums(a)
        gt = [(t, k) for t, _, k in meta["hits"]]
        used = set()
        for h in hits:
            j = next((j for j, (t, k) in enumerate(gt) if j not in used and k == h.kind and abs(t - h.time) <= 0.05), None)
            if j is None:
                fp[h.kind] += 1
            else:
                used.add(j)
                tp[h.kind] += 1
        for j, (t, k) in enumerate(gt):
            if j not in used:
                fn[k] += 1
    tot = [0, 0, 0]
    for k in dr.KEYS:
        P = tp[k] / max(1, tp[k] + fp[k])
        R = tp[k] / max(1, tp[k] + fn[k])
        F = 2 * P * R / max(1e-9, P + R)
        tot[0] += tp[k]
        tot[1] += fp[k]
        tot[2] += fn[k]
        print(f"{k:16} F1 {F:.2f}  P {P:.2f}  R {R:.2f}  (ref {tp[k] + fn[k]})")
    P = tot[0] / max(1, tot[0] + tot[1])
    R = tot[0] / max(1, tot[0] + tot[2])
    print(f"{'TOTAL':16} F1 {2 * P * R / (P + R):.2f}  P {P:.2f}  R {R:.2f}")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "feats":
        feats(sys.argv[2], sys.argv[3])
    elif cmd == "train":
        train(sys.argv[2], sys.argv[3], sys.argv[sys.argv.index("--out") + 1])
    elif cmd == "eval":
        evaluate(sys.argv[2])

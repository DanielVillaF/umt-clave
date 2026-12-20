"""Rasgos + entrenamiento + evaluación del detector de percusión.

    python train_drums.py feats CARPETA SALIDA.npz             (rasgos de cada candidato y etiquetas)
    python train_drums.py train a.npz [b.npz…] --out drums_id.npz [--hidden 256,128] [--alpha 1e-3]
    python train_drums.py eval CARPETA                          (F1 por instrumento a ±50 ms)

Necesita scikit-learn (no va en la app: solo hace falta para entrenar). Para medir modelos, `bench_drums.py`.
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


def train(files, out, hidden=(256, 128), alpha=1e-3):
    """Entrena con uno o varios archivos de rasgos (`feats`). 1 de cada 7 clips queda para validación y umbrales."""
    from sklearn.neural_network import MLPClassifier
    from sklearn.preprocessing import StandardScaler
    zs = [np.load(f) for f in files]
    Xa = np.concatenate([z["X"] for z in zs])
    Ya = np.concatenate([z["Y"] for z in zs])
    clips = np.concatenate([np.char.add(f"{i}:", z["clip"].astype(str)) for i, z in enumerate(zs)])
    uniq = sorted(set(clips))
    val_clips = set(uniq[::7])
    va = np.array([c in val_clips for c in clips])
    X, Y = Xa[~va], Ya[~va]
    Xv, Yv = Xa[va], Ya[va]
    print("candidatos", len(X), "validación", len(Xv), flush=True)
    sc = StandardScaler().fit(X)
    clf = MLPClassifier(hidden_layer_sizes=hidden, alpha=alpha, max_iter=200, early_stopping=True,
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
        a = sys.argv[2:]
        out = a[a.index("--out") + 1]
        hidden = tuple(int(x) for x in a[a.index("--hidden") + 1].split(",")) if "--hidden" in a else (256, 128)
        alpha = float(a[a.index("--alpha") + 1]) if "--alpha" in a else 1e-3
        skip = {out} | ({a[a.index("--hidden") + 1]} if "--hidden" in a else set()) | (
            {a[a.index("--alpha") + 1]} if "--alpha" in a else set())
        train([f for f in a if f.endswith(".npz") and f not in skip], out, hidden, alpha)
    elif cmd == "eval":
        evaluate(sys.argv[2])

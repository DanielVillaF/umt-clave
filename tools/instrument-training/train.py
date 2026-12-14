"""Entrena el identificador de instrumentos (MLP) y lo evalúa con obras y SoundFonts no vistos.

    python train.py train.npz test_seen.npz test_unseen.npz [--out ../../src/partituras/models/instrument_id.npz]
"""
import argparse
import collections
import sys
from pathlib import Path

import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core.instrument_classes import BY_KEY, KEYS  # noqa: E402

FAMILY = {k: BY_KEY[k].family for k in KEYS}


def load(p):
    z = np.load(p)
    return np.nan_to_num(z["X"]), z["y"], z["clip"]


def report(name, clf, sc, X, y, clips=None):
    p = clf.predict_proba(sc.transform(X))
    classes = list(clf.classes_)
    pred = np.array([classes[i] for i in p.argmax(1)])
    real = y != "_falsa"
    acc = (pred[real] == y[real]).mean()
    fam = np.mean([FAMILY.get(a) == FAMILY.get(b) for a, b in zip(pred[real], y[real])])
    # notas falsas: ¿las reconoce?
    pf = p[:, classes.index("_falsa")]
    fal = y == "_falsa"
    thr = 0.5
    prec = (fal & (pf > thr)).sum() / max(1, (pf > thr).sum())
    rec = (fal & (pf > thr)).sum() / max(1, fal.sum())
    out = {"acc_nota": round(acc, 3), "acc_familia": round(fam, 3), "falsas_%": round(fal.mean() * 100, 1),
           "detecta_falsas_prec": round(prec, 3), "detecta_falsas_rec": round(rec, 3)}
    # por clip: voto mayoritario de las notas de cada instrumento real
    if clips is not None:
        per = collections.defaultdict(list)
        for c, a, b in zip(clips[real], y[real], pred[real]):
            per[(c, a)].append(b)
        votes = [collections.Counter(v).most_common(1)[0][0] == a for (c, a), v in per.items()]
        out["acc_parte_voto"] = round(np.mean(votes), 3)
    print(name, out)
    return pred


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("train")
    ap.add_argument("tests", nargs="*")
    ap.add_argument("--out")
    ap.add_argument("--hidden", default="256,128")
    ap.add_argument("--confusion", action="store_true")
    ap.add_argument("--alpha", type=float, default=1e-2)
    a = ap.parse_args()
    X, y, clips = load(a.train)
    print("entrenamiento:", X.shape, collections.Counter(y).most_common())
    sc = StandardScaler().fit(X)
    hidden = tuple(int(h) for h in a.hidden.split(","))
    clf = MLPClassifier(hidden_layer_sizes=hidden, alpha=a.alpha, max_iter=300, early_stopping=True,
                        validation_fraction=0.1, random_state=0, batch_size=256)
    clf.fit(sc.transform(X), y)
    report("entrenamiento", clf, sc, X, y, clips)
    for t in a.tests:
        Xt, yt, ct = load(t)
        pred = report(Path(t).stem, clf, sc, Xt, yt, ct)
        if a.confusion:
            real = yt != "_falsa"
            cm = collections.Counter(zip(yt[real], pred[real]))
            for k in sorted(set(yt[real])):
                row = {b: c for (r, b), c in cm.items() if r == k}
                tot = sum(row.values())
                top = sorted(row.items(), key=lambda x: -x[1])[:3]
                print(f"   {k:20} n={tot:5}  " + "  ".join(f"{b}:{c / tot:.0%}" for b, c in top))
    if a.out:
        arrays = {"mean": sc.mean_.astype(np.float32), "scale": sc.scale_.astype(np.float32),
                  "classes": np.array(clf.classes_)}
        for i, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
            arrays[f"W{i}"] = W.astype(np.float32)
            arrays[f"b{i}"] = b.astype(np.float32)
        np.savez_compressed(a.out, **arrays)
        print("guardado", a.out)

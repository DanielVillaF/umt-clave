"""Precisión de un modelo ya exportado (.npz) sobre conjuntos de rasgos.
    python eval_model.py modelo.npz test1.npz test2.npz …"""
import collections
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core.instrument_classes import BY_KEY  # noqa: E402

m = np.load(sys.argv[1], allow_pickle=True)
cls = list(m["classes"])
def proba(X):
    h = (np.nan_to_num(X) - m["mean"]) / m["scale"]
    i = 0
    while f"W{i + 1}" in m.files:
        h = np.maximum(0, h @ m[f"W{i}"] + m[f"b{i}"]); i += 1
    z = h @ m[f"W{i}"] + m[f"b{i}"]
    z = np.exp(z - z.max(1, keepdims=True)); return z / z.sum(1, keepdims=True)
for f in sys.argv[2:]:
    z = np.load(f, allow_pickle=True); X, y, clip = z["X"], z["y"], z["clip"]
    p = proba(X); pred = np.array([cls[i] for i in p.argmax(1)])
    real = y != "_falsa"
    acc = (pred[real] == y[real]).mean()
    fam = np.mean([BY_KEY[a].family == BY_KEY[b].family if a in BY_KEY and b in BY_KEY else False
                   for a, b in zip(pred[real], y[real])])
    per = collections.defaultdict(list)
    for c, a, b in zip(clip[real], y[real], pred[real]):
        per[(c, a)].append(b)
    vote = np.mean([collections.Counter(v).most_common(1)[0][0] == a for (c, a), v in per.items()])
    print(f"{Path(f).stem:18} nota {acc:.3f}  familia {fam:.3f}  parte (voto) {vote:.3f}  n={real.sum()}")

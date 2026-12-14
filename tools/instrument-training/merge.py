"""Une varios .npz de rasgos (features.py) en uno, con identificadores de fragmento únicos.
    python merge.py SALIDA.npz a.npz b.npz …"""
import sys
import numpy as np
X, y, clip, pitch = [], [], [], []
for f in sys.argv[2:]:
    z = np.load(f, allow_pickle=True)
    X.append(z["X"]); y.append(z["y"])
    clip.append(np.array([f"{f}:{c}" for c in z["clip"]]))
    pitch.append(z["pitch"] if "pitch" in z.files else np.zeros(len(z["y"])))
np.savez_compressed(sys.argv[1], X=np.concatenate(X), y=np.concatenate(y), clip=np.concatenate(clip),
                    pitch=np.concatenate(pitch))
print(sys.argv[1], sum(len(a) for a in y))

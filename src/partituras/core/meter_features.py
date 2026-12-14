"""Lo que «oye» el modelo de compás: las notas ya transcritas (no el sonido), en tramas de 20 ms.

Se usa igual al entrenar (tools/meter-training) y en la app: si cambia algo aquí, hay que volver a entrenar.
"""
from __future__ import annotations

import numpy as np

FPS = 50
CHANNELS = 47


def features(start, end, pitch, velocity, drums, duration: float) -> np.ndarray:
    """start/end en segundos, pitch MIDI, velocity 0…1; drums: lista de (segundos, zona 0 grave · 1 media · 2 aguda,
    fuerza). Devuelve (tramas, 47) float32."""
    n = int(np.ceil(duration * FPS)) + 1
    X = np.zeros((n, CHANNELS), np.float32)
    start = np.asarray(start, float)
    if len(start):
        end = np.maximum(np.asarray(end, float), start + 0.03)
        pitch = np.asarray(pitch, int)
        vel = np.asarray(velocity, float)
        vel = np.clip(vel / max(1e-6, float(np.mean(vel))), 0.2, 3.0)
        order = np.argsort(start, kind="stable")
        start, end, pitch, vel = start[order], end[order], pitch[order], vel[order]
        dur = np.clip(end - start, 0.03, 4.0)
        # ataques distintos (acordes juntos) → tiempo hasta el siguiente y nota más grave y más aguda de cada uno
        group = np.concatenate([[0], np.cumsum(np.diff(start) > 0.045)])
        ng = group[-1] + 1
        gs = np.array([start[group == g].mean() for g in range(ng)]) if ng < 400 else \
            np.bincount(group, start) / np.bincount(group)
        ioi = np.append(np.diff(gs), 1.0).clip(0.03, 4.0)
        low = np.full(ng, 200)
        np.minimum.at(low, group, pitch)
        high = np.zeros(ng, int)
        np.maximum.at(high, group, pitch)
        pos = np.clip(start * FPS, 0, n - 2)
        f0 = pos.astype(int)
        frac = (pos - f0).astype(np.float32)
        band = np.clip((pitch - 24) // 12, 0, 6)
        lowest = (pitch == low[group]) & (pitch < np.median(pitch))
        highest = pitch == high[group]
        ld = np.log2(dur / 0.25) + 3.5                     # 0 … ~7,5: cuánto dura
        li = np.log2(ioi[group] / 0.25) + 3.5
        for f, w in ((f0, 1 - frac), (f0 + 1, frac)):
            np.add.at(X, (f, 0), w * vel)
            np.add.at(X, (f, 1), w)
            np.add.at(X, (f, 2), w * vel * lowest)
            np.add.at(X, (f, 3), w * vel * highest)
            np.maximum.at(X, (f, 4), (w * li / 4).astype(np.float32))
            np.maximum.at(X, (f, 5), (w * ld / 4).astype(np.float32))
            np.add.at(X, (f, 9 + pitch % 12), w * np.sqrt(dur))
            np.add.at(X, (f, 33 + band), w * vel)
        f1 = np.minimum((end * FPS).astype(int), n - 1)
        for a, b, p, g in zip(f0, f1, pitch, band):
            X[a:b, 21 + p % 12] = 1
            X[a:b, 40 + g] = 1
        X[:, 0:4] = np.log1p(X[:, 0:4])
        X[:, 33:40] = np.log1p(X[:, 33:40])
    for t, zone, strength in drums:
        f = int(round(t * FPS))
        if 0 <= f < n:
            X[f, 6 + zone] = max(X[f, 6 + zone], 0.5 + 0.5 * strength)
    return X

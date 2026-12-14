"""Escala sintética en WAV para probar la transcripción del programa instalado (sin obras de nadie)."""
import sys

import numpy as np
import soundfile as sf

SR = 22050
out = []
for p in (60, 62, 64, 65, 67, 69, 71, 72) * 2:
    t = np.arange(SR // 2) / SR
    f = 440 * 2 ** ((p - 69) / 12)
    out.append(sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 6)) * np.exp(-3 * t) * 0.2)
sf.write(sys.argv[1], np.concatenate(out), SR)

"""Escudo de la Unión Musical de Tenorio en un solo color, vectorial: src/partituras/ui/escudo.svg

Cada color del original pasa a ser una capa con su opacidad, así el escudo se lee en un color cualquiera (lo pone
el CSS, que lo usa como máscara). Necesita Pillow, numpy y potrace:
    python tools/escudo/monocromo.py logo.png src/partituras/ui/escudo.svg
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

# color del original → opacidad en el monocromo (el blanco del campo, apenas un velo)
LAYERS = {"blanco": ((255, 255, 255), .13), "gris": ((205, 205, 208), .34), "rojo": ((190, 14, 32), .55),
          "verde": ((0, 140, 62), .74), "marron": ((160, 74, 20), .8), "oro": ((190, 146, 18), .95),
          "negro": ((0, 0, 0), 1.0)}
SCALE = 4

src, dst = sys.argv[1:3]
im = Image.open(src).convert("RGBA")
w, h = im.size
im = im.resize((w * SCALE, h * SCALE), Image.Resampling.LANCZOS).filter(ImageFilter.MedianFilter(5))
px = np.asarray(im).astype(int)
colors = np.array([c for c, _ in LAYERS.values()])
near = np.argmin(((px[..., None, :3] - colors) ** 2).sum(-1), axis=-1)
near[px[..., 3] < 128] = -1
# El reborde blanco de las letras y del laurel sobra en un solo color: solo cuenta el blanco de dentro del escudo
yy, xx = np.mgrid[0:near.shape[0], 0:near.shape[1]] / SCALE
inside = (xx > 318) & (xx < 736) & (yy > 240) & (yy < 750)
near[(near == 0) & ~inside] = -1
paths = []
with tempfile.TemporaryDirectory() as tmp:
    for i, (name, (_, alpha)) in enumerate(LAYERS.items()):
        pbm = Path(tmp) / f"{name}.pbm"
        Image.fromarray(np.where(near == i, 0, 255).astype(np.uint8)).convert("1").save(pbm)
        svg = subprocess.run(["potrace", "-s", "-t", "60", "-O", "0.8", "-u", "1", "-o", "-", str(pbm)],
                             check=True, capture_output=True, text=True).stdout
        d = " ".join(re.findall(r'<path d="([^"]+)"', svg))
        if d:
            paths.append(f'<path opacity="{alpha}" d="{re.sub(chr(10), " ", d)}"/>')
xs, ys = np.where((near >= 0).any(0))[0] / SCALE, np.where((near >= 0).any(1))[0] / SCALE
box = f"{xs[0] - 4:.0f} {ys[0] - 4:.0f} {xs[-1] - xs[0] + 8:.0f} {ys[-1] - ys[0] + 8:.0f}"
Path(dst).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}"><g transform="translate(0 {h}) '
                     f'scale({1 / SCALE} {-1 / SCALE})">{"".join(paths)}</g></svg>\n', encoding="utf-8")
print(dst, Path(dst).stat().st_size // 1024, "KB, viewBox", box)

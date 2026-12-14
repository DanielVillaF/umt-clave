"""Anotaciones a mano alzada y texto sobre las páginas.

Se guardan en un archivo al lado de la partitura: «obra.mxl» → «obra.mxl.anotaciones.json».
Así el original nunca se modifica y las anotaciones vuelven al abrirlo otra vez.

Formato:
{"version": 1, "pages": {"1": [
   {"t": "stroke", "tool": "pen"|"marker", "color": "#c8323c", "w": 4, "pts": [[x, y], ...]},
   {"t": "text", "color": "#2f6db5", "size": 40, "x": 100, "y": 200, "text": "rit."},
   {"t": "line", "color": …, "w": 4, "x1": …, "y1": …, "x2": …, "y2": …, "arrow": false},
   {"t": "rect", "color": …, "w": 4, "x": …, "y": …, "width": …, "height": …, "fill": false},
   {"t": "ellipse", "color": …, "w": 4, "cx": …, "cy": …, "rx": …, "ry": …, "fill": false}
]}}
Coordenadas en el sistema de la página (viewBox): 2100×2970 en partituras, puntos PDF en PDFs.
"""
from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

SUFFIX = ".anotaciones.json"
MARKER_OPACITY = 0.35
FILL_OPACITY = 0.18
_HEX = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def sidecar(src: str | Path) -> Path:
    src = Path(src)
    return src.with_name(src.name + SUFFIX)


def load(src: str | Path) -> dict:
    p = sidecar(src)
    if not p.exists():
        return {"version": 1, "pages": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("pages"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "pages": {}}


def save(src: str | Path, data: dict) -> Path | None:
    """Guarda (o borra el archivo si no queda ninguna anotación). Escritura atómica."""
    p = sidecar(src)
    pages = {k: v for k, v in (data.get("pages") or {}).items() if v}
    if not pages:
        p.unlink(missing_ok=True)
        return None
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return p


def has_any(data: dict) -> bool:
    return any(data.get("pages", {}).values())


def arrow_head(x1: float, y1: float, x2: float, y2: float, w: float) -> list[tuple[float, float]]:
    """Triángulo de la punta de flecha (mismo cálculo que en la interfaz)."""
    import math
    length = w * 4 + 6
    ang = math.atan2(y2 - y1, x2 - x1)
    spread = math.radians(26)
    return [(x2, y2),
            (x2 - length * math.cos(ang - spread), y2 - length * math.sin(ang - spread)),
            (x2 - length * math.cos(ang + spread), y2 - length * math.sin(ang + spread))]


def _shorten(x1: float, y1: float, x2: float, y2: float, by: float) -> tuple[float, float]:
    """Recorta el final de la línea para que su extremo redondeado no asome por la punta de flecha."""
    import math
    d = math.hypot(x2 - x1, y2 - y1)
    if d <= by:
        return x1, y1
    return x2 - (x2 - x1) / d * by, y2 - (y2 - y1) / d * by


def _num(it: dict, *keys: str) -> list[float]:
    return [float(it.get(k, 0)) for k in keys]


def svg_elements(items: list[dict]) -> str:
    """Anotaciones de una página → elementos SVG (los mismos que pinta la interfaz)."""
    out = []
    for it in items or []:
        color = it.get("color", "#000")
        color = color if _HEX.match(str(color)) else "#000"
        if it.get("t") == "stroke" and len(it.get("pts", [])) >= 1:
            pts = it["pts"]
            d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}" + "".join(f"L{x:.1f},{y:.1f}" for x, y in pts[1:])
            if len(pts) == 1:  # un punto: trazo mínimo para que se vea
                d += f"L{pts[0][0] + 0.1:.1f},{pts[0][1]:.1f}"
            op = MARKER_OPACITY if it.get("tool") == "marker" else 1
            # style en línea: la hoja de estilos de Verovio (path{…}) pisaría los atributos
            out.append(f'<path d="{d}" style="fill:none;stroke:{color};stroke-width:{float(it.get("w", 4)):.1f};'
                       f'stroke-linecap:round;stroke-linejoin:round;stroke-opacity:{op}"/>')
        elif it.get("t") in ("line", "rect", "ellipse"):
            w = float(it.get("w", 4))
            fill = f"fill:{color};fill-opacity:{FILL_OPACITY}" if it.get("fill") else "fill:none"
            style = f"{fill};stroke:{color};stroke-width:{w:.1f};stroke-linecap:round;stroke-linejoin:round"
            if it["t"] == "line":
                x1, y1, x2, y2 = _num(it, "x1", "y1", "x2", "y2")
                lx2, ly2 = _shorten(x1, y1, x2, y2, (w * 4 + 6) * 0.7) if it.get("arrow") else (x2, y2)
                out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{lx2:.1f}" y2="{ly2:.1f}" '
                           f'style="fill:none;stroke:{color};stroke-width:{w:.1f};stroke-linecap:round"/>')
                if it.get("arrow"):
                    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in arrow_head(x1, y1, x2, y2, w))
                    out.append(f'<polygon points="{pts}" style="fill:{color};stroke:{color};'
                               f'stroke-width:{w / 2:.1f};stroke-linejoin:round"/>')
            elif it["t"] == "rect":
                x, y, rw, rh = _num(it, "x", "y", "width", "height")
                out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{abs(rw):.1f}" height="{abs(rh):.1f}" '
                           f'rx="{w:.1f}" style="{style}"/>')
            else:
                cx, cy, rx, ry = _num(it, "cx", "cy", "rx", "ry")
                out.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{abs(rx):.1f}" ry="{abs(ry):.1f}" '
                           f'style="{style}"/>')
        elif it.get("t") == "text" and it.get("text"):
            size = float(it.get("size", 40))
            lines = str(it["text"]).split("\n")
            tspans = "".join(f'<tspan x="{float(it["x"]):.1f}" dy="{0 if i == 0 else size * 1.2:.1f}">'
                             f"{escape(line)}</tspan>" for i, line in enumerate(lines))
            out.append(f'<text x="{float(it["x"]):.1f}" y="{float(it["y"]):.1f}" font-size="{size:.1f}" '
                       f'style="font-family:Liberation Sans,DejaVu Sans,sans-serif;font-style:italic;'
                       f'fill:{color};stroke:none">{tspans}</text>')
    return "".join(out)

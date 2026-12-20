"""Ajustes de la app (estilo y tema), en ajustes.json junto a los recientes.

Un archivo ausente, roto o con valores desconocidos nunca impide abrir la app: se usan los de fábrica.
Las claves que no se conocen (de una versión posterior) se conservan al guardar.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

THEMES = ("sistema", "claro", "oscuro", "sepia", "contraste")
STYLES = ("cristal", "aero", "redondo", "clasico")
VIEWS = ("vertical", "horizontal", "una", "dos", "libro")   # cómo se colocan las páginas en pantalla
DEFAULTS = {"theme": "claro", "darkScore": False, "style": "cristal", "translucent": True, "palette": True, "condense": False,
            "view": "vertical", "newTemplate": "", "pdfHint": True,
            "playLine": True, "colorPrincipal": "", "colorAccion": ""}
# newTemplate: la última plantilla de «Partitura nueva»; pdfHint: la barra «Reconocer notas…» al abrir un PDF o imagen;
# playLine: la línea vertical que sigue a las notas al reproducir; colorPrincipal y colorAccion: colores elegidos
# (#RRGGBB) en vez del oro y el rojo de la banda; vacíos, los del tema y el estilo
CHOICES = {"theme": THEMES, "style": STYLES, "view": VIEWS}
# Fondo de la ventana mientras carga la interfaz (el --blanco de cada tema)
BACKGROUND = {"claro": "#FAFAFA", "oscuro": "#17110B", "sepia": "#F1E6CF", "contraste": "#000000"}
_lock = threading.Lock()


def _file() -> Path:
    from .sysdirs import config_dir
    return config_dir() / "ajustes.json"


def _valid(key: str, value) -> bool:
    if key in ("colorPrincipal", "colorAccion"):
        return isinstance(value, str) and (value == "" or re.fullmatch(r"#[0-9A-Fa-f]{6}", value) is not None)
    if key in CHOICES:
        return isinstance(value, str) and value in CHOICES[key]
    return key in DEFAULTS and type(value) is type(DEFAULTS[key])


def _read() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load() -> dict:
    data = _read()
    return {k: data[k] if k in data and _valid(k, data[k]) else v for k, v in DEFAULTS.items()}


def startup(prefs: dict, ask_system) -> tuple[str, str]:
    """Tema con el que se pinta la ventana y parámetros de la dirección de la interfaz: así no hay un
    destello blanco al abrir con un tema oscuro. `ask_system` solo se llama si hace falta."""
    query = f"tema={prefs['theme']}&estilo={prefs['style']}"
    query += "&partitura=oscura" if prefs["darkScore"] else ""
    query += "" if prefs["translucent"] else "&ventana=opaca"
    if prefs["theme"] != "sistema":
        return prefs["theme"], query
    dark = ask_system()
    if dark is not None:
        query += "&sistema=" + ("oscuro" if dark else "claro")
    return ("oscuro" if dark else "claro"), query


def save(changes: dict) -> dict:
    """Guarda solo los ajustes válidos de `changes` y devuelve cómo quedan todos."""
    with _lock:
        data = {**_read(), "version": 1, **{k: v for k, v in changes.items() if _valid(k, v)}}
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    return load()

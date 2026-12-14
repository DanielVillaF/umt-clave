"""Archivos recientes (como el Centro de inicio de LibreOffice).

Se guardan en ~/.config/partituras/recientes.json (respeta XDG_CONFIG_HOME). Los fijados van siempre
primero; el resto, del más reciente al más antiguo. Máximo MAX entradas sin contar las fijadas.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

MAX = 20
_lock = threading.Lock()


def _file() -> Path:
    from .sysdirs import config_dir
    return config_dir() / "recientes.json"


def _read() -> list[dict]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return [e for e in data.get("items", []) if isinstance(e, dict) and e.get("path")]
    except (OSError, ValueError, AttributeError):
        return []


def _write(items: list[dict]) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _sorted(items: list[dict]) -> list[dict]:
    pinned = [e for e in items if e.get("pinned")]
    rest = sorted((e for e in items if not e.get("pinned")), key=lambda e: e.get("opened", 0), reverse=True)
    return sorted(pinned, key=lambda e: e.get("opened", 0), reverse=True) + rest[:MAX]


def add(path: str | Path, fmt: str, pages: int) -> None:
    p = str(Path(path).resolve())
    with _lock:
        current = _read()
        old = next((e for e in current if e["path"] == p), {})
        items = [e for e in current if e["path"] != p]
        # delante: el reloj de Windows avanza a saltos de ~15 ms y, si empata con el anterior, gana el último
        items.insert(0, {"path": p, "format": fmt, "pages": pages, "opened": time.time(),
                         "pinned": bool(old.get("pinned"))})
        _write(_sorted(items))


def list_items() -> list[dict]:
    """Entradas con `exists` y `folder` calculados en el momento (un archivo puede haberse movido)."""
    out = []
    for e in _sorted(_read()):
        p = Path(e["path"])
        out.append({**e, "name": p.name, "folder": str(p.parent), "exists": p.exists()})
    return out


def remove(path: str) -> None:
    with _lock:
        _write([e for e in _read() if e["path"] != path])


def set_pinned(path: str, pinned: bool) -> None:
    with _lock:
        items = _read()
        for e in items:
            if e["path"] == path:
                e["pinned"] = bool(pinned)
        _write(_sorted(items))


def clear(keep_pinned: bool = True) -> None:
    with _lock:
        _write([e for e in _read() if keep_pinned and e.get("pinned")])

"""Deshacer y rehacer de la partitura.

Las ediciones de compases guardan el texto completo antes del cambio, comprimido: un MusicXML de banda de 5 MB
queda en unos 150 KB y cada paso se recupera exactamente, sin tener que saber invertir cada tipo de edición.
Escribir notas guarda solo los compases tocados (`notes.Patch`), que se intercambian en el sitio: deshacer una
nota no cuesta volver a leer la obra entera."""
from __future__ import annotations

import zlib

MAX_STEPS = 1000
MAX_BYTES = 150_000_000
TEXTS = ("data", "xml")


def _pack(state: dict) -> dict:
    if "patch" in state:
        return state
    out = dict(state)
    for k in TEXTS:
        if out.get(k) is not None:
            out[k] = zlib.compress(out[k].encode("utf-8"), 1) if not (k == "xml" and out[k] is state["data"]) else True
    return out


def _unpack(packed: dict) -> dict:
    if "patch" in packed:
        return packed
    out = dict(packed)
    out["data"] = zlib.decompress(packed["data"]).decode("utf-8")
    if packed.get("xml") is True:
        out["xml"] = out["data"]
    elif packed.get("xml") is not None:
        out["xml"] = zlib.decompress(packed["xml"]).decode("utf-8")
    return out


def _size(packed: dict) -> int:
    return sum(len(packed[k]) for k in TEXTS if isinstance(packed.get(k), bytes))


class History:
    def __init__(self) -> None:
        self._undo: list[dict] = []
        self._redo: list[dict] = []

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def push(self, before: dict) -> None:
        self._undo.append(_pack(before))
        self._redo.clear()
        while len(self._undo) > MAX_STEPS or (len(self._undo) > 1 and sum(map(_size, self._undo)) > MAX_BYTES):
            self._undo.pop(0)

    def saved(self) -> None:
        """Se acaba de guardar: cualquier otro punto del historial difiere ahora de lo que hay en el disco."""
        for st in self._undo + self._redo:
            st["dirty"] = True

    def push_patch(self, patch, dirty: bool) -> None:
        """Un cambio de notas: `patch.swap()` lo deshace y lo rehace."""
        self.push({"patch": patch, "dirty": dirty})

    def _step(self, src: list, dst: list, now, dirty) -> dict | None:
        """now: el estado actual (o una función que lo da; solo se pide si el paso es una copia entera, porque
        en una banda cuesta escribirla). dirty: si lo actual tiene cambios sin guardar."""
        if not src:
            return None
        entry = src.pop()
        if "patch" in entry:
            dst.append({"patch": entry["patch"], "dirty": dirty if dirty is not None else
                        (now() if callable(now) else now)["dirty"]})
            return entry
        dst.append(_pack(now() if callable(now) else now))
        return _unpack(entry)

    def undo(self, now, dirty: bool | None = None) -> dict | None:
        return self._step(self._undo, self._redo, now, dirty)

    def redo(self, now, dirty: bool | None = None) -> dict | None:
        return self._step(self._redo, self._undo, now, dirty)

"""Deshacer y rehacer de la partitura: se guarda el texto completo antes de cada cambio, comprimido.

Un MusicXML de banda de 5 MB queda en unos 150 KB, así que cien pasos caben de sobra y cada paso se recupera
exactamente, sin tener que saber invertir cada tipo de edición."""
from __future__ import annotations

import zlib

MAX_STEPS = 200
MAX_BYTES = 150_000_000
TEXTS = ("data", "xml")


def _pack(state: dict) -> dict:
    out = dict(state)
    for k in TEXTS:
        if out.get(k) is not None:
            out[k] = zlib.compress(out[k].encode("utf-8"), 1) if not (k == "xml" and out[k] is state["data"]) else True
    return out


def _unpack(packed: dict) -> dict:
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

    def undo(self, now: dict) -> dict | None:
        if not self._undo:
            return None
        self._redo.append(_pack(now))
        return _unpack(self._undo.pop())

    def redo(self, now: dict) -> dict | None:
        if not self._redo:
            return None
        self._undo.append(_pack(now))
        return _unpack(self._redo.pop())

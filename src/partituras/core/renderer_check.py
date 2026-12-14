"""Comprobación rápida de que Verovio entiende un MusicXML (lo usa la transcripción y los tests)."""
from __future__ import annotations


def renders(xml: str) -> bool:
    from .render import Renderer
    from .score import Score
    try:
        r = Renderer(Score(name="x", source_fmt="musicxml", data=xml, vrv_fmt="musicxml"))
        return r.pages >= 1 and "<svg" in r.svg(1)
    except Exception:  # noqa: BLE001
        return False

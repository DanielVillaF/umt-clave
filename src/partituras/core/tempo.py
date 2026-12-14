"""Edición de tempo sobre MusicXML.

`<sound tempo="N">` es siempre negras por minuto (lo que usan Verovio, MuseScore y el MIDI).
Cambiar el tempo inicial escala TODOS los cambios de tempo posteriores en la misma proporción
(un accel./rit. escrito sigue siéndolo) y actualiza las indicaciones metronómicas visibles.
"""
from __future__ import annotations

from xml.etree import ElementTree as ET

DEFAULT_BPM = 120.0  # MusicXML sin tempo → convención General MIDI


def get_tempo(musicxml: str) -> float | None:
    root = ET.fromstring(musicxml.encode("utf-8"))
    for snd in root.iter("sound"):
        if snd.get("tempo"):
            try:
                return float(snd.get("tempo"))
            except ValueError:
                continue
    return None


def set_tempo(musicxml: str, bpm: float) -> str:
    if not 10 <= bpm <= 400:
        raise ValueError("El tempo debe estar entre 10 y 400 negras por minuto")
    root = ET.fromstring(musicxml.encode("utf-8"))
    current = get_tempo(musicxml)

    if current:
        ratio = bpm / current
        for snd in root.iter("sound"):
            if snd.get("tempo"):
                snd.set("tempo", _fmt(float(snd.get("tempo")) * ratio))
        visible = False
        for pm in root.iter("per-minute"):
            try:
                pm.text = _fmt(float(pm.text) * ratio)
                visible = True
            except (TypeError, ValueError):
                pass  # textos tipo "c. 60" se dejan como están
        if not visible:
            _add_visible_mark(root, bpm)
    else:
        _insert_initial_tempo(root, bpm)

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _add_visible_mark(root: ET.Element, bpm: float) -> None:
    """Hay <sound tempo> pero ninguna marca «♩ = N» visible: se añade al primer <direction>
    que lleva el tempo para que la partitura muestre el cambio."""
    for direction in root.iter("direction"):
        snd = direction.find("sound")
        if snd is not None and snd.get("tempo"):
            dtype = ET.Element("direction-type")
            metro = ET.SubElement(dtype, "metronome")
            ET.SubElement(metro, "beat-unit").text = "quarter"
            ET.SubElement(metro, "per-minute").text = _fmt(bpm)
            direction.insert(0, dtype)
            return
    # <sound> suelto (fuera de <direction>): se añade una indicación nueva al principio
    _insert_initial_tempo(root, bpm, sound=False)


def _insert_initial_tempo(root: ET.Element, bpm: float, sound: bool = True) -> None:
    measure = root.find("./part/measure")
    if measure is None:
        raise ValueError("La partitura no tiene compases")
    direction = ET.Element("direction", placement="above")
    dtype = ET.SubElement(direction, "direction-type")
    metro = ET.SubElement(dtype, "metronome")
    ET.SubElement(metro, "beat-unit").text = "quarter"
    ET.SubElement(metro, "per-minute").text = _fmt(bpm)
    if sound:
        ET.SubElement(direction, "sound", tempo=_fmt(bpm))
    # Tras <attributes> (clave, compás) si existe; si no, al principio del compás
    idx = next((i + 1 for i, el in enumerate(list(measure)) if el.tag == "attributes"), 0)
    measure.insert(idx, direction)


def _fmt(x: float) -> str:
    x = round(x, 2)
    return str(int(x)) if x == int(x) else str(x)

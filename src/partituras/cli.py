"""Punto de entrada.
  partituras                       → abre la app
  partituras archivo.mxl           → abre la app con ese archivo
  partituras convert IN OUT [--to fmt]
  partituras info IN
  partituras formats
  partituras reconocer PARTITURA.pdf [SALIDA.mxl]   (reconocimiento de notas en PDF/imagen)
  partituras transcribir AUDIO.mp3 [SALIDA.mxl|.mid] [--instrumento piano] [--compas 3/4] [--tempo 90]
  partituras convert AUDIO.flac SALIDA.mid|.musicxml|.pdf…   (transcribe y convierte)
  partituras convert PARTITURA.pdf SALIDA.musicxml|.mid…      (reconoce las notas y convierte)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "reconocer":
        return _recognize(argv[1:])
    if argv and argv[0] == "transcribir":
        return _transcribe(argv[1:])
    if argv and argv[0] in ("convert", "info", "formats"):
        return _cli(argv)
    p = argparse.ArgumentParser(prog="partituras", description="Lector y conversor de partituras")
    p.add_argument("file", nargs="?", help="partitura a abrir")
    p.add_argument("--debug", action="store_true", help="abre las devtools de la UI")
    p.add_argument("--selftest", action="store_true", help="comprueba ventana, audio y fuentes, y sale")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)
    from .app import run  # Qt solo se importa en modo GUI
    run(a.file, a.debug, a.selftest)
    return 0


def _recognize(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="partituras reconocer",
                                description="Reconoce las notas de un PDF o una imagen y las guarda en MusicXML")
    p.add_argument("src")
    p.add_argument("dst", nargs="?", help="por defecto: «obra (reconocido).mxl» junto al original")
    a = p.parse_args(argv)
    from .core import omr
    from .core.export import to_mxl
    src = Path(a.src)
    dst = Path(a.dst) if a.dst else src.with_name(f"{src.stem} (reconocido).mxl")
    try:
        res = _run_recognition(src)
    except omr.OmrError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    dst.write_bytes(to_mxl(res.musicxml) if dst.suffix.lower() == ".mxl" else res.musicxml.encode())
    print(f"✅ {dst}  ({res.pages} página(s); revisa el resultado: el reconocimiento puede fallar)")
    return 0


def _run_recognition(src: Path):
    import contextlib
    import io

    from .core import omr
    if not omr.available():
        raise omr.OmrError("El reconocimiento de notas no está instalado (extra «omr»)")
    last = ["", -1.0]

    def progress(msg, frac):
        key = msg.split("(")[0]
        if key != last[0] or frac - last[1] >= 0.1 or frac == 1.0:   # sin una línea por cada MB
            print(f"  {frac:4.0%}  {msg}", flush=True)
            last[0], last[1] = key, frac
    with contextlib.redirect_stderr(io.StringIO()):   # homr es muy hablador
        res = omr.recognize(src, progress)
    for w in res.warnings:
        print(f"⚠️  {w}")
    return res


def _transcribe_args(p: argparse.ArgumentParser) -> None:
    from .core.transcribe import INSTRUMENTS, TIME_SIGNATURES
    p.add_argument("--instrumento", default="todos", choices=list(INSTRUMENTS),
                   help="«todos» = partitura completa con un pentagrama por instrumento (por defecto); "
                        "si es un solo instrumento, nómbralo: el resultado es más fiable")
    from .core.instrument_classes import ENSEMBLES
    p.add_argument("--grupo", default="auto", choices=list(ENSEMBLES),
                   help="con --instrumento todos: tipo de grupo (limita los instrumentos posibles)")
    p.add_argument("--plantilla", default="",
                   help='con --instrumento todos: instrumentos exactos, p. ej. "2 flautas, 3 clarinetes, tuba"')
    p.add_argument("--motor", default="estandar", choices=["estandar", "muscriptor"],
                   help="muscriptor = alta calidad (externo: necesita uv y cuenta de Hugging Face; ver docs)")
    p.add_argument("--modelo", default="medium", choices=["small", "medium", "large"],
                   help="con --motor muscriptor: tamaño del modelo")
    p.add_argument("--compas", default="auto", choices=TIME_SIGNATURES, metavar="COMPÁS",
                   help="auto (por defecto), cambios (automático, con cambios de compás) o uno: 4/4, 3/8, 7/8…")
    p.add_argument("--tempo", type=float, help="negras por minuto (por defecto: se detecta)")
    p.add_argument("--sensibilidad", type=float, default=0.5, help="0 = solo notas claras … 1 = todas")
    p.add_argument("--corcheas", action="store_true", help="ritmo hasta corcheas (más sencillo de leer)")


def _run_transcription(src: Path, a):
    from .core import transcribe as tr
    last = [-1.0]

    def progress(msg, frac):
        if frac - last[0] >= 0.2 or frac == 1.0:
            print(f"  {frac:4.0%}  {msg}", flush=True)
            last[0] = frac
    opts = tr.Options(instrument=a.instrumento, ensemble=a.grupo, lineup=a.plantilla, engine=a.motor,
                      hq_model=a.modelo, time_signature=a.compas,
                      tempo=a.tempo,
                      sensitivity=a.sensibilidad, grid=2 if a.corcheas else 4, title=src.stem)
    res = tr.transcribe(src, opts, progress)
    print(f"🎧 {res.notes} notas · tempo {res.tempo:g} · {res.key} · {res.instrument}")
    if len(res.parts) > 1:
        print("🎼 Partes: " + ", ".join(res.parts))
    for w in res.warnings:
        print(f"⚠️  {w}")
    return res


def _transcribe(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="partituras transcribir",
                                description="Transcribe un audio (MP3, WAV, FLAC, OGG, AIFF) a MusicXML y MIDI")
    p.add_argument("src")
    p.add_argument("dst", nargs="?", help="por defecto: «audio (transcrito).mxl» y «.mid» junto al original")
    _transcribe_args(p)
    a = p.parse_args(argv)
    from .core import transcribe as tr
    from .core.export import to_mxl
    src = Path(a.src)
    try:
        res = _run_transcription(src, a)
    except tr.TranscribeError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    dst = Path(a.dst) if a.dst else src.with_name(f"{src.stem} (transcrito).mxl")
    ext = dst.suffix.lower()
    if ext in (".mid", ".midi"):
        dst.write_bytes(res.midi)
        print(f"✅ {dst}")
        return 0
    dst.write_bytes(to_mxl(res.musicxml) if ext == ".mxl" else res.musicxml.encode())
    mid = dst.with_suffix(".mid")
    mid.write_bytes(res.midi)
    print(f"✅ {dst}\n✅ {mid}  (interpretación tal cual, sin cuantizar)")
    return 0


def _cli(argv: list[str]) -> int:
    from .core import INPUT, OUTPUT, PageDoc, Renderer, export, open_document
    from .core.formats import PLANNED

    p = argparse.ArgumentParser(prog="partituras")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert", help="convierte un archivo")
    c.add_argument("src")
    c.add_argument("dst")
    c.add_argument("--to", choices=list(OUTPUT), help="formato (por defecto, según la extensión de DST)")
    _transcribe_args(c)   # solo cuentan si SRC es audio
    i = sub.add_parser("info", help="muestra datos de una partitura")
    i.add_argument("src")
    sub.add_parser("formats", help="lista formatos")
    a = p.parse_args(argv)

    try:
        if a.cmd == "formats":
            from .core.transcribe import AUDIO_EXT
            print("📥 Entrada:", " ".join(sorted(INPUT)))
            print("🎧 Audio (se transcribe):", " ".join(AUDIO_EXT))
            print("📤 Salida:")
            for k, (ext, label, loss) in OUTPUT.items():
                print(f"   {k:9} {ext:10} {label} — pérdidas: {loss}")
            print("🛠️  Planificado:", ", ".join(f"{k} ({v})" for k, v in PLANNED.items()))
            return 0
        from .core.transcribe import AUDIO_EXT
        if Path(a.src).suffix.lower() in AUDIO_EXT:
            if a.cmd == "info":
                import soundfile as sf
                inf = sf.info(a.src)
                print(f"🎧 {Path(a.src).stem} · audio {inf.format} · {inf.duration:.1f} s · "
                      f"{inf.samplerate} Hz · {inf.channels} canal(es) — se puede transcribir")
                return 0
            res = _run_transcription(Path(a.src), a)
            fmt = a.to or next((k for k, v in OUTPUT.items() if v[0] == Path(a.dst).suffix.lower()), None)
            if Path(a.dst).suffix.lower() in (".mid", ".midi") and not a.to:
                Path(a.dst).write_bytes(res.midi)   # el MIDI sin cuantizar suena más natural
                print(f"✅ {a.dst}")
                return 0
            if not fmt:
                p.error("No sé deducir el formato de salida; usa --to")
            from .core.score import Score
            doc = Score(name=Path(a.src).stem, data=res.musicxml, vrv_fmt="musicxml", source_fmt="audio")
            out = export(doc, fmt, a.dst, Renderer(doc), [])
            print(f"✅ {out}  (pérdidas: {OUTPUT[fmt][2]})")
            return 0
        doc = open_document(a.src)
        r = None if isinstance(doc, PageDoc) else Renderer(doc)
        if a.cmd == "info":
            pages = doc.pages if r is None else r.pages
            kind = "documento (ver y anotar)" if r is None else "partitura"
            print(f"🎼 {doc.name} · {kind} · formato {doc.source_fmt} · {pages} página(s)")
            return 0
        from .core import annotations as ann
        notes = ann.load(a.src)
        fmt = a.to or next((k for k, v in OUTPUT.items() if v[0] == Path(a.dst).suffix.lower()), None)
        if not fmt:
            p.error("No sé deducir el formato de salida; usa --to")
        if r is None and fmt != "pdf":      # PDF o imagen a un formato con notas: primero hay que reconocerlas
            from .core.score import Score
            res = _run_recognition(Path(a.src))
            doc = Score(name=doc.name, data=res.musicxml, vrv_fmt="musicxml", source_fmt="omr")
            r, notes = Renderer(doc), []     # los trazos eran de aquellas páginas, no de estas
        out = export(doc, fmt, a.dst, r, notes)
        print(f"✅ {out}  (pérdidas: {OUTPUT[fmt][2]})")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"❌ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

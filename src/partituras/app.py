"""App de escritorio: ventana nativa (pywebview + Qt) con la UI en HTML.
Sin servidor ni navegador: la UI llama a Python directamente vía window.pywebview.api."""
from __future__ import annotations

import base64
import functools
import logging
import os
import re
import sys
import threading
from xml.etree import ElementTree as ET
from fractions import Fraction as F
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

import webview

from . import __version__
from .core import (
    OUTPUT,
    PAGE_OUTPUTS,
    LoadError,
    PageDoc,
    PageDocError,
    Renderer,
    Score,
    UnsupportedFormat,
    export,
    omr,
    open_document,
    recent,
    thumbs,
)
from .core import annotations as ann
from .core import instruments as inst
from .core import notes as notes_engine
from .core import signs as signs_engine
from .core import settings
from .core import smufl
from .core.system_theme import system_dark
from .core.export import to_mxl
from .core import render as render_mod
from .core.render import page_delta
from .core.formats import INPUT
from .core.history import History
from .core import transcribe as tr
from .core.instrument_classes import ENSEMBLES
from .core.omr_fix import clear_review_marks, review_marks
from .core.tempo import set_tempo

log = logging.getLogger("partituras")

# Compatibilidad pywebview 5.x / 6.x
_OPEN = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
_SAVE = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
_FOLDER = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
SCORE_VIEWBOX = (2100, 2970)  # A4 en unidades Verovio (ver core/render.py)


class Api:
    """Todo método público es invocable desde JS y devuelve datos serializables a JSON."""

    def __init__(self):
        self._window: webview.Window | None = None
        self._doc: Score | PageDoc | None = None
        self._renderer: Renderer | None = None
        self._path: Path | None = None
        self._new = False            # partitura nueva sin guardar: _path es solo dónde se propondrá guardarla
        self._notes: dict = {"version": 1, "pages": {}}
        self._tempo_edited = False
        self._overrides: dict[str, int] = {}
        self._parts: list[inst.PartSound] = []
        self._history = History()
        self._clip: dict | None = None   # compases copiados: se conservan al cambiar de partitura
        self._dirty = False          # cambios de tempo/instrumento sin guardar (las anotaciones se guardan solas)
        self._quit_ok = False
        self._omr: dict = {"state": "idle"}
        self._tr: dict = {"state": "idle"}
        self._tr_cancel = threading.Event()
        self._omr_cancel = threading.Event()
        self._io = threading.Lock()

    def bind(self, window: webview.Window) -> None:
        self._window = window

    def info(self) -> dict:
        return {"version": __version__, "engine": getattr(webview, "renderer", "?"),
                "sounds": inst.catalog(), "home": str(Path.home()), "windows": os.name == "nt",
                "settings": settings.load()}

    def system_dark(self) -> bool | None:
        return system_dark()

    def glyphs(self, codes: list) -> dict:
        """Dibujos de símbolos musicales (SMuFL) para los botones de la paleta."""
        try:
            return smufl.icons(list(codes)[:200])
        except (OSError, ValueError) as e:
            return {"error": f"No se han podido leer los símbolos: {e}"}

    def save_settings(self, changes: dict) -> dict:
        try:
            return settings.save(changes)
        except OSError as e:
            return {"error": f"No se ha podido guardar el ajuste: {e}"}

    def set_condense(self, on: bool) -> dict:
        """Ver > Ocultar pentagramas en silencio: se guarda y, con una partitura abierta, se maqueta otra vez."""
        render_mod.CONDENSE = bool(on)
        try:
            settings.save({"condense": bool(on)})
        except OSError as e:
            log.warning("ajuste condense: %s", e)
        if not isinstance(self._doc, Score):
            return {}
        try:
            self._renderer = Renderer(self._doc)
        except RuntimeError as e:
            return {"error": str(e)}
        return {"meta": self._meta()}

    # --- abrir ---------------------------------------------------------
    def open_dialog(self) -> dict:
        exts = ";".join(f"*{e}" for e in INPUT)  # pywebview exige ";" como separador
        audio = ";".join(f"*{e}" for e in tr.AUDIO_EXT)
        res = self._window.create_file_dialog(_OPEN, file_types=(
            f"Partituras y audio ({exts};{audio})", f"Partituras ({exts})", f"Audio para transcribir ({audio})",
            "Todos (*.*)"))
        if not res:
            return {"cancelled": True}
        return self.open_path(res[0])

    def open_path(self, path: str) -> dict:
        if not Path(path).is_file():     # un reciente que se movió o se borró: no es un archivo dañado
            return {"error": f"«{Path(path).name}» ya no está en su sitio: se ha movido, cambiado de nombre o "
                             "borrado. Si estaba en un disco externo, conéctalo y vuelve a intentarlo.", "missing": True,
                    "path": str(path)}
        if Path(path).suffix.lower() in tr.AUDIO_EXT:
            return self.audio_info(path)   # el audio no se abre: se ofrece transcribirlo
        try:
            doc = open_document(path)
            self._overrides = {}
            self._parts = self._prepare_instruments(doc) if isinstance(doc, Score) else []
            renderer = Renderer(doc) if isinstance(doc, Score) else None
        except (LoadError, UnsupportedFormat, PageDocError, RuntimeError, ValueError) as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001 — archivo dañado (XML mal formado…): se explica, no se cuelga
            log.exception("No se pudo abrir %s", path)
            return {"error": f"No se puede abrir «{Path(path).name}»: el archivo está dañado o no es lo que dice "
                             "su extensión."}
        old = self._doc
        self._doc, self._renderer, self._path = doc, renderer, Path(path)
        self._new = False
        if isinstance(old, PageDoc) and old is not doc:
            threading.Thread(target=self._close_later, args=(old,), daemon=True, name="thumb").start()
        self._notes = ann.load(path)
        self._tempo_edited = False
        self._dirty = False
        self._history.clear()
        recent.add(path, doc.source_fmt, renderer.pages if renderer else doc.pages)
        self._refresh_thumb()
        self._window.title = f"{doc.name} — UMT - Clave"
        meta = self._meta()
        if getattr(doc, "notice", ""):
            meta["notice"] = doc.notice
        return meta

    # --- partituras nuevas (etapa 4 de la 2.0) -------------------------
    def score_templates(self) -> dict:
        """Plantillas y catálogo de instrumentos para el asistente de partitura nueva."""
        from .core import newscore
        from .core import structure as S
        return {"templates": newscore.templates(), "instruments": S.catalog(), "last": settings.load()["newTemplate"]}

    def new_score(self, spec: dict) -> dict:
        """Crea una partitura nueva (ver core/newscore.py) y la abre sin guardar: Ctrl+S pregunta dónde."""
        from .core import newscore
        try:
            xml = newscore.create(spec or {})
            title = str((spec or {}).get("title") or "").strip()
            name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title).strip(" .")[:80] or "Partitura nueva"
            doc = Score(name, "nuevo", xml, "musicxml")
            renderer = Renderer(doc)
        except notes_engine.NoteError as e:
            return {"error": str(e)}
        except (RuntimeError, ValueError, TypeError, KeyError) as e:
            log.exception("new_score %s", spec)
            return {"error": f"No se pudo crear la partitura: {e}"}
        old = self._doc
        if isinstance(old, PageDoc):
            threading.Thread(target=self._close_later, args=(old,), daemon=True, name="thumb").start()
        self._doc, self._renderer = doc, renderer
        self._overrides = {}
        self._parts = self._prepare_instruments(doc)
        self._path, self._new = self._new_folder() / f"{name}.mxl", True
        self._notes = {"version": 1, "pages": {}}
        self._tempo_edited = False
        self._dirty = True
        self._history.clear()
        self._update_title()
        return self._meta()

    @staticmethod
    def _new_folder() -> Path:
        """Dónde se propone guardar una partitura nueva: la carpeta del último archivo abierto que exista."""
        for e in recent.list_items():
            if e.get("exists") and Path(e["folder"]).is_dir():
                return Path(e["folder"])
        return Path.home()

    def _meta(self) -> dict:
        doc = self._doc
        if isinstance(doc, PageDoc):
            return {"name": doc.name, "file": self._path.name, "path": str(self._path), "dirty": False,
                "omr": self.omr_status(), "kind": "pages", "format": doc.source_fmt,
                    "pages": [{"w": w, "h": h} for w, h in doc.sizes],
                    "outputs": self._outputs(PAGE_OUTPUTS), "annotations": self._notes}
        r = self._renderer
        return {"name": doc.name, "file": self._path.name, "path": str(self._path), "dirty": self._dirty,
                "canUndo": self._history.can_undo, "canRedo": self._history.can_redo,
                "saveInPlace": self._can_save_in_place(), "kind": "score", "format": doc.source_fmt,
                "pages": [{"w": SCORE_VIEWBOX[0], "h": SCORE_VIEWBOX[1]}] * r.pages,
                "outputs": self._outputs(list(OUTPUT)), "annotations": self._notes,
                "tempoEdited": self._tempo_edited, "parts": [p.as_dict() for p in self._parts], "isNew": self._new,
                "reviewMarks": review_marks(doc.data) if doc.vrv_fmt == "musicxml" else 0}

    def _prepare_instruments(self, doc: Score) -> list[inst.PartSound]:
        """MusicXML (y MIDI, que llega convertido): se completa con el sonido de cada parte.
        ABC/MEI/Humdrum se muestran tal cual (Verovio los toca con piano) hasta que se elige un sonido."""
        if doc.vrv_fmt == "musicxml":
            xml, parts = inst.apply(doc.musicxml(), self._overrides)
            doc.replace_musicxml(xml)
            self._with_ids(doc)
            return parts
        parts = inst.analyze(doc.musicxml())
        for p in parts:
            p.program, p.channel, p.source = 0, 1, "por defecto"
        return parts

    @staticmethod
    def _with_ids(doc: Score) -> None:
        """Un id en cada nota y cada compás antes de dibujar: es lo que dice qué nota se ha pulsado."""
        if doc.vrv_fmt == "musicxml" and notes_engine.ensure_ids(doc.tree()):
            doc.touched()

    @staticmethod
    def _outputs(ids: list[str]) -> list[dict]:
        return [{"id": k, "ext": OUTPUT[k][0], "label": OUTPUT[k][1], "losses": OUTPUT[k][2]} for k in ids]

    def page(self, n: int) -> dict:
        n = int(n)
        if isinstance(self._doc, PageDoc):
            return {"img": self._doc.png_data_url(n)}
        if self._renderer:
            return {"svg": self._renderer.svg(n)}
        return {}

    # --- reproductor y tempo -------------------------------------------
    def playback(self) -> dict:
        # Se trabaja con la obra y el dibujo de este momento: si mientras tanto se abre otro archivo (un PDF, por
        # ejemplo), self._renderer cambia o se queda en None a mitad, y la respuesta ya no sirve a nadie.
        doc, renderer = self._doc, self._renderer
        if not renderer or not isinstance(doc, Score):
            return {"error": "La reproducción necesita una partitura con notas (no un PDF o una imagen)"}
        relayout = renderer.stale
        if relayout:                     # se han escrito notas: la maquetación y los tiempos de antes no valen
            renderer = self._renderer = Renderer(doc)
        pitches = None
        if doc.vrv_fmt == "musicxml":
            with doc.lock:
                pitches = notes_engine.sounding_pitches(doc.tree())
        data = renderer.playback(pitches)
        if relayout:
            data["meta"] = self._meta()
        data["midi"] = base64.b64encode(renderer.midi()).decode()
        return data

    def set_tempo(self, bpm: float) -> dict:
        if not isinstance(self._doc, Score):
            return {"error": "Solo se puede cambiar el tempo de una partitura con notas"}
        res = self._edit(lambda x: set_tempo(x, float(bpm)), "cambiar el tempo")
        self._tempo_edited = self._tempo_edited or "error" not in res
        return res if "error" in res else self._meta()

    def score_outline(self) -> dict:
        """Partes y compases de la partitura abierta (diálogo «Intercambiar compases»)."""
        from .core.edit import EditError, outline
        if not isinstance(self._doc, Score):
            return {"error": "Solo en partituras con notas"}
        try:
            return outline(self._doc.musicxml())
        except EditError as e:
            return {"error": str(e)}

    # --- editar compases y deshacer ------------------------------------
    def _remember(self) -> None:
        """Guarda la partitura tal como está antes de cambiarla (lo llama toda edición)."""
        self._history.push(self._state())

    def _state(self) -> dict:
        d = self._doc
        return {"data": d.data, "fmt": d.vrv_fmt, "xml": d._musicxml, "overrides": dict(self._overrides),
                "parts": list(self._parts), "tempo": self._tempo_edited, "dirty": self._dirty}

    def _restore(self, st: dict) -> None:
        d = self._doc
        d.data, d.vrv_fmt, d._musicxml = st["data"], st["fmt"], st["xml"]
        self._overrides, self._parts = dict(st["overrides"]), list(st["parts"])
        self._tempo_edited, self._dirty = st["tempo"], st["dirty"]
        self._renderer = Renderer(d)
        self._update_title()

    def undo_score(self) -> dict:
        return self._travel(self._history.undo)

    def redo_score(self) -> dict:
        return self._travel(self._history.redo)

    def _travel(self, step) -> dict:
        if not isinstance(self._doc, Score):
            return {"error": "No hay nada que deshacer"}
        st = step(self._state, self._dirty)
        if st is None:
            return {"error": "No hay nada que deshacer"}
        if "patch" in st:                # un cambio de notas: se intercambian sus compases, sin releer la obra
            doc, patch = self._doc, st["patch"]
            self._dirty = st["dirty"]
            with doc.lock:
                patch.swap(doc.tree())
                doc.touched()
                out = self._redraw(patch.shown)
            self._update_title()
            return out
        self._restore(st)
        return self._meta()

    def _edit(self, change, what: str) -> dict:
        """Aplica una edición del MusicXML; si algo falla, la partitura queda como estaba."""
        from .core.edit import EditError
        if not isinstance(self._doc, Score):
            return {"error": "Solo se puede editar una partitura con notas"}
        before = self._state()
        try:
            self._doc.replace_musicxml(change(self._doc.musicxml()))
            self._with_ids(self._doc)
            renderer = Renderer(self._doc)
        except EditError as e:
            self._restore(before)
            return {"error": str(e)}
        except (ValueError, RuntimeError) as e:
            self._restore(before)
            return {"error": f"No se pudo {what}: {e}"}
        self._history.push(before)
        self._renderer = renderer
        self._dirty = True
        self._update_title()
        return self._meta()

    def swap_measures(self, part_a: str, part_b: str, first: str, last: str) -> dict:
        """Intercambia el contenido de los compases first…last (números escritos) entre dos partes."""
        from .core import edit
        return self._edit(lambda x: edit.swap_measures(x, str(part_a), str(part_b), str(first), str(last)),
                          "hacer el intercambio")

    def move_measures(self, parts: list, first: int, last: int, to_part: str, to_measure: int) -> dict:
        from .core import edit
        return self._edit(lambda x: edit.move_measures(x, list(parts), first, last, str(to_part), to_measure),
                          "mover los compases")

    def clear_measures(self, parts: list, first: int, last: int) -> dict:
        from .core import edit
        return self._edit(lambda x: edit.clear_measures(x, list(parts), first, last), "vaciar los compases")

    def copy_measures(self, parts: list, first: int, last: int) -> dict:
        from .core import edit
        if not isinstance(self._doc, Score):
            return {"error": "Solo se pueden copiar compases de una partitura con notas"}
        try:
            self._clip = edit.copy_measures(self._doc.musicxml(), list(parts), first, last)
        except edit.EditError as e:
            return {"error": str(e)}
        return {"parts": self._clip["parts"], "measures": self._clip["measures"]}

    def paste_measures(self, to_part: str, to_measure: int) -> dict:
        from .core import edit
        if not self._clip:
            return {"error": "No hay compases copiados"}
        return self._edit(lambda x: edit.paste_measures(x, self._clip, str(to_part), to_measure),
                          "pegar los compases")

    # --- estructura: compases, barras, clave, armadura, compás y partes --------
    def structure_info(self, part: int = 0, measure: int = 0) -> dict:
        """Lo que rige en ese compás (para proponerlo en los diálogos) y el catálogo de instrumentos."""
        from .core import structure as S
        doc = self._doc
        if not isinstance(doc, Score) or not self._renderer:
            return {"error": "Solo en partituras con notas"}
        try:
            with doc.lock:
                root = doc.tree()
                out = S.where(root, int(part), int(measure))
                out.update(S.outline(root))
        except (S.StructureError, ValueError, IndexError, ET.ParseError) as e:
            return {"error": str(e)}
        out["instruments"] = S.catalog()
        out["clefNames"] = S.CLEF_NAMES
        out["barStyles"] = S.BAR_STYLES
        return out

    _PART_OPS = {"part_add", "part_remove", "part_move", "part_change"}

    def structure(self, op: str, args: dict | None = None) -> dict:
        """Un cambio de estructura (ver core/structure.py). Se maqueta toda la obra; deshacer guarda la partitura
        entera de antes."""
        from .core import structure as S
        doc = self._doc
        if not isinstance(doc, Score) or not self._renderer:
            return {"error": "Solo se puede cambiar la estructura de una partitura con notas"}
        a = dict(args or {})
        before = self._state()
        try:
            with doc.lock:
                if doc.vrv_fmt != "musicxml":
                    doc.replace_musicxml(doc.musicxml())
                root = doc.tree()
                extra = self._structure_op(S, root, op, a) or {}
                notes_engine.ensure_ids(root)
                notes_engine._index.pop(root, None)      # los compases se han movido: el índice de notas, de nuevo
                doc.touched()
            if op in self._PART_OPS:
                if op == "part_change":
                    self._overrides.pop(str(extra.get("id", "")), None)
                self._parts = self._prepare_instruments(doc)
            self._renderer = Renderer(doc)
        except (S.StructureError, notes_engine.NoteError) as e:
            self._restore(before)
            return {"error": str(e)}
        except (ValueError, RuntimeError, KeyError, IndexError, TypeError, ET.ParseError) as e:
            log.exception("structure %s %s", op, a)
            self._restore(before)
            return {"error": f"No se pudo hacer el cambio: {e}"}
        self._history.push(before)
        self._dirty = True
        self._update_title()
        out = self._meta()
        out.update({k: v for k, v in extra.items() if k != "id"})
        return out

    @staticmethod
    def _structure_op(S, root, op: str, a: dict) -> dict | None:
        m = int(a.get("measure", a.get("from", 0)))
        if op == "insert":
            m0, m1 = S.insert_measures(root, int(a["at"]), int(a.get("count", 1)))
            return {"select": [m0, m1]}
        if op == "delete":
            return {"select": [S.delete_measures(root, int(a["from"]), int(a["to"]))] * 2}
        if op == "pickup":
            v = a.get("length")
            S.set_pickup(root, F(v).limit_denominator(64) if v else None)
            return None
        if op == "barline":
            S.set_barline(root, m, str(a["style"]))
            return None
        if op == "repeat":
            return {"on": S.repeat_range(root, int(a["from"]), int(a["to"]), a.get("times"))}
        if op == "repeat_mark":
            S.set_repeat(root, m, str(a["direction"]), bool(a.get("on", True)), a.get("times"))
            return None
        if op == "ending":
            S.set_ending(root, int(a["from"]), int(a["to"]), str(a["number"]))
            return None
        if op == "ending_remove":
            S.remove_ending(root, m)
            return None
        if op == "clef":
            S.set_clef(root, int(a["part"]), m, int(a.get("staff", 1)), str(a["clef"]))
            return None
        if op == "key":
            parts = a.get("parts")
            S.set_key(root, m, int(a["fifths"]), a.get("mode") or None,
                      [int(p) for p in parts] if parts is not None else None)
            return None
        if op == "time":
            m0, m1 = S.set_time(root, m, str(a["beats"]), int(a["beatType"]), a.get("symbol") or None)
            return {"select": [m0, m1]}
        if op == "part_add":
            return {"part": S.add_part(root, str(a["instrument"]), int(a["at"]))}
        if op == "part_remove":
            S.remove_part(root, int(a["part"]))
            return None
        if op == "part_move":
            return {"part": S.move_part(root, int(a["part"]), int(a["delta"]))}
        if op == "part_change":
            pid = root.findall("part")[int(a["part"])].get("id")
            S.change_instrument(root, int(a["part"]), str(a["instrument"]))
            return {"id": pid}
        raise S.StructureError(f"Operación desconocida: {op}")

    def score_grid(self) -> dict:
        """Para seleccionar con el ratón: compases en orden (su id en el dibujo) y pentagramas de cada parte."""
        out = self.score_outline()
        if "error" not in out:
            out["ids"] = self._renderer.measure_ids()
        return out

    # --- escribir notas -------------------------------------------------
    def notes_begin(self) -> dict:
        """Antes de escribir notas: la partitura tiene que ser MusicXML con ids (un ABC o un MEI se convierte,
        sin perder nada de lo que se ve). Si ha hecho falta, la interfaz vuelve a cargar las páginas."""
        doc = self._doc
        if not isinstance(doc, Score) or not self._renderer:
            return {"error": "Solo se pueden escribir notas en una partitura con notas (no en un PDF o una imagen)"}
        if doc.vrv_fmt == "musicxml":
            return {"ok": True}
        try:
            with doc.lock:
                doc.replace_musicxml(doc.musicxml())
                self._with_ids(doc)
            self._renderer = Renderer(doc)
        except (ValueError, RuntimeError, ET.ParseError) as e:
            return {"error": f"No se pudo preparar la partitura para escribir notas: {e}"}
        return {"ok": True, "meta": self._meta()}

    def notes_end(self) -> dict:
        """Al dejar de escribir: si se han escrito notas, se maqueta otra vez toda la obra."""
        if not self._renderer or not self._renderer.stale:
            return {"ok": True}
        try:
            self._renderer = Renderer(self._doc)
        except RuntimeError as e:
            return {"error": str(e)}
        return {"ok": True, "meta": self._meta()}

    def _redraw(self, changed) -> dict:
        """Las páginas donde caen los compases cambiados, con la maquetación de antes. Si son muchas, o el
        cambio afecta a toda una parte, se maqueta todo otra vez."""
        r, doc = self._renderer, self._doc
        base = {"dirty": self._dirty, "canUndo": self._history.can_undo, "canRedo": self._history.can_redo,
                "patch": True}
        pages = sorted({r.page_of(mi) for _, mi in changed if mi >= 0} - {0})
        whole = any(mi < 0 for _, mi in changed)
        if not whole and len(pages) <= 6:
            try:
                out = []
                for n in pages:
                    old = r.edited.get(n)
                    svg = r.redraw_page(doc.tree(), n)
                    delta = page_delta(old, svg) if old else None
                    # con la página ya redibujada antes, basta con mandar sus compases cambiados (en una banda,
                    # un compás son decenas de KB y la página entera, cientos)
                    out.append({"n": n, "measures": [{"id": i, "svg": s} for i, s in delta]} if delta is not None
                               else {"n": n, "svg": svg})
                return {**base, "pages": out}
            except (RuntimeError, IndexError) as e:
                log.warning("redibujo rápido fallido, se maqueta todo: %s", e)
        self._renderer = Renderer(doc)
        return {**base, "meta": self._meta()}

    def note_edit(self, op: str, args: dict | None = None) -> dict:
        """Una operación sobre la nota elegida (ver core/notes.py). Devuelve las páginas redibujadas, la nota que
        queda elegida y el cursor de escritura."""
        N, doc = notes_engine, self._doc
        if not isinstance(doc, Score) or not self._renderer or doc.vrv_fmt != "musicxml":
            return {"error": "Solo se pueden escribir notas en una partitura con notas"}
        a = dict(args or {})
        nid = str(a.get("id") or "")
        try:
            with doc.lock:
                root = doc.tree()
                if op in ("next", "prev", "up", "down", "info"):          # moverse: no cambia nada
                    sel = (nid if op == "info" else
                           N.neighbor(root, nid, 1 if op == "next" else -1) if op in ("next", "prev") else
                           N.chord_step(root, nid, 1 if op == "up" else -1))
                    return {"select": sel, "info": self._note_info(root, sel)}
                if op == "span":                                           # las notas entre dos elegidas
                    return {"ids": signs_engine.span_ids(root, nid, str(a.get("to") or "") or None)}
                if op == "measure_signs":                                  # saltos y ensayo de un compás
                    m = int(a.get("measure", 0))
                    return {"jumps": signs_engine.jumps_in(root, m), "rehearsal": signs_engine.rehearsal_in(root, m)}
                patch = N.Patch(root)
                try:
                    res = self._note_op(N, root, op, a, nid, patch)
                except Exception:
                    if patch:
                        patch.swap()                      # nada a medias
                    raise
                if not patch:
                    return {"select": res.select, "cursor": res.cursor, "info": self._note_info(root, res.select)}
                doc.touched()
                patch.shown = set(res.changed)
                self._history.push_patch(patch, self._dirty)
                self._dirty = True
                out = self._redraw(res.changed)
                out.update(select=res.select, cursor=res.cursor, info=self._note_info(root, res.select))
        except N.NoteError as e:
            return {"error": str(e)}
        except (KeyError, ValueError, TypeError, IndexError, StopIteration) as e:
            log.exception("note_edit %s %s", op, a)
            return {"error": f"No se pudo cambiar la nota: {e}"}
        self._update_title()
        return out

    @staticmethod
    def _note_info(root, nid: str | None) -> dict | None:
        """Lo que la barra de notas y los menús enseñan de la nota elegida, con sus signos."""
        if not nid:
            return None
        info = notes_engine.info(root, nid)
        info.update(signs_engine.marks(root, nid))
        return info

    @staticmethod
    def _note_op(N, root, op: str, a: dict, nid: str, patch):
        if op in signs_engine.OPS:                    # signos (etapa 3): core/signs.py
            return signs_engine.apply(root, op, a, nid, patch)
        if op == "pitch":
            return N.move_pitch(root, nid, str(a.get("how", "diatonic")), int(a.get("amount", 1)), patch)
        if op == "alter":
            return N.set_alter(root, nid, int(a["alter"]), patch)
        if op == "respell":
            return N.respell(root, nid, patch)
        if op == "length":
            return N.set_length(root, nid, str(a["type"]), int(a.get("dots", 0)), patch)
        if op == "dot":
            return N.toggle_dot(root, nid, patch)
        if op == "rest":
            return N.to_rest(root, nid, patch, whole=bool(a.get("whole")))
        if op == "enter":
            step = a.get("step")
            if step is not None and str(step).upper() not in N.STEPS:
                raise N.NoteError("Las notas se escriben con las letras A-G (La, Si, Do, Re, Mi, Fa, Sol)")
            return N.enter(root, nid, str(step).upper() if step else None, str(a["type"]), int(a.get("dots", 0)),
                           patch)
        if op == "paste":                     # lo copiado (nota, acorde o silencio) en el cursor
            pitches = [(str(s).upper(), int(al), int(o)) for s, al, o in a.get("pitches") or []]
            if any(s not in N.STEPS for s, _, _ in pitches):
                raise N.NoteError("Lo copiado no es una nota")
            return N.enter(root, nid, None, str(a["type"]), int(a.get("dots", 0)), patch, pitches=pitches)
        if op == "chord":
            return N.add_to_chord(root, nid, step=str(a["step"]).upper() if a.get("step") else None,
                                  interval=int(a["interval"]) if a.get("interval") else None, patch=patch)
        if op == "transpose":
            parts = a.get("parts")
            return N.transpose(root, [int(p) for p in parts] if parts is not None else None, int(a["from"]),
                               int(a["to"]), int(a["semitones"]), int(a["steps"]), patch)
        raise N.NoteError(f"Operación desconocida: {op}")

    def clear_review_marks(self) -> dict:
        """Quita el color naranja/rojo que deja el reconocimiento en las notas a revisar."""
        if not isinstance(self._doc, Score) or self._doc.vrv_fmt != "musicxml":
            return {"error": "Esta partitura no tiene marcas de revisión"}
        self._remember()
        self._doc.replace_musicxml(clear_review_marks(self._doc.data))
        self._with_ids(self._doc)
        self._renderer = Renderer(self._doc)
        self._dirty = True
        self._update_title()
        return self._meta()

    def set_instrument(self, part_id: str, program: int) -> dict:
        if not isinstance(self._doc, Score):
            return {"error": "Solo se puede cambiar el instrumento de una partitura con notas"}
        program = int(program)
        if not (program == inst.DRUMS or 0 <= program <= 127):
            return {"error": "Sonido no válido"}
        before = self._state()
        try:
            self._overrides[str(part_id)] = program
            if self._doc.vrv_fmt != "musicxml":  # ABC/MEI → MusicXML, como al cambiar el tempo
                self._doc.replace_musicxml(self._doc.musicxml())
            self._parts = self._prepare_instruments(self._doc)
            self._renderer = Renderer(self._doc)
        except (ValueError, RuntimeError) as e:
            self._restore(before)
            return {"error": f"No se pudo cambiar el instrumento: {e}"}
        self._history.push(before)
        self._dirty = True
        self._update_title()
        return self._meta()

    # --- anotaciones ---------------------------------------------------
    def save_annotations(self, data: dict) -> dict:
        if not self._path:
            return {"error": "No hay ninguna partitura abierta"}
        self._notes = data
        if self._new:                     # aún sin archivo: se guardan con él («Guardar como»)
            return {"saved": None}
        try:
            with self._io:
                where = ann.save(self._path, data)
        except OSError as e:
            return {"error": f"No se pudieron guardar las anotaciones: {e}"}
        self._refresh_thumb()
        return {"saved": str(where) if where else None}

    # --- guardar, cerrar, salir ----------------------------------------
    def _update_title(self) -> None:
        if self._window and self._doc:
            self._window.title = f"{'• ' if self._dirty else ''}{self._doc.name} — UMT - Clave"

    def _can_save_in_place(self) -> bool:
        return isinstance(self._doc, Score) and self._doc.source_fmt in ("musicxml", "mxl")

    def _write_score(self, target: Path) -> None:
        xml = self._doc.musicxml()
        data = to_mxl(xml) if target.suffix.lower() == ".mxl" else xml.encode("utf-8")
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

    def save(self) -> dict:
        """Guardar: sobrescribe el MusicXML original (con copia .bak la primera vez).
        MIDI/ABC/MEI no se sobrescriben: se pide «Guardar como» en MusicXML."""
        if not self._doc:
            return {"error": "No hay ninguna partitura abierta"}
        if isinstance(self._doc, PageDoc):
            return {"saved": str(self._path), "note": "Las anotaciones se guardan solas al dibujar"}
        if not self._can_save_in_place():
            return {"needsSaveAs": True}
        if not self._dirty:
            return {"saved": str(self._path), "note": "No hay cambios que guardar"}
        backup = self._path.with_name(self._path.name + ".bak")
        try:
            with self._io:
                if not backup.exists():
                    backup.write_bytes(self._path.read_bytes())
                self._write_score(self._path)
        except OSError as e:
            return {"error": f"No se pudo guardar: {e}"}
        self._dirty = False
        self._history.saved()
        self._update_title()
        self._refresh_thumb()
        return {"saved": str(self._path), "backup": str(backup)}

    def save_as(self) -> dict:
        if not isinstance(self._doc, Score):
            return {"error": "«Guardar como» es para partituras con notas; un PDF se exporta con Exportar"}
        res = self._window.create_file_dialog(
            _SAVE, directory=str(self._path.parent), save_filename=f"{self._doc.name}.mxl",
            file_types=("MusicXML comprimido (*.mxl)", "MusicXML (*.musicxml)"))
        if not res:
            return {"cancelled": True}
        target = Path(res if isinstance(res, str) else res[0])
        if target.suffix.lower() not in (".mxl", ".musicxml", ".xml"):
            target = target.with_suffix(".mxl")
        try:
            with self._io:
                self._write_score(target)
                if ann.has_any(self._notes):  # las anotaciones acompañan a la copia nueva
                    ann.save(target, self._notes)
        except OSError as e:
            return {"error": f"No se pudo guardar: {e}"}
        # A partir de aquí se trabaja sobre el archivo nuevo
        self._path, self._new = target, False
        self._doc.name = target.stem
        self._doc.source_fmt = "mxl" if target.suffix.lower() == ".mxl" else "musicxml"
        self._dirty = False
        self._history.saved()
        self._update_title()
        recent.add(target, self._doc.source_fmt, self._renderer.pages)
        self._refresh_thumb()
        return {"saved": str(target), "meta": self._meta()}

    @staticmethod
    def _close_later(doc) -> None:
        """Cierra un PDF anterior cuando termine su miniatura (los hilos «thumb» lo pueden estar usando)."""
        for t in threading.enumerate():
            if t.name == "thumb" and t is not threading.current_thread():
                t.join(30)
        doc.close()

    def close_doc(self) -> dict:
        if isinstance(self._doc, PageDoc):
            threading.Thread(target=self._close_later, args=(self._doc,), daemon=True, name="thumb").start()
        self._doc = self._renderer = self._path = None
        self._new = False
        self._notes, self._dirty, self._parts = {"version": 1, "pages": {}}, False, []
        self._window.title = "UMT - Clave"
        return {"closed": True}

    def is_dirty(self) -> bool:
        return self._dirty

    def quit(self, force: bool = False) -> dict:
        if self._dirty and not force:
            return {"dirty": True}
        self._quit_ok = True
        threading.Thread(target=self._window.destroy, daemon=True).start()
        return {"quitting": True}

    def on_closing(self):
        """Botón ✕ de la ventana: la interfaz guarda lo pendiente y pregunta si hay cambios."""
        if self._quit_ok:
            return True
        threading.Thread(target=lambda: self._window.evaluate_js("app.requestQuit()"), daemon=True).start()
        return False

    # --- reconocimiento de notas (OMR) -----------------------------------
    def omr_status(self) -> dict:
        ok = omr.available()
        return {"available": ok, "ready": ok and omr.models_ready(), "downloadMB": 135,
                "running": self._omr.get("state") in ("running",)}

    def omr_start(self) -> dict:
        if not isinstance(self._doc, PageDoc):
            return {"error": "El reconocimiento de notas es para PDF e imágenes"}
        if not omr.available():
            return {"error": "El reconocimiento de notas no está instalado en esta copia de la app"}
        if self._omr.get("state") == "running":
            return {"error": "Ya hay un reconocimiento en marcha"}
        src = self._path
        self._omr_cancel.clear()
        self._omr = {"state": "running", "msg": "Empezando…", "frac": 0.0, "src": str(src), "pages": self._doc.pages}

        def progress(msg, frac):
            self._omr.update(msg=msg, frac=round(frac, 3))

        def work():
            try:
                res = omr.recognize(src, progress, self._omr_cancel)
                out = self._omr_target(src)
                out.write_bytes(to_mxl(res.musicxml))
                self._omr = {"state": "done", "result": str(out), "src": str(src), "pages": res.pages,
                             "warnings": res.warnings, "frac": 1.0, "msg": "Terminado"}
            except omr.Cancelled:
                self._omr = {"state": "cancelled", "src": str(src)}
            except Exception as e:  # noqa: BLE001 — se muestra al usuario
                log.exception("OMR")
                self._omr = {"state": "error", "src": str(src), "error": str(e)}
        threading.Thread(target=work, daemon=True, name="omr").start()
        return {"started": True}

    @staticmethod
    def _omr_target(src: Path) -> Path:
        return Api._derived_target(src, "reconocido", ".mxl")

    @staticmethod
    def _derived_target(src: Path, tag: str, ext: str) -> Path:
        """«obra.pdf» → «obra (reconocido).mxl» al lado (o «(reconocido 2)»…); si la carpeta no se
        puede escribir, en ~/Partituras."""
        folder = src.parent if os.access(src.parent, os.W_OK) else Path.home() / "Partituras"
        folder.mkdir(parents=True, exist_ok=True)
        target, n = folder / f"{src.stem} ({tag}){ext}", 2
        while target.exists() or target.with_suffix(".mid").exists():
            target, n = folder / f"{src.stem} ({tag} {n}){ext}", n + 1
        return target

    def omr_progress(self) -> dict:
        return {k: v for k, v in self._omr.items()}

    def omr_cancel(self) -> dict:
        self._omr_cancel.set()
        return {"cancelling": True}

    def omr_ack(self) -> dict:
        """La interfaz ya mostró el resultado: vuelve a reposo."""
        if self._omr.get("state") != "running":
            self._omr = {"state": "idle"}
        return {"ok": True}

    # --- transcripción de audio -----------------------------------------
    def audio_dialog(self) -> dict:
        audio = ";".join(f"*{e}" for e in tr.AUDIO_EXT)
        res = self._window.create_file_dialog(_OPEN, file_types=(f"Audio ({audio})", "Todos (*.*)"))
        if not res:
            return {"cancelled": True}
        return self.audio_info(res[0])

    def audio_info(self, path: str) -> dict:
        p = Path(path)
        if not tr.available():
            return {"error": "La transcripción de audio no está instalada en esta copia de la app"}
        try:
            import soundfile as sf
            info = sf.info(str(p))
        except Exception as e:  # noqa: BLE001
            return {"error": f"No se puede leer «{p.name}» como audio: {e}"}
        return {"audio": True, "path": str(p), "file": p.name, "name": p.stem,
                "duration": round(info.duration, 1), "sampleRate": info.samplerate, "channels": info.channels,
                "instruments": [{"key": i.key, "label": i.label} for i in tr.INSTRUMENTS.values()],
                "ensembles": [{"key": k, "label": v[0]} for k, v in ENSEMBLES.items()],
                "running": self._tr.get("state") == "running"}

    def open_url(self, url: str) -> dict:
        """Abre una página en el navegador (solo https: lo usa la guía de transcripción)."""
        import webbrowser
        url = str(url or "")
        if not url.startswith("https://") or any(c in url for c in " \n\r\t\"'<>"):
            return {"ok": False}
        try:
            return {"ok": bool(webbrowser.open(url))}
        except Exception:  # noqa: BLE001
            return {"ok": False}

    def copy_text(self, text: str) -> dict:
        """Copia al portapapeles del sistema (el del motor web no siempre está permitido)."""
        import shutil
        import subprocess
        text = str(text or "")[:2000]
        if os.name == "nt":
            cmds = [(["clip"], text.encode("utf-16-le"))]
        else:
            cmds = [(["wl-copy"], text.encode()), (["xclip", "-selection", "clipboard"], text.encode()),
                    (["xsel", "--clipboard", "--input"], text.encode())]
        for cmd, data in cmds:
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, input=data, timeout=5, check=True,
                                   creationflags=0x08000000 if os.name == "nt" else 0)
                    return {"ok": True}
                except Exception:  # noqa: BLE001
                    continue
        return {"ok": False}

    def hq_status(self) -> dict:
        """¿Está listo el motor de alta calidad (MuScriptor)? Qué falta, si falta algo."""
        from .core import muscriptor as ms
        return ms.status()

    def lineup_check(self, text: str) -> dict:
        """Lo que la app entiende de la plantilla escrita (para mostrarlo mientras se escribe)."""
        from .core import lineup as lu
        try:
            seats = lu.parse(str(text or "")[:500])
        except ValueError as e:
            return {"error": str(e)}
        return {"seats": [(f"{st.count} × " if st.count > 1 else "") + st.name for st in seats]}

    def transcribe_start(self, path: str, options: dict) -> dict:
        if self._tr.get("state") == "running":
            return {"error": "Ya hay una transcripción en marcha"}
        src = Path(path)
        try:
            tempo = float(options.get("tempo") or 0) or None
            ens = str(options.get("ensemble", "auto"))
            if ens not in ENSEMBLES:
                raise ValueError(ens)
            lineup = str(options.get("lineup", "") or "")[:500]
            if lineup.strip():
                from .core import lineup as lu
                lu.parse(lineup)
            engine = str(options.get("engine", "estandar"))
            hq_model = str(options.get("hqModel", "medium"))
            if engine not in ("estandar", "muscriptor") or hq_model not in ("small", "medium", "large"):
                raise ValueError(f"{engine}/{hq_model}")
            opts = tr.Options(instrument=str(options.get("instrument", "todos")), ensemble=ens, lineup=lineup,
                              engine=engine, hq_model=hq_model,
                              time_signature=str(options.get("timeSignature", "auto")),
                              tempo=tempo if tempo and 30 <= tempo <= 300 else None,
                              sensitivity=float(options.get("sensitivity", 0.5)),
                              grid=int(options.get("grid", 4)), title=src.stem)
            if opts.time_signature not in tr.TIME_SIGNATURES:
                raise ValueError(opts.time_signature)
        except (TypeError, ValueError) as e:
            return {"error": f"Opciones no válidas: {e}"}
        self._tr_cancel.clear()
        self._tr = {"state": "running", "msg": "Empezando…", "frac": 0.0, "src": str(src)}

        def progress(msg, frac):
            self._tr.update(msg=msg, frac=round(frac, 3))

        def work():
            try:
                res = tr.transcribe(src, opts, progress, self._tr_cancel)
                mxl = self._derived_target(src, "transcrito", ".mxl")
                mxl.write_bytes(to_mxl(res.musicxml))
                mid = mxl.with_suffix(".mid")
                mid.write_bytes(res.midi)
                self._tr = {"state": "done", "result": str(mxl), "midi": str(mid), "src": str(src),
                            "notes": res.notes, "tempo": res.tempo, "key": res.key, "polyphony": res.polyphony,
                            "instrument": res.instrument, "warnings": res.warnings, "frac": 1.0,
                            "parts": res.parts, "drumsOnly": res.instrument == tr.INSTRUMENTS["bateria"].label}
            except tr.TranscribeError as e:
                self._tr = {"state": "cancelled" if str(e) == "Cancelado" else "error", "src": str(src),
                            "error": str(e)}
            except Exception as e:  # noqa: BLE001 — se muestra al usuario
                log.exception("transcripción")
                self._tr = {"state": "error", "src": str(src), "error": str(e)}
        threading.Thread(target=work, daemon=True, name="transcribe").start()
        return {"started": True}

    def transcribe_progress(self) -> dict:
        return dict(self._tr)

    def transcribe_cancel(self) -> dict:
        self._tr_cancel.set()
        return {"cancelling": True}

    def transcribe_ack(self) -> dict:
        if self._tr.get("state") != "running":
            self._tr = {"state": "idle"}
        return {"ok": True}

    # --- recientes -----------------------------------------------------
    def _refresh_thumb(self) -> None:
        doc, r, path = self._doc, self._renderer, self._path
        if not doc or not path or self._new:
            return

        def work():
            try:
                thumbs.make(path, doc, r)
            except Exception:  # noqa: BLE001 — una miniatura que falla no debe molestar
                log.debug("miniatura", exc_info=True)
        threading.Thread(target=work, daemon=True, name="thumb").start()

    def recent_list(self) -> list[dict]:
        items = recent.list_items()
        for e in items:
            e["thumb"] = thumbs.cached(e["path"]) if e["exists"] else None
        return items

    def recent_remove(self, path: str) -> list[dict]:
        recent.remove(path)
        return self.recent_list()

    def recent_pin(self, path: str, pinned: bool) -> list[dict]:
        recent.set_pinned(path, pinned)
        return self.recent_list()

    def recent_clear(self) -> list[dict]:
        recent.clear(keep_pinned=True)
        return self.recent_list()

    def open_folder(self, path: str) -> dict:
        """Abre la carpeta del archivo en el gestor de archivos del sistema."""
        from .core.sysdirs import show_in_file_manager
        folder = Path(path).parent
        if not folder.exists():
            return {"error": f"La carpeta ya no existe: {folder}"}
        show_in_file_manager(Path(path))
        return {"ok": True}

    # --- exportar ------------------------------------------------------
    def export_dialog(self, fmt: str) -> dict:
        if not self._doc:
            return {"error": "No hay ninguna partitura abierta"}
        ext, label, losses = OUTPUT[fmt]
        suffix = ".sibelius" if fmt == "sibelius" else (".anotado" if fmt == "pdf" and ann.has_any(self._notes) else "")
        res = self._window.create_file_dialog(
            _SAVE, directory=str(self._path.parent), save_filename=f"{self._doc.name}{suffix}{ext}")
        if not res:
            return {"cancelled": True}
        target = res if isinstance(res, str) else res[0]
        try:
            out = export(self._doc, fmt, target, self._renderer, self._notes)
        except Exception as e:  # noqa: BLE001 — se muestra al usuario
            log.exception("export")
            return {"error": f"{label}: {e}"}
        return {"path": str(out), "label": label, "losses": losses}

    # --- particellas: cada parte en su PDF ------------------------------
    def parts_for_export(self) -> dict:
        """Partes de la obra abierta para el diálogo de particellas."""
        from .core import particellas
        if not isinstance(self._doc, Score):
            return {"error": "Las particellas salen de una partitura con notas (no de un PDF o una imagen)"}
        with self._doc.lock:
            names = particellas.part_names(self._doc.tree())
        return {"parts": names, "folder": str(self._path.parent), "name": self._doc.name}

    def choose_folder(self, start: str = "") -> dict:
        res = self._window.create_file_dialog(_FOLDER, directory=start or str(self._path.parent))
        if not res:
            return {"cancelled": True}
        return {"path": res if isinstance(res, str) else res[0]}

    def export_part(self, index: int, folder: str) -> dict:
        """Escribe la particella de una parte («<obra> - <parte>.pdf») en la carpeta."""
        from .core import particellas
        if not isinstance(self._doc, Score):
            return {"error": "No hay ninguna partitura con notas abierta"}
        if not Path(folder).is_dir():
            return {"error": f"La carpeta no existe: {folder}"}
        try:
            with self._doc.lock:
                out = particellas.export_part(self._doc, int(index), folder)
        except Exception as e:  # noqa: BLE001 — se muestra al usuario
            log.exception("particella")
            return {"error": str(e)}
        return {"path": str(out)}


BACKGROUND = ("thumb", "omr")   # hilos de trabajo con código nativo (cairo, onnxruntime)


def wait_background(timeout: float = 5.0) -> None:
    """Espera a los hilos de trabajo antes de que Python se apague: si el intérprete se cierra mientras
    cairo u onnxruntime están a medias, el proceso puede abortar con memoria corrupta."""
    import time
    end = time.monotonic() + timeout
    for t in threading.enumerate():
        if t.name in BACKGROUND and t.is_alive():
            t.join(max(0.0, end - time.monotonic()))


class _QuietHandler(SimpleHTTPRequestHandler):
    """Sirve solo la carpeta de la interfaz. Sin listados de directorio ni registros en consola."""
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".woff2": "font/woff2", ".sf3": "application/octet-stream"}

    def list_directory(self, path):  # noqa: D401
        self.send_error(404)

    def log_message(self, *args):
        pass


def _serve_ui() -> str:
    """Servidor HTTP local (127.0.0.1, puerto aleatorio). Hace falta porque el audio (AudioWorklet)
    y los módulos JS no se pueden cargar desde file:// por seguridad del motor web."""
    ui_dir = str(resources.files("partituras") / "ui")
    handler = functools.partial(_QuietHandler, directory=ui_dir)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="ui-http").start()
    return f"http://127.0.0.1:{server.server_address[1]}/index.html"


SELFTEST_JS = r"""
window.__selftest = "";
(async () => {
  const r = { motorWeb: (await app.api.info()).engine };
  try { r.audio = await audio.init(); } catch (e) { r.audio = "error: " + e; }
  r.audioWorklet = typeof AudioWorkletNode !== "undefined";
  try { await document.fonts.load('16px "Jakarta"'); } catch (e) {}
  r.fuente = document.fonts.check('16px "Jakarta"');
  const o = await app.api.omr_status(); r.reconocedor = o.available ? (o.ready ? "listo" : "instalado (modelos sin descargar)") : "no instalado";
  window.__selftest = JSON.stringify(r);
})();
"ok";
"""


def run(initial: str | None = None, debug: bool = False, selftest: bool = False) -> None:
    # Qt aplica el locale del sistema (es_ES → coma decimal) a todo el proceso; las librerías C
    # que escriben números (Verovio) deben ver "C". Se fija antes de que Qt arranque.
    os.environ["LC_NUMERIC"] = "C"
    api = Api()
    prefs = settings.load()
    render_mod.CONDENSE = prefs["condense"]
    shown, query = settings.startup(prefs, system_dark)
    see_through = sys.platform.startswith("linux")   # en Windows, una ventana así es más lenta y no desenfoca
    if see_through:
        query += "&transparente"
    window = webview.create_window("UMT - Clave", url=f"{_serve_ui()}?{query}", js_api=api, transparent=see_through,
                                   width=1280, height=900, min_size=(760, 520),
                                   background_color=settings.BACKGROUND[shown])
    api.bind(window)
    window.events.closing += api.on_closing
    if see_through:
        window.events.before_show += _fix_tooltips

    def on_ready():
        if selftest:
            def check():
                import json
                import time
                time.sleep(1.5)
                try:
                    window.evaluate_js(SELFTEST_JS)
                    raw = ""
                    for _ in range(120):  # hasta 30 s (cargar el SoundFont la primera vez)
                        raw = window.evaluate_js("window.__selftest || ''")
                        if raw:
                            break
                        time.sleep(0.25)
                    res = json.loads(raw) if raw else {"audio": "sin respuesta"}
                    ok = res.get("audio") == "soundfont"
                    line = ("✅" if ok else "⚠️ ") + " Diagnóstico: " + ", ".join(f"{k}={v}" for k, v in res.items())
                    print(line, flush=True)
                    if os.environ.get("PARTITURAS_SELFTEST_FILE"):   # el .exe de Windows no tiene consola
                        Path(os.environ["PARTITURAS_SELFTEST_FILE"]).write_text(line, encoding="utf-8")
                finally:
                    api._quit_ok = True   # el diagnóstico cierra sin pasar por «¿guardar cambios?»
                    window.destroy()
            threading.Thread(target=check, daemon=True).start()
            return
        _enable_drop(window)
        if initial:
            window.evaluate_js(f"app.openPath({str(Path(initial).resolve())!r})")

    window.events.loaded += on_ready
    # PARTITURAS_GUI=gtk permite forzar WebKitGTK si Qt da problemas en tu escritorio
    webview.start(gui=_pick_gui(), debug=debug)
    _finish()


def _finish() -> None:
    """La ventana se ha cerrado: se termina el proceso aquí. pywebview responde a cada llamada de la interfaz desde
    un hilo normal (no de fondo) que espera, sin límite, a que la página recoja el resultado; la llamada que cierra la
    ventana («Salir») nunca lo recibe, y Python esperaría a ese hilo para siempre: el proceso se quedaba vivo, sin
    ventana. Antes de salir, los trabajos de fondo (miniaturas, reconocimiento) acaban como siempre."""
    wait_background()
    logging.shutdown()
    for f in (sys.stdout, sys.stderr):
        try:
            f.flush()
        except (AttributeError, OSError, ValueError):   # sin consola (el .exe de Windows)
            pass
    if sys.platform == "win32":
        # En Windows, os._exit pasa por la descarga de cada DLL y la de Qt WebEngine falla ahí: el proceso acababa con el
        # código 0xE0464645 (lo vio la prueba del instalador de la 1.2.0). TerminateProcess termina sin esa descarga.
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k32.TerminateProcess(k32.GetCurrentProcess(), 0)
    os._exit(0)


def _pick_gui() -> str:
    """Motor de la ventana. Qt por defecto; en Windows, si Qt no carga en ese equipo (DLL bloqueada por
    un antivirus, Windows antiguo, runtime de otro programa…), se usa Edge WebView2, que viene con
    Windows 10/11. El error real de Qt queda en el log. PARTITURAS_GUI fuerza uno (qt, gtk, edgechromium)."""
    forced = os.environ.get("PARTITURAS_GUI")
    if forced:
        return forced
    if sys.platform != "win32":
        return "qt"
    try:
        import webview.platforms.qt  # noqa: F401
        return "qt"
    except Exception:  # noqa: BLE001 — cualquier fallo de Qt → plan B
        import traceback
        print("⚠️ Qt no se pudo cargar; se usa Edge WebView2. Causa:", file=sys.stderr)
        traceback.print_exc()
        return "edgechromium"


def _fix_tooltips(window) -> None:
    """Con la ventana translúcida, pywebview pone «background: transparent» a la vista web sin selector, y Qt aplica la
    hoja de estilo de un widget también a sus tooltips: salían como un recuadro negro sin texto (lo vio Daniel). Se
    deja la transparencia en los widgets y los tooltips llevan su fondo. Corre en el hilo de Qt (before_show)."""
    try:
        view = getattr(window.native, "webview", None)
        if view is not None:
            view.setStyleSheet("QWidget { background: transparent; } "
                               "QToolTip { background: #FFFFFF; color: #2A1A0C; border: 1px solid #947A52; padding: 4px 7px; }")
    except Exception:  # noqa: BLE001 — solo estético
        log.debug("no se pudo arreglar el estilo de los tooltips", exc_info=True)


def _enable_drop(window) -> None:
    """Arrastrar y soltar archivos sobre la ventana (pywebview ≥5 expone la ruta real)."""
    try:
        def on_drop(e):
            files = e.get("dataTransfer", {}).get("files", [])
            if files and files[0].get("pywebviewFullPath"):
                window.evaluate_js(f"app.openPath({files[0]['pywebviewFullPath']!r})")
        window.dom.document.events.drop += webview.dom.DOMEventHandler(on_drop, True, True)
    except Exception:  # noqa: BLE001 — el DnD es opcional
        log.debug("drag&drop no disponible", exc_info=True)

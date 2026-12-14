"""Reconocimiento óptico de partituras (OMR) integrado: PDF / imagen → MusicXML.

Motor: homr (AGPL-3.0, redes neuronales ONNX, solo CPU). Elegido tras medirlo frente a oemer con música
aleatoria grabada con Verovio y LilyPond, limpia y «escaneada» (ver docs/omr-benchmark.md).

Los modelos (~85 MB) se descargan la primera vez a ~/.cache/partituras/omr/ (homr los guarda por defecto
dentro de su propia carpeta, que en el AppImage es de solo lectura: aquí se redirigen).
"""
from __future__ import annotations

import io
import logging
import math
import os
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger("partituras")
BASE_URL = "https://github.com/liebharc/homr/releases/download/onnx_checkpoints/"
DPI = 300                      # resolución a la que se rasteriza cada página de un PDF
Progress = Callable[[str, float], None]   # (mensaje, fracción 0-1)


class OmrError(RuntimeError):
    pass


class Cancelled(OmrError):
    pass


def available() -> bool:
    """¿Está instalado el motor? (es una dependencia opcional: extra «omr»)."""
    try:
        import homr  # noqa: F401
        import onnxruntime  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 — cualquier fallo de importación = no disponible
        return False


def model_dir() -> Path:
    from importlib.metadata import version
    if os.environ.get("PARTITURAS_OMR_MODELS"):   # para tests y empaquetados con modelos incluidos
        return Path(os.environ["PARTITURAS_OMR_MODELS"])
    from .sysdirs import cache_dir
    return cache_dir() / "omr" / f"homr-{version('homr')}"


def _model_paths() -> list[Path]:
    """Modelos para CPU que necesita homr, ya redirigidos a la caché."""
    from homr.segmentation import config as segcfg
    d = model_dir()
    names = [os.path.basename(segcfg.segnet_path_onnx)]
    probe = _original_filepaths()
    names += [os.path.basename(probe["encoder_path"]), os.path.basename(probe["decoder_path"])]
    return [d / n for n in names]


def _original_filepaths() -> dict:
    from homr.transformer.configs import FilePaths
    init = getattr(FilePaths, "_partituras_original_init", FilePaths.__init__)
    obj = FilePaths.__new__(FilePaths)
    init(obj)
    return vars(obj)


_patched = False
_patch_lock = threading.Lock()


def _patch_paths() -> None:
    """Redirige las rutas de los modelos de homr a la caché del usuario (idempotente)."""
    global _patched
    with _patch_lock:
        if _patched:
            return
        import homr.main as hmain
        from homr.segmentation import config as segcfg
        from homr.segmentation import inference_segnet as seginf
        from homr.transformer.configs import FilePaths
        d = str(model_dir())
        for mod in (segcfg, seginf, hmain):
            for attr in ("segnet_path_onnx", "segnet_path_onnx_fp16"):
                if hasattr(mod, attr):
                    setattr(mod, attr, os.path.join(d, os.path.basename(getattr(mod, attr))))
        original = FilePaths.__init__

        def patched_init(self):
            original(self)
            for attr in ("encoder_path", "decoder_path", "encoder_path_fp16", "decoder_path_fp16"):
                if hasattr(self, attr):
                    setattr(self, attr, os.path.join(d, os.path.basename(getattr(self, attr))))
        FilePaths._partituras_original_init = original
        FilePaths.__init__ = patched_init
        _patched = True


def release() -> None:
    """Libera las sesiones de onnxruntime que homr guarda en variables globales.
    Se llama al terminar cada reconocimiento: devuelve la RAM de los modelos (cientos de MB) y evita que
    Python las destruya en su apagado después de onnxruntime, lo que abortaba el proceso de vez en cuando
    («corrupted double-linked list» en la recolección final)."""
    import gc
    import sys
    for mod, attr in (("homr.segmentation.inference_segnet", "_segnet_inference"),
                      ("homr.staff_parsing_tromr", "inference")):
        m = sys.modules.get(mod)
        if m is not None and getattr(m, attr, None) is not None:
            setattr(m, attr, None)
    from . import omr_time
    omr_time.release()
    gc.collect()


def models_ready() -> bool:
    return available() and all(p.exists() for p in _model_paths())


RETRY_WAITS = (2, 6, 15)       # segundos: GitHub devuelve de vez en cuando un 500 o corta la conexión


def _open_url(url: str, cancel: threading.Event | None = None):
    """urlopen con reintentos ante fallos pasajeros (errores 5xx, 429 y de red); un 404 falla a la primera."""
    for wait in (*RETRY_WAITS, None):
        try:
            return urllib.request.urlopen(url, timeout=60)
        except OSError as e:
            code = getattr(e, "code", None)
            if wait is None or (code is not None and code < 500 and code != 429):
                raise
            log.warning("Descarga de %s: %s; se reintenta en %s s", url, e, wait)
            if cancel is not None:
                if cancel.wait(wait):
                    raise Cancelled("Descarga cancelada") from e
            else:
                time.sleep(wait)
    raise AssertionError("inalcanzable")


def download_models(progress: Progress | None = None, cancel: threading.Event | None = None) -> None:
    """Descarga los modelos que falten (zip por modelo, desde las releases de homr en GitHub)."""
    d = model_dir()
    d.mkdir(parents=True, exist_ok=True)
    missing = [p for p in _model_paths() if not p.exists()]
    for i, target in enumerate(missing):
        url = BASE_URL + target.stem + ".zip"
        tmp = d / (target.stem + ".zip.part")
        try:
            with _open_url(url, cancel) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while chunk := r.read(1 << 16):
                    if cancel is not None and cancel.is_set():
                        raise Cancelled("Descarga cancelada")
                    f.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        frac = (i + done / total) / len(missing)
                        progress(f"Descargando el reconocedor ({done >> 20} de {total >> 20} MB, "
                                 f"modelo {i + 1} de {len(missing)})", frac)
            with zipfile.ZipFile(tmp) as z:
                member = next((m for m in z.namelist() if m.endswith(".onnx")), None)
                if member is None:
                    raise OmrError(f"El paquete {url} no contiene un modelo .onnx")
                with z.open(member) as src, open(target.with_suffix(".tmp"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
            target.with_suffix(".tmp").replace(target)
        except Cancelled:
            raise
        except (OSError, zipfile.BadZipFile) as e:
            raise OmrError(f"No se pudo descargar el reconocedor: {e}. Comprueba la conexión a Internet.") from e
        finally:
            tmp.unlink(missing_ok=True)


@dataclass
class OmrResult:
    musicxml: str
    pages: int
    staves: int = 0
    warnings: list[str] = field(default_factory=list)


def _page_images(src: Path, workdir: Path) -> list[Path]:
    """PDF → una PNG por página a 300 ppp. Una imagen se usa tal cual (convertida a PNG)."""
    from PIL import Image
    if src.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        from .pagedoc import pdfium_lock
        out = []
        with pdfium_lock():   # PDFium no admite hilos simultáneos (ver core/pagedoc.py)
            pdf = pdfium.PdfDocument(str(src))
            try:
                for i in range(len(pdf)):
                    page = pdf[i]
                    bitmap = page.render(scale=DPI / 72)
                    img = bitmap.to_pil().convert("L")
                    bitmap.close()
                    page.close()
                    p = workdir / f"pagina_{i + 1:03d}.png"
                    img.save(p)
                    out.append(p)
            finally:
                pdf.close()
        return out
    img = Image.open(src)
    img.load()
    p = workdir / "pagina_001.png"
    img.convert("L").save(p)
    return [p]


def _set_title(root, title: str) -> None:
    import xml.etree.ElementTree as ET
    work = root.find("work")
    if work is None:
        work = ET.Element("work")
        root.insert(0, work)
    wt = work.find("work-title")
    if wt is None:
        wt = ET.SubElement(work, "work-title")
    if not (wt.text or "").strip():
        wt.text = title


def _mark_new_page(path: str) -> None:
    import xml.etree.ElementTree as ET
    tree = ET.parse(path)
    m = tree.getroot().find("part/measure")
    if m is None:
        return
    pr = m.find("print")
    if pr is None:
        pr = ET.Element("print")
        m.insert(0, pr)
    pr.attrib.pop("new-system", None)
    pr.set("new-page", "yes")
    tree.write(path, encoding="unicode", xml_declaration=True)


def recognize(src: str | Path, progress: Progress | None = None,
              cancel: threading.Event | None = None) -> OmrResult:
    """Reconoce todas las páginas y devuelve un único MusicXML. Bloquea: llamar desde un hilo."""
    vec = _vector(Path(src), progress)
    if vec is not None:
        return vec
    if not available():
        raise OmrError("El reconocimiento de notas no está instalado (paquete «homr»)")
    _patch_paths()
    from . import omr_time
    omr_time.patch()
    report = progress or (lambda *_: None)
    need_download = not models_ready()
    if need_download:
        download_models(lambda m, f: report(m, f * 0.3), cancel)
    from homr.main import ProcessingConfig, process_image
    from homr.music_xml_generator import XmlGeneratorArguments
    from homr.relieur import process_concat

    config = ProcessingConfig(enable_debug=False, enable_cache=False, write_staff_positions=False,
                              read_staff_positions=False, selected_staff=-1, transformer_use_gpu=False,
                              segnet_use_gpu=False, coreml_encoder=False,
                              # El título por OCR necesita otro modelo y una inicialización que solo hace
                              # la línea de comandos de homr; se usa el nombre del archivo en su lugar.
                              title_detection=False)
    base = 0.3 if need_download else 0.0   # la descarga ocupa el primer 30 % de la barra
    try:
        return _recognize_pages(src, report, cancel, base, config, process_image, XmlGeneratorArguments,
                                process_concat)
    finally:
        release()


def _vector(src: Path, progress: Progress | None) -> OmrResult | None:
    """PDF exportado de un editor (MuseScore, Dorico…) con fuente musical: lectura exacta, sin OMR."""
    if src.suffix.lower() != ".pdf":
        return None
    report = progress or (lambda *_: None)
    report("Leyendo los símbolos del PDF…", 0.0)
    from .pdf_vector import read
    res = read(src)
    if res is None:
        return None
    import xml.etree.ElementTree as ET
    root = ET.fromstring(res.musicxml)
    from .omr_fix import Labels, apply_labels, pdf_labels
    try:
        labels = pdf_labels(src)
    except Exception:  # noqa: BLE001
        labels = Labels()
    apply_labels(root, labels, src.stem)
    warnings = list(res.warnings)
    bad = round((1 - res.ok_ratio) * res.measures)
    warnings.insert(0, "Lectura exacta del PDF (partitura exportada de un editor)")
    if bad:
        warnings.append(f"{bad} compás/compases no suman lo que indica el compás: revísalos")
    buf = io.StringIO()
    ET.ElementTree(root).write(buf, encoding="unicode", xml_declaration=True)
    report("Terminado", 1.0)
    return OmrResult(buf.getvalue(), res.pages, warnings=warnings)


def _recognize_pages(src, report, cancel, base, config, process_image, XmlGeneratorArguments,
                     process_concat) -> OmrResult:
    with tempfile.TemporaryDirectory(prefix="partituras-omr-") as tmp:
        work = Path(tmp)
        report("Preparando las páginas…", base)
        images = _page_images(Path(src), work)
        xmls, warnings = [], []
        for i, img in enumerate(images):
            if cancel is not None and cancel.is_set():
                raise Cancelled("Reconocimiento cancelado")
            msg = f"Reconociendo la página {i + 1} de {len(images)}…"
            start, span = base + (1 - base) * i / len(images), (1 - base) / len(images)
            report(msg, start)
            # homr no informa del avance dentro de una página: estimación suave (~15 s/página en CPU)
            # que se acerca al final del tramo sin llegar nunca, para que la barra no parezca colgada.
            done = threading.Event()

            def tick(t0=time.monotonic(), msg=msg, start=start, span=span, done=done):
                while not done.wait(0.5):
                    report(msg, start + span * 0.92 * (1 - math.exp(-(time.monotonic() - t0) / 9)))
            threading.Thread(target=tick, daemon=True).start()
            try:
                xmls.append(process_image(str(img), config, XmlGeneratorArguments()))
            except Exception as e:  # noqa: BLE001 — una página ilegible no debe tumbar el resto
                log.warning("OMR página %s", i + 1, exc_info=True)
                warnings.append(f"Página {i + 1}: no se pudo reconocer ({e})")
            finally:
                done.set()
        if not xmls:
            raise OmrError("No se reconoció ninguna página. ¿Es una partitura impresa y nítida?")
        report("Uniendo las páginas…", 0.98)
        import xml.etree.ElementTree as ET
        for k, x in enumerate(xmls[1:], start=1):   # salto de página donde lo tiene el original
            _mark_new_page(x)
        if len(xmls) == 1:
            root = ET.parse(xmls[0]).getroot()
        else:
            root, _, _ = process_concat(xmls)
            root = root.getroot() if hasattr(root, "getroot") else root
        from .omr_fix import postprocess
        warnings += postprocess(root, Path(src)).warnings
        buf = io.StringIO()
        ET.ElementTree(root).write(buf, encoding="unicode", xml_declaration=True)
        text = buf.getvalue()
    report("Terminado", 1.0)
    return OmrResult(text, len(images), warnings=warnings)

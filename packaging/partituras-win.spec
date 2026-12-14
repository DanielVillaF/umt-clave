# PyInstaller spec para WINDOWS → carpeta autocontenida build/dist/Partituras/ (luego, instalador NSIS)
# Se ejecuta con el Python de Windows (en Windows o en Wine): ver packaging/build-windows.sh
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent

datas = []
datas += collect_data_files("verovio")
datas += [(str(ROOT / "src" / "partituras" / "ui"), "partituras/ui")]   # interfaz HTML, fuentes, sonidos
datas += [(str(ROOT / "src" / "partituras" / "models"), "partituras/models")]   # transcripción de audio
datas += collect_data_files("soundfile") + collect_data_files("_soundfile_data")   # libsndfile.dll
datas += collect_data_files("homr", excludes=["**/*.onnx"])   # los modelos se descargan la 1.ª vez
datas += collect_data_files("rapidocr")
datas += collect_data_files("pythonnet") + collect_data_files("clr_loader")   # Python.Runtime.dll, ClrLoader.dll
datas += collect_data_files("webview")   # Microsoft.Web.WebView2.*.dll para el plan B

# cairo (para generar PDF) no existe en Windows: se lleva dentro, en la carpeta «cairo»,
# con fontconfig y su configuración (lee las fuentes de C:\Windows\Fonts).
CAIRO_DIR = Path(os.environ.get("PARTITURAS_CAIRO_DIR") or Path(sys.prefix) / "Library" / "bin")
CAIRO_DLLS = ["cairo.dll", "charset.dll", "fontconfig-1.dll", "freetype.dll", "iconv.dll", "intl-8.dll",
              "libexpat.dll", "libpng16.dll", "pixman-1-0.dll", "zlib.dll"]
binaries = [(str(CAIRO_DIR / d), "cairo") for d in CAIRO_DLLS]
FC_CONF = CAIRO_DIR.parent / "etc" / "fonts"
if FC_CONF.exists():
    datas += [(str(FC_CONF / "fonts.conf"), "cairo/etc/fonts")]
    datas += [(str(p), "cairo/etc/fonts/conf.d") for p in (FC_CONF / "conf.d").glob("*.conf")]

# Paquetes «delvewheel» (verovio…) traen sus DLL en <paquete>.libs junto a site-packages
import site
for sp in site.getsitepackages():
    for libs in Path(sp).glob("*.libs"):
        if libs.name.lower() in ("verovio.libs",):
            binaries += [(str(d), libs.name) for d in libs.glob("*.dll")]

# Runtime de Visual C++ (Microsoft, redistribuible): se incluye para no depender de que esté instalado.
# (Al construir con Wine, PyInstaller descarta las copias «falsas» de Wine; estas son las reales.)
VC_DIR = Path(sys.prefix)
binaries += [(str(VC_DIR / d), ".") for d in ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll",
                                              "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll"]
             if (VC_DIR / d).exists()]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=["webview.platforms.qt", "qtpy", *collect_submodules("homr"),
                   # plan B si Qt no carga en el equipo: Edge WebView2 (viene con Windows 10/11) vía pythonnet
                   "webview.platforms.winforms", "webview.platforms.edgechromium", "clr", "clr_loader",
                   "pythonnet", *collect_submodules("clr_loader")],
    excludes=[
        "music21.corpus._metadataCache", "matplotlib", "tkinter", "IPython", "PyQt5", "PyQt6",
        "webview.platforms.mshtml", "webview.platforms.cef",
        "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtMultimedia",
        "PySide6.QtQuick3D", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest",
        "pytest", "_pytest",
    ],
    noarchive=False,
)
# Recorte de Qt: QML (no se usa) y traducciones que no sean español/inglés (~80 MB menos)
def _keep(dest: str) -> bool:
    d = dest.replace("\\", "/")
    if "PySide6/qml/" in d:
        return False
    if "PySide6/translations/" in d:
        name = d.rsplit("/", 1)[-1]
        return name.endswith(("_es.qm", "_en.qm")) or "qtwebengine_locales" in d and \
            name in ("es.pak", "en-US.pak", "en-GB.pak")
    return True


a.datas = [x for x in a.datas if _keep(x[0])]
a.binaries = [x for x in a.binaries if _keep(x[0])]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Partituras",
          console=False, upx=False, icon=str(ROOT / "packaging" / "partituras.ico"),
          version=str(ROOT / "build" / "version-info.txt"))
# Versión de consola para la línea de órdenes:  partituras-cli convert obra.mxl obra.pdf
exe_cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="partituras-cli",
              console=True, upx=False, icon=str(ROOT / "packaging" / "partituras.ico"),
              version=str(ROOT / "build" / "version-info.txt"))
coll = COLLECT(exe, exe_cli, a.binaries, a.datas, upx=False, name="Partituras")

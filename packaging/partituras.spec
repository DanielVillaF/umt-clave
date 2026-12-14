# PyInstaller spec → carpeta autocontenida dist/partituras/ (luego se envuelve en AppImage)
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent

datas = []
datas += collect_data_files("verovio")                      # fuentes SMuFL (Bravura, Leipzig…) + Times
datas += collect_data_files("partituras", includes=["ui/*", "ui/fonts/*", "ui/vendor/*", "ui/sounds/*",
                                                    "models/basic_pitch/*", "models/meter/*", "models/omr/*", "models/*.npz", "models/*.py"])
datas += collect_data_files("_soundfile_data")   # libsndfile (leer MP3, FLAC, OGG…)  # interfaz HTML
# Reconocimiento de notas: tokenizadores de homr y configuración de rapidocr (los modelos grandes se
# descargan la primera vez a ~/.cache/partituras/omr, no van dentro del AppImage)
datas += collect_data_files("homr", excludes=["**/*.onnx"])
datas += collect_data_files("rapidocr")

# Qt ≥6.5 necesita libxcb-cursor para abrir ventanas en X11; no todas las distros la traen.
# cairo (para generar PDF) se carga en marcha: PyInstaller no lo ve y hay que llevarlo a mano con lo que necesita.
LIBS = [Path("/usr/lib/x86_64-linux-gnu"), Path("/usr/lib64"), Path("/usr/lib")]
binaries = []
for name in ("libxcb-cursor.so.0", "libcairo.so.2"):
    found = next((d / name for d in LIBS if (d / name).exists()), None)
    if found is None:
        raise SystemExit(f"Falta {name} en el sistema donde se construye")
    binaries.append((str(found), "."))

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=["webview.platforms.qt", "qtpy", *collect_submodules("homr")],
    excludes=[
        "music21.corpus._metadataCache",  # el corpus de ejemplo de music21 (~100 MB) no hace falta
        "matplotlib", "tkinter", "IPython", "PyQt5", "PyQt6",
        "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtMultimedia",
        "PySide6.QtQuick3D", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="partituras",
          console=False, strip=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=True, upx=False, name="partituras")

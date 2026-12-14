"""Genera build/version-info.txt (metadatos del .exe de Windows) a partir de partituras.__version__."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
ver = re.search(r'__version__ = "([^"]+)"', (root / "src/partituras/__init__.py").read_text()).group(1)
nums = tuple(int(x) for x in (ver.split(".") + ["0"] * 4)[:4])
(root / "build").mkdir(exist_ok=True)
(root / "build/version-info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('0C0A04B0', [
      StringStruct('CompanyName', 'UMT'),
      StringStruct('FileDescription', 'UMT - Solfa: lector, visor y conversor de partituras'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', 'Partituras'),
      StringStruct('LegalCopyright', 'AGPL-3.0-or-later'),
      StringStruct('OriginalFilename', 'Partituras.exe'),
      StringStruct('ProductName', 'UMT - Solfa'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])])])
""", encoding="utf-8")
print(ver)
sys.exit(0)

#!/usr/bin/env bash
# Genera el instalador de Windows DESDE LINUX con Wine:
#   dist/UMT-Clave-<versión>-Windows-x64-Setup.exe   y   dist/UMT-Clave-<versión>-Windows-x64-portable.zip
#
# Requisitos (una vez):  wine (64 bits), nsis, y un Python de Windows con las dependencias.
#   WINPY=/ruta/al/python-de-windows   (por defecto /opt/winpy, creado con micromamba --platform win-64)
# En Windows de verdad usa packaging\build-windows.ps1 en su lugar.
set -euo pipefail
cd "$(dirname "$0")/.."
WINPY=${WINPY:-/opt/winpy}
export WINEPREFIX=${WINEPREFIX:-$HOME/.wine-partituras} WINEDEBUG=-all
export WINEDLLOVERRIDES="ucrtbase=n,b"        # Wine 9 no implementa todo ucrtbase: se usa el real
export LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONIOENCODING=utf-8
WINE=$(command -v wine64 || echo /usr/lib/wine/wine64)
VERSION=$(python3 packaging/version-info.py)

echo "🧪 Tests con el Python de Windows…"
PYTHONPATH='Z:'"$(pwd | tr / '\\')"'\src' "$WINE" "$WINPY/python.exe" -m pytest -q -m "not slow" -p no:cacheprovider 2>&1 | grep -v DXGI | cat

echo "📦 PyInstaller…"
rm -rf build/win-dist
"$WINE" "$WINPY/python.exe" -m PyInstaller --noconfirm --distpath 'build\win-dist' --workpath 'build\win-work' \
  packaging/partituras-win.spec 2>&1 | grep -E "ERROR|Build complete" | cat

echo "🗜️  Instalador NSIS…"
mkdir -p dist
makensis -V2 -DVERSION="$VERSION" packaging/partituras.nsi
(cd build/win-dist && rm -f "../../dist/UMT-Clave-$VERSION-Windows-x64-portable.zip" && \
  zip -qr -9 "../../dist/UMT-Clave-$VERSION-Windows-x64-portable.zip" Partituras)
ls -lh dist/*Windows*

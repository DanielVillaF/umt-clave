#!/usr/bin/env bash
# Genera dist/UMT-Clave-x86_64.AppImage (un único archivo ejecutable).
# Requiere: ./scripts/setup-dev.sh ejecutado antes (venv con extras gui+dev).
set -euo pipefail
cd "$(dirname "$0")/.."
VENV=${VENV:-.venv}
VERSION=$("$VENV/bin/python" -c "import partituras; print(partituras.__version__)")

echo "🧪 Tests…"
"$VENV/bin/python" -m pytest -q

echo "📦 PyInstaller…"
"$VENV/bin/pyinstaller" --noconfirm --clean --distpath build/dist --workpath build/work packaging/partituras.spec

echo "🗂️  AppDir…"
APPDIR=build/Partituras.AppDir
rm -rf "$APPDIR" && mkdir -p "$APPDIR/usr"
cp -a build/dist/partituras "$APPDIR/usr/bin"
cp packaging/partituras.desktop "$APPDIR/"
cp packaging/partituras.svg "$APPDIR/partituras.svg"
ln -s partituras.svg "$APPDIR/.DirIcon"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export LD_LIBRARY_PATH="$HERE/usr/bin/_internal:${LD_LIBRARY_PATH:-}"
# QtWebEngine no puede usar su sandbox dentro de un AppImage sin privilegios
export QTWEBENGINE_DISABLE_SANDBOX=1
exec "$HERE/usr/bin/partituras" "$@"
EOF
chmod +x "$APPDIR/AppRun"

echo "🔧 appimagetool…"
TOOL=build/appimagetool
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOL"
fi
mkdir -p dist
ARCH=x86_64 "$TOOL" --appimage-extract-and-run "$APPDIR" "dist/UMT-Clave-$VERSION-x86_64.AppImage"
ls -lh dist/*.AppImage
echo "✅ Listo: dist/UMT-Clave-$VERSION-x86_64.AppImage"

#!/usr/bin/env bash
# Usa el AppImage recién hecho como lo haría una persona: convertir, reconocer, transcribir y abrir la ventana.
# Uso: packaging/test-appimage.sh [archivo.AppImage]
set -euo pipefail
cd "$(dirname "$0")/.."
APP=$(readlink -f "${1:-$(ls dist/*.AppImage | head -1)}")
OUT=build/prueba-linux; rm -rf "$OUT"; mkdir -p "$OUT"; OUT=$(readlink -f "$OUT")
PY=${VENV:-.venv}/bin/python
"$PY" packaging/test-tone.py "$OUT/prueba.wav"
# Ajustes y cachés aparte: ni se tocan los del equipo ni se aprovechan sus modelos ya descargados
export XDG_CONFIG_HOME="$OUT/config" XDG_CACHE_HOME="$OUT/cache"
# En un CI no hay FUSE: el propio AppImage sabe extraerse
export APPIMAGE_EXTRACT_AND_RUN=1
# AppImageLauncher (si está instalado) movería el archivo a ~/Applications y lo añadiría al menú
export APPIMAGELAUNCHER_DISABLE=1
paso() { echo "== $1"; shift; timeout "$1" "${@:2}"; }
paso "MusicXML a PDF" 180 "$APP" convert tests/data/bach.mxl "$OUT/bach.pdf"
[ "$(stat -c %s "$OUT/bach.pdf")" -gt 10000 ] || { echo "El PDF sale vacío"; exit 1; }
paso "PDF a MusicXML" 900 "$APP" convert "$OUT/bach.pdf" "$OUT/bach-desde-pdf.musicxml"
paso "Audio a MusicXML" 300 "$APP" convert "$OUT/prueba.wav" "$OUT/prueba.musicxml"
grep -q "<note" "$OUT/bach-desde-pdf.musicxml" && grep -q "<note" "$OUT/prueba.musicxml" || { echo "Salida sin notas"; exit 1; }
echo "== Ventana y sonido"
export PARTITURAS_SELFTEST_FILE="$OUT/diagnostico.txt"
if [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then timeout 180 xvfb-run -a "$APP" --selftest || true
else timeout 180 "$APP" --selftest || true; fi
cat "$OUT/diagnostico.txt"
grep -q "audio=soundfont" "$OUT/diagnostico.txt" || { echo "El sonido o la ventana fallan"; exit 1; }
echo "AppImage correcto"

#!/usr/bin/env bash
# Integra UMT - Clave en el escritorio (solo para tu usuario, sin sudo):
#   • entrada en el lanzador de aplicaciones con icono
#   • doble clic en .musicxml / .mxl / .abc / .mei abre la app
#   • MIDI aparece en "Abrir con…" sin quitarle el programa por defecto
# Uso:  ./scripts/install-desktop.sh            (instalar / actualizar)
#       ./scripts/install-desktop.sh --remove   (desinstalar)
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor/scalable/apps"
MIME="$DATA/mime"
DESKTOP="$APPS/partituras.desktop"

refresh() {
  update-desktop-database "$APPS" 2>/dev/null || true
  update-mime-database "$MIME" 2>/dev/null || true
  gtk-update-icon-cache -q "$DATA/icons/hicolor" 2>/dev/null || true
}

if [[ "${1:-}" == "--remove" ]]; then
  rm -f "$DESKTOP" "$ICONS/partituras.svg" "$MIME/packages/partituras.xml"
  refresh
  echo "🗑️  UMT - Clave eliminada del lanzador (el proyecto sigue en $ROOT)"
  exit 0
fi

PY="$ROOT/.venv/bin/python"
# Si falta el entorno (o está roto/incompleto), se crea e instala solo
if ! "$PY" -c "import partituras, webview, verovio" 2>/dev/null; then
  echo "📦 Preparando el entorno de la app (solo la primera vez, ~1-2 min)…"
  SYSPY=$(command -v python3 || command -v python || true)
  if [[ -z "$SYSPY" ]]; then
    echo "❌ No hay Python instalado en el sistema" >&2; exit 1
  fi
  rm -rf "$ROOT/.venv"
  if ! "$SYSPY" -m venv "$ROOT/.venv"; then
    echo "❌ No se pudo crear el entorno en $ROOT." >&2
    echo "   Si el disco es NTFS/exFAT o está montado con noexec, mueve la carpeta a tu home." >&2
    exit 1
  fi
  "$PY" -m pip install -q -U pip
  "$PY" -m pip install -q -e "$ROOT[gui,omr,audio]"
  "$PY" -c "import partituras, webview, verovio" || { echo "❌ La instalación falló" >&2; exit 1; }
  echo "✅ Entorno listo"
else
  # Entorno existente: instala lo que haya cambiado (dependencias nuevas de una versión nueva)
  echo "🔄 Comprobando dependencias…"
  "$PY" -m pip install -q -e "$ROOT[gui,omr,audio]"
fi

mkdir -p "$APPS" "$ICONS" "$MIME/packages"
cp packaging/partituras.svg "$ICONS/partituras.svg"

# Tipos MIME: muchas distros no conocen MusicXML/ABC/MEI y tratan .mxl como un ZIP cualquiera
cat > "$MIME/packages/partituras.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/vnd.recordare.musicxml+xml">
    <comment>Partitura MusicXML</comment>
    <sub-class-of type="application/xml"/>
    <glob pattern="*.musicxml" weight="80"/>
  </mime-type>
  <mime-type type="application/vnd.recordare.musicxml">
    <comment>Partitura MusicXML comprimida</comment>
    <sub-class-of type="application/zip"/>
    <glob pattern="*.mxl" weight="80"/>
  </mime-type>
  <mime-type type="text/vnd.abc">
    <comment>Partitura ABC</comment>
    <sub-class-of type="text/plain"/>
    <glob pattern="*.abc"/>
  </mime-type>
  <mime-type type="application/mei+xml">
    <comment>Partitura MEI</comment>
    <sub-class-of type="application/xml"/>
    <glob pattern="*.mei"/>
  </mime-type>
</mime-info>
EOF

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=UMT - Clave
GenericName=Lector y conversor de partituras
Comment=Abre, visualiza y convierte partituras (MusicXML, MIDI, ABC, MEI → PDF, MIDI, MusicXML)
Exec="$PY" -m partituras %f
Path=$ROOT
Icon=partituras
Terminal=false
StartupWMClass=partituras
Categories=AudioVideo;Audio;Music;
Keywords=partitura;musicxml;midi;score;sheet;music;
MimeType=application/vnd.recordare.musicxml+xml;application/vnd.recordare.musicxml;text/vnd.abc;application/mei+xml;audio/midi;
EOF
chmod +x "$DESKTOP"

refresh
# Por defecto solo para formatos de partitura; MIDI conserva tu reproductor
for t in application/vnd.recordare.musicxml+xml application/vnd.recordare.musicxml text/vnd.abc application/mei+xml; do
  xdg-mime default partituras.desktop "$t" 2>/dev/null || true
done

echo "✅ UMT - Clave instalada en el lanzador."
echo "   🔎 Búscala como «Clave» en tu menú de aplicaciones"
echo "   🖱️  Doble clic en .musicxml / .mxl / .abc / .mei → se abre con UMT - Clave"
echo "   🎹 MIDI: clic derecho → Abrir con → UMT - Clave"
echo "   🗑️  Para quitarla: ./scripts/install-desktop.sh --remove"

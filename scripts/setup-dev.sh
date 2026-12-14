#!/usr/bin/env bash
# Entorno de desarrollo. Detecta la distro (Ubuntu/Debian, Arch/CachyOS, Fedora).
# Solo instala librerías del sistema que Qt y cairo necesitan; ningún programa externo.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v pacman >/dev/null; then
  echo "🐧 Arch / CachyOS detectado"
  sudo pacman -S --needed --noconfirm python cairo xcb-util-cursor xcb-util-wm xcb-util-keysyms \
    libxkbcommon-x11 nss alsa-lib mesa fuse2
elif command -v apt >/dev/null; then
  echo "🐧 Ubuntu / Debian detectado"
  sudo apt update
  sudo apt install -y python3 python3-venv python3-dev libcairo2 libxcb-cursor0 libegl1 \
    libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libnss3 libasound2t64 libfuse2t64
elif command -v dnf >/dev/null; then
  echo "🐧 Fedora detectado"
  sudo dnf install -y python3 cairo xcb-util-cursor xcb-util-wm xcb-util-keysyms \
    libxkbcommon-x11 nss alsa-lib mesa-libEGL fuse-libs
else
  echo "⚠️  Distro no reconocida: instala a mano cairo, xcb-util-cursor y libxkbcommon-x11" >&2
fi

PY=$(command -v python3 || command -v python)
"$PY" -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -e '.[gui,dev,omr,audio]'
.venv/bin/python -m pytest -q

echo
echo "✅ Listo."
echo "   ▶ App:        .venv/bin/partituras"
echo "   ▶ Conversor:  .venv/bin/partituras convert entrada.mid salida.pdf"
echo "   ▶ AppImage:   ./packaging/build-appimage.sh"

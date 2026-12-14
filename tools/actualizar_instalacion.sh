#!/usr/bin/env bash
# Actualiza una copia instalada de UMT - Solfa con el contenido de este repositorio.
# Uso: bash tools/actualizar_instalacion.sh <carpeta de la instalación>
#
# Copia el código (rsync, borrando lo que ya no existe en el repo) sin tocar lo propio
# de la instalación (.venv, .git) y vuelve a ejecutar scripts/install-desktop.sh, que
# instala las dependencias nuevas y rehace el lanzador del menú. Ajustes, recientes y
# cachés (~/.config/partituras, ~/.cache/partituras) no se tocan.
# Si la carpeta de destino no existe, se crea (primera instalación).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${1:-}"

[ -n "$DEST" ] || { echo "Uso: $0 <carpeta de la instalación>" >&2; exit 2; }
command -v rsync >/dev/null || { echo "Falta rsync (CachyOS: sudo pacman -S rsync · Ubuntu: sudo apt install rsync)" >&2; exit 1; }
grep -q '^name = "partituras"' "$REPO/pyproject.toml" || { echo "El origen no es el repo de UMT - Solfa: $REPO" >&2; exit 1; }
if [ -e "$DEST" ]; then
    DEST="$(cd "$DEST" && pwd)"
    # Salvaguardas: rsync --delete en una carpeta equivocada sería destructivo.
    if [ -n "$(ls -A "$DEST")" ]; then
        [ -f "$DEST/scripts/install-desktop.sh" ] && grep -q '^name = "partituras"' "$DEST/pyproject.toml" 2>/dev/null \
            || { echo "El destino no está vacío y no parece una instalación de UMT - Solfa: $DEST" >&2; exit 1; }
    fi
else
    mkdir -p "$DEST"
    DEST="$(cd "$DEST" && pwd)"
fi
[ "$DEST" != "$REPO" ] || { echo "Origen y destino son la misma carpeta" >&2; exit 1; }

version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/src/partituras/__init__.py" 2>/dev/null || true; }
ANTES="$(version "$DEST")"

if pgrep -f "$DEST/.venv/bin/python -m partituras" >/dev/null; then
    echo "Aviso: la app está abierta; ciérrala y vuelve a abrirla para ver los cambios."
fi

rsync -a --delete \
    --exclude=/.git/ --exclude=/.venv/ --exclude=/.claude/ \
    --exclude=/build/ --exclude=/dist/ \
    --exclude=__pycache__/ --exclude=.pytest_cache/ --exclude=.ruff_cache/ \
    "$REPO/" "$DEST/"

bash "$DEST/scripts/install-desktop.sh" >/dev/null

DESPUES="$("$DEST/.venv/bin/python" -c 'import partituras; print(partituras.__version__)')"
echo "UMT - Solfa instalada en $DEST: ${ANTES:-nueva} -> $DESPUES"

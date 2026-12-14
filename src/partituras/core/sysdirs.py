"""Carpetas y utilidades que dependen del sistema operativo (Linux y Windows).

Linux:   ~/.config/partituras   y  ~/.cache/partituras        (respeta XDG_CONFIG_HOME / XDG_CACHE_HOME)
Windows: %APPDATA%\\Partituras   y  %LOCALAPPDATA%\\Partituras\\cache
Las variables XDG_* mandan en cualquier sistema (los tests las usan para aislarse).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


def config_dir() -> Path:
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "partituras"
    if WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Partituras"
    return Path.home() / ".config" / "partituras"


def cache_dir() -> Path:
    if os.environ.get("XDG_CACHE_HOME"):
        return Path(os.environ["XDG_CACHE_HOME"]) / "partituras"
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Partituras" / "cache"
    return Path.home() / ".cache" / "partituras"


def show_in_file_manager(path: Path) -> None:
    """Abre la carpeta del archivo (en Windows, con el archivo seleccionado)."""
    if WINDOWS:
        if path.exists():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            os.startfile(str(path.parent))  # noqa: S606 — abrir una carpeta local
        return
    subprocess.Popen(["xdg-open", str(path.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

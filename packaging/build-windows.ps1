# Genera el instalador en un Windows de verdad (PowerShell). Requisitos:
#   - Miniforge/Miniconda (para tener cairo):  conda create -n partituras -c conda-forge python=3.12 cairo
#   - NSIS 3 en el PATH (makensis)            winget install NSIS.NSIS
# Uso:  conda activate partituras ; .\packaging\build-windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python -m pip install -e ".[gui,omr,audio,dev]"
$version = python packaging\version-info.py
python -m pytest -q -m "not slow"
python -m PyInstaller --noconfirm --distpath build\win-dist --workpath build\win-work packaging\partituras-win.spec
New-Item -ItemType Directory -Force dist | Out-Null
makensis -V2 "-DVERSION=$version" packaging\partituras.nsi
Compress-Archive -Force build\win-dist\Partituras "dist\Partituras-$version-Windows-x64-portable.zip"
Get-ChildItem dist\*Windows*

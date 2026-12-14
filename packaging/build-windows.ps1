# Genera el instalador en un Windows de verdad (PowerShell 7). Lo usa .github/workflows/windows.yml.
# Requisitos si se hace a mano:
#   - Miniforge/Miniconda (para tener cairo):  conda create -n partituras -c conda-forge python=3.12 cairo fontconfig
#   - NSIS 3 en el PATH (makensis)            winget install NSIS.NSIS
# Uso:  conda activate partituras ; .\packaging\build-windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
# PowerShell no se detiene si falla un programa externo: se comprueba cada paso
function Paso([string]$que, [scriptblock]$orden) {
  Write-Host "== $que"
  & $orden
  if ($LASTEXITCODE -ne 0) { throw "Ha fallado: $que (código $LASTEXITCODE)" }
}
Paso "Dependencias" { python -m pip install -q -e ".[gui,omr,audio,dev]" }
# conda trae un icuuc.dll sin versión que tapa al de Windows, y entonces Qt no carga («procedure could not be found»)
Get-ChildItem (Join-Path (Split-Path (Get-Command python).Source) "Library\bin\icu*.dll") -ErrorAction SilentlyContinue |
  Where-Object { $_.BaseName -notmatch "\d" } | ForEach-Object { Write-Host "Aparto $($_.Name)"; Rename-Item $_.FullName "$($_.Name).conda" }
# Si Qt no carga aquí, PyInstaller solo avisa y el instalador saldría sin ventana: mejor parar
Paso "Qt y cairo cargan" { python -c "from PySide6 import QtCore, QtWebEngineWidgets; import cairosvg; print('Qt', QtCore.qVersion())" }
$version = python packaging\version-info.py
Paso "Tests" { python -m pytest -q -m "not slow" }
Paso "PyInstaller" { python -m PyInstaller --noconfirm --log-level WARN --distpath build\win-dist --workpath build\win-work packaging\partituras-win.spec }
New-Item -ItemType Directory -Force dist | Out-Null
Paso "Instalador NSIS" { makensis -V2 "-DVERSION=$version" packaging\partituras.nsi }
Compress-Archive -Force build\win-dist\Partituras "dist\UMT-Clave-$version-Windows-x64-portable.zip"
Get-ChildItem dist\*Windows* | Format-Table Name, @{n="MB"; e={[math]::Round($_.Length / 1MB)}}

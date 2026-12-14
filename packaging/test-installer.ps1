# Instala el instalador recién hecho, en silencio, y usa la app instalada como lo haría una persona.
# Fuera del PATH de Python: si a la app le falta algo dentro, falla aquí y no en el equipo de nadie.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$out = Join-Path (Get-Location) "build\prueba"
New-Item -ItemType Directory -Force $out | Out-Null
$repo = (Get-Location).Path
python packaging\test-tone.py "$out\prueba.wav"
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
$setup = (Get-ChildItem dist\*Setup.exe | Select-Object -First 1).FullName
$app = "$env:LOCALAPPDATA\Programs\Partituras"

function Falla($m) { Write-Host "::error::$m"; exit 1 }
function Orden([string]$que, [string]$exe, [string[]]$arg, [int]$seg) {
  Write-Host "== $que"
  $p = Start-Process $exe $arg -PassThru -NoNewWindow
  $null = $p.Handle
  if (-not $p.WaitForExit($seg * 1000)) { $p.Kill(); Falla "$que no termina en $seg s" }
  if ($p.ExitCode -ne 0) { Falla "$que ha dado error $($p.ExitCode)" }
}

Orden "Instalar" $setup @("/S") 300
if (-not (Test-Path "$app\Partituras.exe")) { Falla "No se ha instalado Partituras.exe" }
if (-not (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\UMT - Clave\UMT - Clave.lnk")) { Falla "Falta el acceso del menú Inicio" }

$cli = "$app\partituras-cli.exe"
Orden "MusicXML a PDF (cairo y fuentes)" $cli @("convert", "$repo\tests\data\bach.mxl", "$out\bach.pdf") 180
if ((Get-Item "$out\bach.pdf").Length -lt 10000) { Falla "El PDF sale vacío" }
Orden "PDF a MusicXML" $cli @("convert", "$out\bach.pdf", "$out\bach-desde-pdf.musicxml") 900
Orden "Audio a MusicXML" $cli @("convert", "$out\prueba.wav", "$out\prueba.musicxml") 300

$env:PARTITURAS_SELFTEST_FILE = "$out\diagnostico.txt"
Orden "Abrir la ventana y comprobar el sonido" "$app\Partituras.exe" @("--selftest") 180
$d = Get-Content "$out\diagnostico.txt" -Encoding utf8
Write-Host $d
if ($d -notmatch "audio=soundfont") { Falla "El sonido no funciona" }

Orden "Desinstalar" "$app\Desinstalar.exe" @("/S") 120
Start-Sleep 15      # el desinstalador de NSIS sigue desde una copia temporal
if (Test-Path "$app\Partituras.exe") { Falla "La desinstalación deja la app" }
Write-Host "Instalador correcto"

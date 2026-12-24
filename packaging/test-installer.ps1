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

# La ventana, con su barra de título, tiene que caber en la pantalla (la de GitHub es de 1024 x 768, menos que los
# 1280 x 900 de siempre): si la barra queda fuera, no se puede mover, maximizar ni minimizar.
Write-Host "== La ventana cabe en la pantalla"
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public struct Rect { public int Left, Top, Right, Bottom; }
public static class Ventana {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect r);
  [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h, int como);
}
"@
function Foto([string]$archivo) {
  try {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $img = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    [System.Drawing.Graphics]::FromImage($img).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $img.Save("$out\$archivo")
  } catch { Write-Host "Sin captura: $_" }
}
$p = Start-Process "$app\Partituras.exe" @("$repo\tests\data\bach.mxl") -PassThru
Start-Sleep 25
$p.Refresh()
$h = $p.MainWindowHandle
if ($h -eq [IntPtr]::Zero) { Falla "No aparece la ventana" }
$libre = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$r = New-Object Rect
function Medir([string]$como) {
  $null = [Ventana]::GetWindowRect($h, [ref]$script:r)
  Write-Host "$como`: $($r.Left),$($r.Top) - $($r.Right),$($r.Bottom); libre: $libre; maximizada: $([Ventana]::IsZoomed($h))"
  # 8 px: el borde invisible de Windows, que en una ventana maximizada sale de la pantalla
  if ($r.Top -lt $libre.Top - 8 -or $r.Left -lt $libre.Left - 8 -or $r.Right -gt $libre.Right + 8 -or $r.Bottom -gt $libre.Bottom + 8) {
    Foto "ventana-fuera.png"; Falla "$como`: la ventana se sale de la pantalla"
  }
}
Medir "Al abrir"
if (($libre.Width -lt 1296 -or $libre.Height -lt 940) -and -not [Ventana]::IsZoomed($h)) { Falla "No cabe y no se abre maximizada" }
Foto "ventana.png"
$null = [Ventana]::ShowWindowAsync($h, 9); Start-Sleep 3    # 9 = restaurar
if ([Ventana]::IsZoomed($h)) { Falla "No se puede restaurar" }
Medir "Restaurada"
Foto "ventana-restaurada.png"
$null = [Ventana]::ShowWindowAsync($h, 6); Start-Sleep 2    # 6 = minimizar
if (-not [Ventana]::IsIconic($h)) { Falla "No se puede minimizar" }
Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
Start-Sleep 5

Orden "Desinstalar" "$app\Desinstalar.exe" @("/S") 120
Start-Sleep 15      # el desinstalador de NSIS sigue desde una copia temporal
if (Test-Path "$app\Partituras.exe") { Falla "La desinstalación deja la app" }
Write-Host "Instalador correcto"

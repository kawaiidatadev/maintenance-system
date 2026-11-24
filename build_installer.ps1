<#
  Construye SAMI.exe (PyInstaller) y el instalador SAMI_Setup_<version>.exe (Inno Setup).
  Todo el trabajo temporal queda en .\_build (no usa el disco C: salvo lo mínimo de Windows).

  Uso:  powershell -ExecutionPolicy Bypass -File .\build_installer.ps1 [-Version 2.0.0] [-SkipTests]
#>
param(
    [string]$Version = "2.0.0",
    [switch]$SkipTests,
    [switch]$WithSeed
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$build = Join-Path $root "_build"
New-Item -ItemType Directory -Force (Join-Path $build "tmp") | Out-Null
$env:TMP = Join-Path $build "tmp"
$env:TEMP = $env:TMP
$env:PYINSTALLER_CONFIG_DIR = Join-Path $build "pyi-cache"
$env:PIP_NO_CACHE_DIR = "1"

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "Creando entorno virtual..." -ForegroundColor Cyan
    & py -3.11 -m venv .venv
    & $py -m pip install --upgrade pip
}
& $py -m pip install -q -r requirements-dev.txt

if (-not $SkipTests) {
    Write-Host "Ejecutando pruebas..." -ForegroundColor Cyan
    & $py -m pytest tests -q -p no:cacheprovider -W ignore
    if ($LASTEXITCODE -ne 0) { throw "Las pruebas fallaron; no se genera el instalador." }
}

Write-Host "Empaquetando SAMI.exe..." -ForegroundColor Cyan
& $py -m PyInstaller sami.spec --noconfirm --clean --workpath "$build\pyi-work" --distpath "$build\dist" --log-level WARN
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló." }

Write-Host "Probando el ejecutable..." -ForegroundColor Cyan
$probe = Join-Path $build "probe"
Remove-Item -Recurse -Force $probe -ErrorAction SilentlyContinue
$env:SAMI_DATA_DIR = $probe
$env:SAMI_LOCAL_DIR = $probe
& "$build\dist\SAMI\SAMI.exe" --check | Out-Null
Remove-Item Env:\SAMI_DATA_DIR
Remove-Item Env:\SAMI_LOCAL_DIR

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "No se encontró Inno Setup 6 (ISCC.exe)." }

Write-Host "Compilando instalador..." -ForegroundColor Cyan
# Los datos del sistema anterior sólo se incluyen si se pide: -WithSeed
$isccArgs = @("/DAppVersion=$Version")
if ($WithSeed) { $isccArgs += "/DWithSeed=1" }
& $iscc @isccArgs "installer\sami.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falló." }

$out = Join-Path $build "installer\SAMI_Setup_$Version.exe"
Write-Host "Listo: $out" -ForegroundColor Green

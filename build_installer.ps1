<#
  Construye SAMI.exe (PyInstaller) y el instalador SAMI_Setup_<version>.exe (Inno Setup).

  Uso:  powershell -ExecutionPolicy Bypass -File .\build_installer.ps1 [-Version 2.0.0] [-SkipTests] [-WithSeed]

  Protecciones (para no repetir fallas pasadas):
  - Una sola compilación a la vez (candado con el número de proceso; si quedó uno viejo se limpia solo).
  - No arranca si hay pruebas de SAMI corriendo en esta PC: competir por disco y red da errores falsos.
  - Los temporales van al disco local (%TEMP%\sami_build), no a la carpeta de red: un parpadeo de la red
    ya no tumba la compilación. El resultado sí se deja en .\_build como siempre.
  - Si el instalador de esa versión ya existe, se pide -Force para no reemplazar por accidente uno publicado.
  - Al final verifica que el .exe exista, pese algo razonable y que SAMI.exe --check responda.
#>
param(
    [string]$Version = "2.0.0",
    [switch]$SkipTests,
    [switch]$WithSeed,
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$build = Join-Path $root "_build"
$out = Join-Path $build "installer\SAMI_Setup_$Version.exe"
if ((Test-Path $out) -and -not $Force) {
    throw "Ya existe $out. Usa otra versión o -Force si de verdad quieres reemplazarlo."
}

# --- Candado: una compilación a la vez -------------------------------------------------------------------
$lock = Join-Path $env:TEMP "sami_build.lock"
if (Test-Path $lock) {
    $owner = 0
    [int]::TryParse(((Get-Content $lock -ErrorAction SilentlyContinue | Select-Object -First 1) -as [string]), [ref]$owner) | Out-Null
    if ($owner -and (Get-Process -Id $owner -ErrorAction SilentlyContinue)) {
        throw "Ya hay una compilación de SAMI en curso (proceso $owner). Espera a que termine."
    }
    Remove-Item $lock -Force -ErrorAction SilentlyContinue
}
Set-Content -Path $lock -Value $PID -Encoding ascii

try {
    # --- Nada de pruebas en paralelo --------------------------------------------------------------------
    $running = Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
               Where-Object { $_.CommandLine -match 'pytest' }
    if ($running) {
        $ids = ($running | ForEach-Object { $_.ProcessId }) -join ', '
        throw "Hay pruebas de Python corriendo en esta PC (procesos $ids). Espera a que terminen o deténlas antes de compilar."
    }

    # --- Temporales en disco local ----------------------------------------------------------------------
    $tmp = Join-Path $env:TEMP "sami_build"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    $env:TMP = $tmp
    $env:TEMP = $tmp
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $tmp "pyi-cache"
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
        & $py -m pytest tests -q -p no:cacheprovider -W ignore -rf
        if ($LASTEXITCODE -ne 0) { throw "Las pruebas fallaron (código $LASTEXITCODE); no se genera el instalador." }
    }

    Write-Host "Empaquetando SAMI.exe..." -ForegroundColor Cyan
    & $py -m PyInstaller sami.spec --noconfirm --clean --workpath (Join-Path $tmp "pyi-work") --distpath "$build\dist" --log-level WARN
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló." }

    Write-Host "Probando el ejecutable..." -ForegroundColor Cyan
    $probe = Join-Path $tmp "probe"
    Remove-Item -Recurse -Force $probe -ErrorAction SilentlyContinue
    $env:SAMI_DATA_DIR = $probe
    $env:SAMI_LOCAL_DIR = $probe
    & "$build\dist\SAMI\SAMI.exe" --check | Out-Null
    $checkCode = $LASTEXITCODE
    Remove-Item Env:\SAMI_DATA_DIR
    Remove-Item Env:\SAMI_LOCAL_DIR
    if ($checkCode -ne 0) { throw "SAMI.exe --check falló (código $checkCode); no se genera el instalador." }

    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
            Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "No se encontró Inno Setup 6 (ISCC.exe)." }

    Write-Host "Compilando instalador..." -ForegroundColor Cyan
    # Los datos del sistema anterior sólo se incluyen si se pide: -WithSeed
    $isccArgs = @("/DAppVersion=$Version")
    if ($WithSeed) { $isccArgs += "/DWithSeed=1" }
    & $iscc @isccArgs "installer\sami.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup falló." }

    if (-not (Test-Path $out) -or (Get-Item $out).Length -lt 10MB) {
        throw "El instalador no se generó completo: $out"
    }
    Write-Host "Listo: $out" -ForegroundColor Green
}
finally {
    Remove-Item $lock -Force -ErrorAction SilentlyContinue
}

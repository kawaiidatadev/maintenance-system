param(
    [string]$InstallDir,
    [string]$AdminUser,
    [string]$AdminPass,
    [string]$AdminEmail
)

# ============================================================
# CONFIGURACIÓN INICIAL
# ============================================================
# Forzar directorio de trabajo al del script
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir

$logFile = Join-Path $scriptDir "install_log.txt"
"=== INICIO INSTALACION $(Get-Date) ===" | Out-File -FilePath $logFile -Append
"InstallDir: $InstallDir" | Out-File -FilePath $logFile -Append
"AdminUser: $AdminUser" | Out-File -FilePath $logFile -Append
"AdminPass: $AdminPass" | Out-File -FilePath $logFile -Append
"AdminEmail: $AdminEmail" | Out-File -FilePath $logFile -Append
"ScriptDir: $scriptDir" | Out-File -FilePath $logFile -Append
"PWD: $(Get-Location)" | Out-File -FilePath $logFile -Append

# Valores por defecto
if (-not $AdminUser) { $AdminUser = "admin" }
if (-not $AdminPass) { $AdminPass = "admin123" }
if (-not $AdminEmail) { $AdminEmail = "admin@example.com" }

# ============================================================
# 1. VERIFICAR DOCKER
# ============================================================
$dockerCmd = $null
if (Get-Command "docker" -ErrorAction SilentlyContinue) {
    $dockerCmd = "docker"
} else {
    "❌ Docker no está en el PATH" | Out-File -FilePath $logFile -Append
    Write-Host "❌ Docker no está instalado o no está en el PATH" -ForegroundColor Red
    exit 1
}

# Determinar comando compose (nuevo o antiguo)
$composeCmd = $null
if (Get-Command "docker compose" -ErrorAction SilentlyContinue) {
    $composeCmd = "docker compose"
} elseif (Get-Command "docker-compose" -ErrorAction SilentlyContinue) {
    $composeCmd = "docker-compose"
} else {
    "❌ No se encontró docker-compose" | Out-File -FilePath $logFile -Append
    Write-Host "❌ Instala Docker Compose" -ForegroundColor Red
    exit 1
}

"✅ Docker disponible: $dockerCmd" | Out-File -FilePath $logFile -Append
"✅ Compose disponible: $composeCmd" | Out-File -FilePath $logFile -Append

# ============================================================
# 2. ESCRIBIR .env CON CREDENCIALES
# ============================================================
$envFile = Join-Path $InstallDir ".env"
@"
FLASK_ENV=production
SECRET_KEY=clave-generada-aleatoriamente-$([System.Guid]::NewGuid())
DB_HOST=db
DB_USER=maintenance_user
DB_PASSWORD=userpass123
DB_NAME=maintenance_db
BASE_URL=http://localhost:5002
BREVO_API_KEY=
BREVO_FROM_EMAIL=
BREVO_FROM_NAME=
MERCADOPAGO_PAYMENT_LINK=https://mpago.li/12sPvqp

# Credenciales temporales (se eliminarán tras la primera inicialización)
ADMIN_USER=$AdminUser
ADMIN_PASS=$AdminPass
ADMIN_EMAIL=$AdminEmail
"@ | Out-File -FilePath $envFile -Encoding UTF8

".env creado en $envFile" | Out-File -FilePath $logFile -Append

# ============================================================
# 3. LEVANTAR CONTENEDORES
# ============================================================
Set-Location $InstallDir
Write-Host "⏳ Levantando contenedores..." -ForegroundColor Yellow
"Ejecutando: $composeCmd up -d" | Out-File -FilePath $logFile -Append

$process = Start-Process -FilePath $composeCmd -ArgumentList "up -d" -Wait -NoNewWindow -PassThru
if ($process.ExitCode -ne 0) {
    "❌ docker-compose up falló con código $($process.ExitCode)" | Out-File -FilePath $logFile -Append
    Write-Host "❌ Error al levantar contenedores. Revisa el log." -ForegroundColor Red
    exit 1
}
"✅ Contenedores levantados" | Out-File -FilePath $logFile -Append

# ============================================================
# 4. ESPERAR A QUE EL CONTENEDOR ESTÉ SALUDABLE
# ============================================================
Write-Host "⏳ Esperando a que el sistema termine la inicialización..." -ForegroundColor Yellow
$maxAttempts = 30
$attempt = 0
$ready = $false

while (-not $ready -and $attempt -lt $maxAttempts) {
    Start-Sleep -Seconds 2
    $attempt++
    $health = docker inspect --format='{{.State.Health.Status}}' maintenance_web 2>$null
    if ($health -eq "healthy") {
        $ready = $true
        Write-Host "✅ Contenedor web saludable" -ForegroundColor Green
    } else {
        Write-Host "   Esperando... (intento $attempt/$maxAttempts)" -ForegroundColor Gray
    }
}

if (-not $ready) {
    "⚠️ No se pudo verificar healthcheck después de $maxAttempts intentos" | Out-File -FilePath $logFile -Append
    Write-Host "⚠️ No se pudo verificar healthcheck. Continuando de todos modos..." -ForegroundColor Yellow
}

# ============================================================
# 5. ELIMINAR CREDENCIALES DEL .env
# ============================================================
$lines = Get-Content $envFile
$newLines = $lines | Where-Object { $_ -notmatch '^ADMIN_(USER|PASS|EMAIL)=' }
$newLines | Set-Content $envFile
"✅ Credenciales eliminadas del .env" | Out-File -FilePath $logFile -Append
Write-Host "✅ Credenciales temporales eliminadas del .env" -ForegroundColor Green

"=== FIN INSTALACION ===" | Out-File -FilePath $logFile -Append
Write-Host "✅ Instalación completada" -ForegroundColor Green
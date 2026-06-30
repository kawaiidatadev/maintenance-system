param(
    [string]$InstallDir,
    [switch]$Uninstall,
    [string]$AdminUser,
    [string]$AdminPass,
    [string]$AdminEmail
)

# ============================================================
# REGISTRO DE DEPURACIÓN - LOG DETALLADO
# ============================================================
if (-not $InstallDir) {
    $InstallDir = (Get-Location).Path
}

$logFile = Join-Path $InstallDir "install_log.txt"
"=== INICIO INSTALACIÓN $(Get-Date) ===" | Out-File -FilePath $logFile -Append
"InstallDir: '$InstallDir'" | Out-File -FilePath $logFile -Append
"AdminUser (recibido): '$AdminUser'" | Out-File -FilePath $logFile -Append
"AdminPass (recibido): '$AdminPass'" | Out-File -FilePath $logFile -Append
"AdminEmail (recibido): '$AdminEmail'" | Out-File -FilePath $logFile -Append
"Args: $($args -join ' ')" | Out-File -FilePath $logFile -Append
"PWD: $(Get-Location)" | Out-File -FilePath $logFile -Append

if ($Uninstall) {
    Write-Host "Deteniendo contenedores..."
    Set-Location $InstallDir
    docker-compose down
    exit
}

# ============================================================
# LEER CREDENCIALES DEL ARCHIVO TEMPORAL (SI NO SE RECIBIERON)
# ============================================================
if (-not ($AdminUser -and $AdminPass)) {
    $credsFile = Join-Path $InstallDir "admin_creds.txt"
    if (Test-Path $credsFile) {
        $lines = Get-Content $credsFile
        foreach ($line in $lines) {
            if ($line -match 'AdminUser=(.*)') { $AdminUser = $matches[1].Trim() }
            if ($line -match 'AdminPass=(.*)') { $AdminPass = $matches[1].Trim() }
            if ($line -match 'AdminEmail=(.*)') { $AdminEmail = $matches[1].Trim() }
        }
        Remove-Item $credsFile -Force
        "Leído desde archivo: AdminUser='$AdminUser', AdminPass='$AdminPass', AdminEmail='$AdminEmail'" | Out-File -FilePath $logFile -Append
    } else {
        "No se encontró admin_creds.txt" | Out-File -FilePath $logFile -Append
    }
}

# ============================================================
# FORZAR VALORES POR DEFECTO (SI SIGUEN VACÍOS)
# ============================================================
if (-not $AdminUser) { $AdminUser = "admin" }
if (-not $AdminPass) { $AdminPass = "admin123" }
if (-not $AdminEmail) { $AdminEmail = "admin@sistema.com" }

"VALORES FINALES: AdminUser='$AdminUser', AdminPass='$AdminPass', AdminEmail='$AdminEmail'" | Out-File -FilePath $logFile -Append

# ============================================================
# INSTALACIÓN - CONFIGURACIÓN INTERACTIVA (SI NO HAY PARÁMETROS)
# ============================================================
Write-Host ""
Write-Host "========================================="
Write-Host "  SISTEMA DE GESTIÓN DE MANTENIMIENTO"
Write-Host "         CONFIGURACIÓN INICIAL"
Write-Host "========================================="
Write-Host ""

# ============================================================
# 1. CREAR ARCHIVO .env
# ============================================================
Write-Host "📝 Creando archivo de configuración .env..."
$envFile = Join-Path $InstallDir ".env"
if (-not (Test-Path $envFile)) {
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
"@ | Out-File -FilePath $envFile -Encoding UTF8
    Write-Host "   ✅ Archivo .env creado."
} else {
    Write-Host "   ℹ️ Archivo .env ya existe."
}

# ============================================================
# 2. LEVANTAR CONTENEDORES
# ============================================================
Write-Host ""
Write-Host "🐳 Levantando contenedores Docker..."
Set-Location $InstallDir
docker-compose up -d | Out-File -FilePath $logFile -Append

Write-Host "   ⏳ Esperando a que la base de datos esté lista..."
Start-Sleep -Seconds 10

# ============================================================
# 3. CONFIGURAR USUARIO ADMINISTRADOR (FORZADO)
# ============================================================
Write-Host ""
Write-Host "========================================="
Write-Host "  CONFIGURACIÓN DEL ADMINISTRADOR"
Write-Host "========================================="
Write-Host ""

$adminUser = $AdminUser
$plainPass1 = $AdminPass
$adminEmail = $AdminEmail

Write-Host "   ✅ Usando credenciales: $adminUser" | Out-File -FilePath $logFile -Append
Write-Host "   ✅ Usando credenciales: $adminUser" -ForegroundColor Green

# ============================================================
# 4. EJECUTAR setup_db.py CON LAS CREDENCIALES (FORZADO)
# ============================================================
Write-Host ""
Write-Host "⚙️ Inicializando base de datos con las credenciales del administrador..."

$cmd = "docker-compose exec -e ADMIN_USER=$adminUser -e ADMIN_PASS=$plainPass1 -e ADMIN_EMAIL=$adminEmail web python setup_db.py"
Write-Host "   Ejecutando: $cmd" | Out-File -FilePath $logFile -Append
Write-Host "   Ejecutando: $cmd"

# Ejecutar y capturar salida
$output = Invoke-Expression $cmd 2>&1
$output | Out-File -FilePath $logFile -Append
$output | Write-Host

if ($LASTEXITCODE -eq 0) {
    Write-Host "   ✅ Base de datos inicializada correctamente." -ForegroundColor Green
    "✅ Base de datos inicializada correctamente." | Out-File -FilePath $logFile -Append
} else {
    Write-Host "   ⚠️ Error al inicializar la base de datos. Código: $LASTEXITCODE" -ForegroundColor Yellow
    "⚠️ Error al inicializar la base de datos. Código: $LASTEXITCODE" | Out-File -FilePath $logFile -Append
}

# ============================================================
# 5. CONFIGURACIONES POST-INSTALACIÓN
# ============================================================
Write-Host ""
Write-Host "⚙️ Aplicando configuraciones post-instalación..."

# Configurar zona horaria y formato de fechas
$cmd2 = "docker-compose exec web python -c ""from app import create_app; from app.models.setting import Setting; app = create_app(); with app.app_context(): Setting.set('timezone', 'America/Mexico_City'); Setting.set('date_format', '%d/%m/%Y'); Setting.set('datetime_format', '%d/%m/%Y %H:%M'); Setting.set('company_name', 'Sistema de Mantenimiento'); print('✅ Configuraciones aplicadas')"""
Invoke-Expression $cmd2 2>$null | Out-File -FilePath $logFile -Append

# Configurar moneda base MXN
$cmd3 = "docker-compose exec web python -c ""from app import create_app; from app.models.setting import Setting; from app.models.currency import Currency; app = create_app(); with app.app_context(): mxn = Currency.query.filter_by(code='MXN').first(); if mxn: Setting.set('base_currency_id', str(mxn.id)); Setting.set('force_currency', 'true'); print('✅ Moneda base MXN configurada')"""
Invoke-Expression $cmd3 2>$null | Out-File -FilePath $logFile -Append

# Actualizar tasas de cambio
$cmd4 = "docker-compose exec web python -c ""from app.utils.currency_utils import update_all_exchange_rates; try: update_all_exchange_rates(); print('✅ Tasas de cambio actualizadas'); except: print('⚠️ No se pudieron actualizar las tasas (forex-python no disponible)')"""
Invoke-Expression $cmd4 2>$null | Out-File -FilePath $logFile -Append

# ============================================================
# 6. FINALIZAR
# ============================================================
Write-Host ""
Write-Host "========================================="
Write-Host "  ✅ INSTALACIÓN COMPLETADA"
Write-Host "========================================="
Write-Host ""
Write-Host "   🔑 Usuario: $adminUser"
Write-Host "   🌐 Acceso: http://localhost:5002"
Write-Host ""
Write-Host "   ¡El sistema está listo para usar!"
Write-Host ""
Write-Host "   📄 Log detallado en: $logFile"
Write-Host ""
Read-Host "Presiona Enter para cerrar esta ventana..."
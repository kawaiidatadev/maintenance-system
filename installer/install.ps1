param(
    [string]$InstallDir,
    [string]$AdminUser,
    [string]$AdminPass,
    [string]$AdminEmail
)

$logFile = Join-Path $InstallDir "install_log.txt"
"=== INICIO INSTALACION $(Get-Date) ===" | Out-File -FilePath $logFile -Append
"InstallDir: $InstallDir" | Out-File -FilePath $logFile -Append
"AdminUser: $AdminUser" | Out-File -FilePath $logFile -Append
"AdminPass: $AdminPass" | Out-File -FilePath $logFile -Append
"AdminEmail: $AdminEmail" | Out-File -FilePath $logFile -Append

if (-not $AdminUser) { $AdminUser = "admin" }
if (-not $AdminPass) { $AdminPass = "admin123" }
if (-not $AdminEmail) { $AdminEmail = "admin@sistema.com" }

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
    ".env creado" | Out-File -FilePath $logFile -Append
} else {
    ".env ya existe" | Out-File -FilePath $logFile -Append
}

Set-Location $InstallDir
docker-compose up -d | Out-File -FilePath $logFile -Append
Start-Sleep -Seconds 10

$cmd = "docker-compose exec -e ADMIN_USER=$AdminUser -e ADMIN_PASS=$AdminPass -e ADMIN_EMAIL=$AdminEmail web python setup_db.py"
$cmd | Out-File -FilePath $logFile -Append
$output = Invoke-Expression $cmd 2>&1
$output | Out-File -FilePath $logFile -Append

if ($LASTEXITCODE -eq 0) {
    "setup_db.py OK" | Out-File -FilePath $logFile -Append
} else {
    "setup_db.py ERROR: $LASTEXITCODE" | Out-File -FilePath $logFile -Append
}

docker-compose exec web python -c "from app import create_app; from app.models.setting import Setting; app = create_app(); with app.app_context(): Setting.set('timezone', 'America/Mexico_City'); Setting.set('date_format', '%d/%m/%Y'); Setting.set('datetime_format', '%d/%m/%Y %H:%M'); Setting.set('company_name', 'Sistema de Mantenimiento'); print('Configuraciones aplicadas')" 2>&1 | Out-File -FilePath $logFile -Append

docker-compose exec web python -c "from app import create_app; from app.models.setting import Setting; from app.models.currency import Currency; app = create_app(); with app.app_context(): mxn = Currency.query.filter_by(code='MXN').first(); if mxn: Setting.set('base_currency_id', str(mxn.id)); Setting.set('force_currency', 'true'); print('Moneda base MXN configurada')" 2>&1 | Out-File -FilePath $logFile -Append

"=== FIN INSTALACION ===" | Out-File -FilePath $logFile -Append
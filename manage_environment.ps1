#!/usr/bin/env pwsh
<#
.SYNOPSIS
  Gestor de entornos para el Sistema de Mantenimiento.
  Soporta Docker y Local. Muestra multiples puertos para compatibilidad con navegadores.
#>
param(
    [string]$Action,
    [switch]$SafeMode,
    [switch]$AutoRepair,
    [switch]$Verbose
)

# ============================================================
# FUNCIONES DE VERIFICACION
# ============================================================
function Test-LocalEnv {
    return (Test-Path ".venv.local") -or (Test-Path "venv") -or (Test-Path "env")
}

function Test-LocalScript {
    return (Test-Path "run_original.bat") -or (Test-Path "run.bat") -or (Test-Path "app.py")
}

function Test-Docker {
    try {
        $null = docker --version 2>$null
        return $true
    } catch {
        return $false
    }
}

function Test-DockerContainersRunning {
    try {
        $web = docker ps --filter "name=maintenance_web" --format "{{.Status}}" 2>$null
        $db = docker ps --filter "name=maintenance_db" --format "{{.Status}}" 2>$null
        return ($web -and $db)
    } catch { return $false }
}

function Test-DockerContainersExist {
    try {
        $web = docker ps -a --filter "name=maintenance_web" --format "{{.Names}}" 2>$null
        $db = docker ps -a --filter "name=maintenance_db" --format "{{.Names}}" 2>$null
        return ($web -eq "maintenance_web" -and $db -eq "maintenance_db")
    } catch { return $false }
}

function Get-AvailablePorts {
    $ports = @()
    try {
        $mappings = docker port maintenance_web 2>$null
        if ($mappings) {
            foreach ($line in $mappings) {
                if ($line -match "5000/tcp -> 0.0.0.0:(\d+)") {
                    $ports += $matches[1]
                }
                if ($line -match "5000/tcp -> :::(\d+)") {
                    $ports += $matches[1]
                }
            }
        }
    } catch {}
    if ($ports.Count -eq 0) {
        $ports = @("5000", "5002", "8080")
    }
    $ports = $ports | Sort-Object -Unique
    return $ports
}

function Retry-Command {
    param(
        [scriptblock]$ScriptBlock,
        [string]$ErrorMessage = "Command failed",
        [int]$MaxRetries = 3,
        [int]$InitialDelay = 2
    )
    $attempt = 0
    $delay = $InitialDelay
    while ($attempt -lt $MaxRetries) {
        $attempt++
        Write-Host "   Attempt $attempt of $MaxRetries..."
        $result = & $ScriptBlock
        if ($LASTEXITCODE -eq 0 -or $result -eq $true) {
            Write-Host "   OK"
            return $true
        }
        Write-Host "   Failed (code $LASTEXITCODE)"
        if ($attempt -lt $MaxRetries) {
            Write-Host "   Retrying in $delay seconds..."
            Start-Sleep -Seconds $delay
            $delay = $delay * 2
        }
    }
    Write-Host "Error: $ErrorMessage after $MaxRetries attempts."
    return $false
}

function Wait-ForContainers {
    param([int]$MaxAttempts = 30, [int]$Delay = 2)
    Write-Host "Waiting for containers to be healthy..."
    $attempt = 0
    while ($attempt -lt $MaxAttempts) {
        $attempt++
        $web = docker inspect --format='{{.State.Health.Status}}' maintenance_web 2>$null
        $db = docker inspect --format='{{.State.Health.Status}}' maintenance_db 2>$null
        if ($web -eq "healthy" -and $db -eq "healthy") {
            Write-Host "Containers healthy."
            return $true
        }
        Write-Host "   Waiting... (attempt $attempt/$MaxAttempts)  Web: $web  DB: $db"
        Start-Sleep -Seconds $Delay
    }
    Write-Host "Timeout: containers not healthy."
    return $false
}

function Invoke-FullRebuild {
    Write-Host "`n============================================================"
    Write-Host "   RECONSTRUCCION COMPLETA CON RESPALDO (TODOS LOS DATOS)"
    Write-Host "============================================================"

    # ---------- PASO 1: RESPALDO COMPLETO ----------
    Write-Host "`n[PASO 1] Creando copia de seguridad completa..."
    $backupDir = "$env:USERPROFILE\backups_mantenimiento"
    if (-not (Test-Path $backupDir)) {
        New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
    }
    $timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $backupFile = "backup_completo_$timestamp.sql"
    $backupPath = Join-Path $backupDir $backupFile

    # ✅ MÉTODO CORREGIDO: Usar docker exec en lugar de docker-compose exec
    Write-Host "   Ejecutando: docker exec maintenance_db mysqldump -u root -prootpass123 --default-character-set=utf8mb4 --hex-blob --complete-insert --routines --triggers --events maintenance_db > $backupPath"
    docker exec maintenance_db mysqldump -u root -prootpass123 --default-character-set=utf8mb4 --hex-blob --complete-insert --routines --triggers --events maintenance_db > $backupPath 2>&1

    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $backupPath) -or (Get-Item $backupPath).Length -eq 0) {
        Write-Host "ERROR: No se pudo crear el respaldo. Abortando."
        Write-Host "   Intenta manualmente:"
        Write-Host "   docker exec maintenance_db mysqldump -u root -prootpass123 maintenance_db > $backupPath"
        return $false
    }
    Write-Host "OK: Respaldo creado: $backupPath ($((Get-Item $backupPath).Length / 1KB) KB)"

    # ---------- PASO 2: ELIMINAR TODO ----------
    Write-Host "`n[PASO 2] Eliminando contenedores, volumenes e imagenes..."
    docker-compose down 2>&1 | Out-Null
    docker volume rm pythonproject_mysql_data 2>$null | Out-Null
    docker rmi pythonproject-web 2>$null | Out-Null
    docker container prune -f 2>&1 | Out-Null
    docker volume prune -f 2>&1 | Out-Null
    Write-Host "OK: Todo eliminado."

    # ---------- PASO 3: RECONSTRUIR ----------
    Write-Host "`n[PASO 3] Reconstruyendo imagen y levantando contenedores..."
    docker-compose build --no-cache
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: No se pudo construir la imagen. Abortando."
        return $false
    }
    docker-compose up -d
    Write-Host "Esperando 30 segundos para que MySQL inicie completamente..."
    Start-Sleep -Seconds 30

    # Verificar que MySQL esté listo
    Write-Host "   Verificando conexión a MySQL..."
    $retries = 0
    $maxRetries = 10
    $mysqlReady = $false
    while ($retries -lt $maxRetries -and -not $mysqlReady) {
        $retries++
        Write-Host "   Intento $retries/$maxRetries..."
        $result = docker exec maintenance_db mysql -u root -prootpass123 -e "SELECT 1;" 2>&1
        if ($LASTEXITCODE -eq 0) {
            $mysqlReady = $true
            Write-Host "   MySQL listo!"
        } else {
            Write-Host "   MySQL no está listo, esperando 5 segundos..."
            Start-Sleep -Seconds 5
        }
    }

    if (-not $mysqlReady) {
        Write-Host "ERROR: MySQL no responde después de $maxRetries intentos."
        return $false
    }

    # ---------- PASO 4: RESTAURAR CON CODIFICACIÓN CORRECTA ----------
    Write-Host "`n[PASO 4] Restaurando base de datos con utf8mb4..."

    # 4.1 Copiar el respaldo al contenedor
    Write-Host "   Copiando respaldo al contenedor..."
    docker cp $backupPath maintenance_db:/backup.sql
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: No se pudo copiar el archivo al contenedor."
        return $false
    }
    Write-Host "OK: Archivo copiado."

    # 4.2 Eliminar la base de datos actual y crearla con utf8mb4
    Write-Host "   Recreando base de datos con utf8mb4..."
    docker exec maintenance_db mysql -u root -prootpass123 -e "DROP DATABASE IF EXISTS maintenance_db; CREATE DATABASE maintenance_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: No se pudo recrear la base de datos."
        return $false
    }
    Write-Host "OK: Base de datos recreada."

    # 4.3 Restaurar usando SOURCE dentro de MySQL
    Write-Host "   Restaurando datos (esto puede tomar varios minutos)..."
    Write-Host "   Ejecutando: docker exec -i maintenance_db mysql -u root -prootpass123 --default-character-set=utf8mb4 maintenance_db < $backupPath"

    # Usar redirección desde archivo local al contenedor
    Get-Content $backupPath | docker exec -i maintenance_db mysql -u root -prootpass123 --default-character-set=utf8mb4 maintenance_db

    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: Falló la restauración desde archivo. Intentando con SOURCE..."
        docker exec maintenance_db mysql -u root -prootpass123 --default-character-set=utf8mb4 maintenance_db -e "SOURCE /backup.sql;"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "ERROR: Falló la restauración con SOURCE."
            return $false
        }
    }

    Write-Host "OK: Base de datos restaurada correctamente."

    # ---------- PASO 5: VERIFICAR QUE HAY DATOS ----------
    Write-Host "`n[PASO 5] Verificando datos..."
    $tables = @("equipment", "work_orders", "users", "spare_parts", "external_services", "minutes", "line_stops")
    foreach ($table in $tables) {
        $count = docker exec maintenance_db mysql -u root -prootpass123 -e "USE maintenance_db; SELECT COUNT(*) FROM $table;" 2>$null
        if ($count) {
            Write-Host "   ${table}: $count registros"
        }
    }

    # ---------- PASO 6: REINICIAR WEB ----------
    Write-Host "`n[PASO 6] Reiniciando aplicacion web..."
    docker-compose restart web
    Start-Sleep -Seconds 5

    # ---------- PASO 7: VERIFICAR WEB ----------
    Write-Host "`n[PASO 7] Verificando aplicación web..."
    $webCheck = docker inspect --format='{{.State.Health.Status}}' maintenance_web 2>$null
    Write-Host "   Estado de web: $webCheck"

    # ---------- MOSTRAR URLS ----------
    $ports = Get-AvailablePorts
    Write-Host "`n============================================================"
    Write-Host "   PROCEDIMIENTO COMPLETADO CON EXITO"
    Write-Host "============================================================"
    Write-Host "Accede a la aplicacion en:"
    foreach ($p in $ports) {
        Write-Host "  http://localhost:$p"
    }
    Write-Host "`nRespaldo guardado en: $backupPath"
    Write-Host "`nNOTA: Si ves caracteres extraños (ñ, acentos), verifica que el archivo .env tenga:"
    Write-Host "  BASE_URL=http://localhost:5000"
    Write-Host "  y reinicia el contenedor web."

    return $true
}

# ============================================================
# ACCIONES PRINCIPALES
# ============================================================
function Start-Docker {
    Write-Host "`n=== STARTING DOCKER ENVIRONMENT ==="
    if (-not (Test-Docker)) {
        Write-Host "Docker is not installed or not available."
        return $false
    }

    $envFile = Join-Path $PSScriptRoot ".env"
    if (-not (Test-Path $envFile)) {
        Write-Host "Creating .env for Docker..."
        @"
FLASK_ENV=production
SECRET_KEY=clave-para-docker-$(Get-Date -Format 'yyyyMMddHHmmss')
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
        Write-Host ".env created."
    } else {
        $content = Get-Content $envFile
        $hasDbHost = $content | Where-Object { $_ -match "^DB_HOST=db" }
        if (-not $hasDbHost) {
            Write-Host "Updating .env for Docker..."
            $newContent = @()
            $found = @{}
            $vars = @{
                "DB_HOST" = "db"
                "DB_USER" = "maintenance_user"
                "DB_PASSWORD" = "userpass123"
                "DB_NAME" = "maintenance_db"
                "BASE_URL" = "http://localhost:5002"
            }
            foreach ($line in $content) {
                $matched = $false
                foreach ($key in $vars.Keys) {
                    if ($line -match "^$key=") {
                        $newContent += "$key=$($vars[$key])"
                        $found[$key] = $true
                        $matched = $true
                        break
                    }
                }
                if (-not $matched) { $newContent += $line }
            }
            foreach ($key in $vars.Keys) {
                if (-not $found[$key]) { $newContent += "$key=$($vars[$key])" }
            }
            $newContent | Out-File -FilePath $envFile -Encoding UTF8
            Write-Host ".env updated."
        }
    }

    Write-Host "Building images..."
    $buildOk = Retry-Command -ScriptBlock {
        docker-compose build --no-cache 2>&1 | Out-Null
        return $LASTEXITCODE -eq 0
    } -ErrorMessage "Build failed" -MaxRetries 3 -InitialDelay 5

    if (-not $buildOk) {
        Write-Host "Attempting cleanup and rebuild..."
        docker system prune -f 2>&1 | Out-Null
        $buildOk = Retry-Command -ScriptBlock {
            docker-compose build --no-cache 2>&1 | Out-Null
            return $LASTEXITCODE -eq 0
        } -ErrorMessage "Build failed again" -MaxRetries 2
    }

    if (-not $buildOk) {
        Write-Host "Failed to build images."
        return $false
    }

    Write-Host "Starting containers..."
    $upOk = $false
    for ($i = 1; $i -le 3; $i++) {
        Write-Host "   Attempt $i of 3..."
        docker-compose up -d 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $upOk = $true
            break
        }
        Write-Host "   Failed, running docker-compose down..."
        docker-compose down 2>&1 | Out-Null
        Start-Sleep -Seconds 3
    }

    if (-not $upOk) {
        Write-Host "Failed to start containers."
        return $false
    }

    $healthy = Wait-ForContainers -MaxAttempts 30 -Delay 2
    if (-not $healthy) {
        Write-Host "Containers not healthy, restarting..."
        docker-compose restart 2>&1 | Out-Null
        Start-Sleep -Seconds 5
        $healthy = Wait-ForContainers -MaxAttempts 20 -Delay 2
        if (-not $healthy) {
            Write-Host "Containers failed to become healthy. Showing logs..."
            docker-compose logs --tail=30 web 2>&1 | Out-Host
            return $false
        }
    }

    $ports = Get-AvailablePorts
    Write-Host "`nContainers started successfully."
    Write-Host "Access the app at:"
    foreach ($p in $ports) {
        Write-Host "  http://localhost:$p"
    }
    Write-Host ""
    Write-Host "If one doesn't work, try another."
    Write-Host "Chrome works best with port 5000 or 8080."
    return $true
}

function Stop-Docker {
    param([bool]$RemoveVolumes = $false)
    Write-Host "`n=== STOPPING DOCKER ENVIRONMENT ==="
    if (-not (Test-Docker)) {
        Write-Host "Docker not available."
        return
    }
    if (-not (Test-DockerContainersExist)) {
        Write-Host "No project containers found."
        return
    }
    if ($RemoveVolumes) {
        Write-Host "Removing containers and volumes..."
        docker-compose down -v
    } else {
        Write-Host "Stopping containers (preserving volumes)..."
        docker-compose down
    }
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Containers stopped successfully."
    } else {
        Write-Host "Failed to stop containers."
    }
}

function Start-Local {
    param([bool]$RunApp = $true)
    Write-Host "`n=== CONFIGURING LOCAL ENVIRONMENT ==="

    if (-not (Test-LocalEnv)) {
        Write-Host "No local virtual environment found. Creating one..."
        python -m venv .venv.local
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Failed to create virtual environment."
            return
        }
    }

    $venvPath = $null
    if (Test-Path ".venv.local") { $venvPath = ".venv.local" }
    elseif (Test-Path "venv") { $venvPath = "venv" }
    if ($venvPath) {
        $activate = Join-Path $venvPath "Scripts\Activate.ps1"
        if (Test-Path $activate) {
            . $activate
            Write-Host "Virtual environment activated."
        } else {
            Write-Host "Activation script not found."
        }
    }

    if (Test-Path "requirements.txt") {
        Write-Host "Installing dependencies..."
        pip install -r requirements.txt --quiet
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Failed to install dependencies."
        }
    }

    $envFile = ".env"
    if (Test-Path $envFile) {
        $content = Get-Content $envFile -Raw
        if ($content -match "DB_HOST=db") {
            Write-Host "Updating .env for local..."
            $newContent = $content -replace "DB_HOST=db", "DB_HOST=localhost" `
                -replace "DB_USER=maintenance_user", "DB_USER=maintenance_user" `
                -replace "DB_PASSWORD=userpass123", "DB_PASSWORD=userpass123" `
                -replace "DB_NAME=maintenance_db", "DB_NAME=maintenance_db" `
                -replace "BASE_URL=http://localhost:5002", "BASE_URL=http://localhost:5000"
            $newContent | Out-File -FilePath $envFile -Encoding UTF8
        }
    } else {
        Write-Host "Creating .env for local..."
        @"
FLASK_ENV=development
SECRET_KEY=clave-local-$(Get-Date -Format 'yyyyMMddHHmmss')
DB_HOST=localhost
DB_USER=maintenance_user
DB_PASSWORD=userpass123
DB_NAME=maintenance_db
BASE_URL=http://localhost:5000
"@ | Out-File -FilePath $envFile -Encoding UTF8
        Write-Host ".env created."
    }

    $resp = Read-Host "Run init_db.py? (Y/N)"
    if ($resp -match "^[Yy]") {
        Write-Host "Running init_db.py..."
        python init_db.py
        if ($LASTEXITCODE -eq 0) {
            Write-Host "init_db.py completed successfully."
        } else {
            Write-Host "init_db.py failed."
        }
    }

    if ($RunApp) {
        $resp2 = Read-Host "Start the application? (Y/N)"
        if ($resp2 -match "^[Yy]") {
            if (Test-Path "run_original.bat") {
                .\run_original.bat
            } elseif (Test-Path "run.bat") {
                .\run.bat
            } elseif (Test-Path "app.py") {
                python app.py
            } else {
                Write-Host "No startup script found."
            }
        }
    }
}

function Run-Migration {
    Write-Host "`n=== RUNNING MIGRATION: equipment_id NULL ==="
    if (Test-DockerContainersRunning) {
        Write-Host "Applying migration in Docker..."
        $ok = Retry-Command -ScriptBlock {
            docker exec -i maintenance_db mysql -u root -prootpass123 maintenance_db -e "ALTER TABLE work_orders MODIFY COLUMN equipment_id INT NULL;" 2>&1 | Out-Null
            return $LASTEXITCODE -eq 0
        } -ErrorMessage "Migration failed in Docker"
        if ($ok) { Write-Host "Migration applied in Docker." }
        else { Write-Host "Migration failed in Docker." }
    } else {
        Write-Host "Applying migration in Local..."
        $cmd = 'mysql -u maintenance_user -puserpass123 -h localhost -P 3306 maintenance_db -e "ALTER TABLE work_orders MODIFY COLUMN equipment_id INT NULL;"'
        Invoke-Expression $cmd 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Migration applied in Local."
        } else {
            Write-Host "Migration failed in Local. Ensure MySQL is running."
        }
    }
}

function Show-Status {
    Write-Host "`n=== CURRENT STATUS ==="
    if (Test-Docker) {
        if (Test-DockerContainersRunning) {
            Write-Host "[Docker] Containers running"
            $web = docker ps --filter "name=maintenance_web" --format "{{.Status}}" 2>$null
            $db = docker ps --filter "name=maintenance_db" --format "{{.Status}}" 2>$null
            Write-Host "  Web: $web"
            Write-Host "  DB : $db"
            $ports = Get-AvailablePorts
            Write-Host "  App available at:"
            foreach ($p in $ports) {
                Write-Host "    http://localhost:$p"
            }
        } elseif (Test-DockerContainersExist) {
            Write-Host "[Docker] Containers exist (stopped)"
        } else {
            Write-Host "[Docker] No project containers"
        }
    } else {
        Write-Host "[Docker] Not installed or not available"
    }

    Write-Host "`n[Local]"
    if (Test-LocalEnv) {
        Write-Host "  Virtual environment detected"
    } else {
        Write-Host "  Virtual environment not detected"
    }
    if (Test-LocalScript) {
        Write-Host "  Startup script available"
    } else {
        Write-Host "  Startup script not found"
    }

    $running = $false
    foreach ($p in @(5000, 5002, 8080)) {
        try {
            $response = Invoke-WebRequest -Uri "http://localhost:$p/health" -Method Head -TimeoutSec 2
            if ($response.StatusCode -eq 200) {
                Write-Host "  Local app running on port $p"
                $running = $true
                break
            }
        } catch {}
    }
    if (-not $running -and -not (Test-DockerContainersRunning)) {
        Write-Host "  Local app not detected"
    }
}

function Show-Menu {
    Clear-Host
    Write-Host "`n======================================================"
    Write-Host "   MAINTENANCE SYSTEM - ENVIRONMENT MANAGER"
    Write-Host "======================================================"

    Show-Status

    Write-Host "`n--- MAIN MENU ---"
    Write-Host " 1. Start Docker environment"
    Write-Host " 2. Stop Docker (keep volumes)"
    Write-Host " 3. Stop Docker and remove volumes"
    Write-Host " 4. Setup Local environment"
    Write-Host " 5. Run Local environment"
    Write-Host " 6. Run migration"
    Write-Host " 7. Show status"
    Write-Host " 8. Exit"
    Write-Host " 9. Full rebuild with backup"
    Write-Host "======================================================"

    $choice = Read-Host "Select an option"
    switch ($choice) {
        "1" { Start-Docker; Read-Host "Press Enter" }
        "2" { Stop-Docker -RemoveVolumes $false; Read-Host "Press Enter" }
        "3" {
            $confirm = Read-Host "This will DELETE ALL DATA. Type 'DELETE' to confirm"
            if ($confirm -eq "DELETE") { Stop-Docker -RemoveVolumes $true }
            Read-Host "Press Enter"
        }
        "4" { Start-Local -RunApp $false; Read-Host "Press Enter" }
        "5" { Start-Local -RunApp $true }
        "6" { Run-Migration; Read-Host "Press Enter" }
        "7" { Show-Status; Read-Host "Press Enter" }
        "8" { exit 0 }
        "9" { Invoke-FullRebuild; Read-Host "Press Enter" }
        default { Write-Host "Invalid option"; Start-Sleep -Seconds 1 }
    }
    if ($choice -ne "5" -and $choice -ne "8") { Show-Menu }
}

# ============================================================
# ENTRY POINT
# ============================================================
if ($Action) {
    switch ($Action.ToLower()) {
        "docker-up" { Start-Docker }
        "docker-down" { Stop-Docker -RemoveVolumes $false }
        "docker-down-v" { Stop-Docker -RemoveVolumes $true }
        "local" { Start-Local -RunApp $true }
        "local-init" { Start-Local -RunApp $false }
        "status" { Show-Status }
        "migrate" { Run-Migration }
        "full-rebuild" { Invoke-FullRebuild }
        default {
            Write-Host "Unknown action. Options: docker-up, docker-down, docker-down-v, local, local-init, status, migrate, full-rebuild"
            exit 1
        }
    }
} else {
    Show-Menu
}
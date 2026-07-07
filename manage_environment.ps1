#!/usr/bin/env pwsh
<#
.SYNOPSIS
  Gestor de entornos para el Sistema de Mantenimiento.
  Soporta Docker y Local. Muestra múltiples puertos para compatibilidad con navegadores.
#>
param(
    [string]$Action,
    [switch]$SafeMode,
    [switch]$AutoRepair,
    [switch]$Verbose
)

# Colores (con nombres simples)
$Green = "Green"
$Yellow = "Yellow"
$Red = "Red"
$Cyan = "Cyan"
$Magenta = "Magenta"
$White = "White"
$Gray = "Gray"

function Write-Color {
    param($Text, $Color = "White")
    Write-Host $Text -ForegroundColor $Color
}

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
        # Puertos por defecto (compatibles con docker-compose.yml)
        $ports = @("5000", "5002", "8080")
    }
    # Limpiar duplicados y ordenar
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
        Write-Color "   Attempt $attempt of $MaxRetries..." $Yellow
        $result = & $ScriptBlock
        if ($LASTEXITCODE -eq 0 -or $result -eq $true) {
            Write-Color "   OK" $Green
            return $true
        }
        Write-Color "   Failed (code $LASTEXITCODE)" $Red
        if ($attempt -lt $MaxRetries) {
            Write-Color "   Retrying in $delay seconds..." $Yellow
            Start-Sleep -Seconds $delay
            $delay = $delay * 2
        }
    }
    Write-Color "Error: $ErrorMessage after $MaxRetries attempts." $Red
    return $false
}

function Wait-ForContainers {
    param([int]$MaxAttempts = 30, [int]$Delay = 2)
    Write-Color "Waiting for containers to be healthy..." $Yellow
    $attempt = 0
    while ($attempt -lt $MaxAttempts) {
        $attempt++
        $web = docker inspect --format='{{.State.Health.Status}}' maintenance_web 2>$null
        $db = docker inspect --format='{{.State.Health.Status}}' maintenance_db 2>$null
        if ($web -eq "healthy" -and $db -eq "healthy") {
            Write-Color "Containers healthy." $Green
            return $true
        }
        Write-Host "   Waiting... (attempt $attempt/$MaxAttempts)  Web: $web  DB: $db"
        Start-Sleep -Seconds $Delay
    }
    Write-Color "Timeout: containers not healthy." $Red
    return $false
}

# ============================================================
# ACCIONES PRINCIPALES
# ============================================================
function Start-Docker {
    Write-Color "`n=== STARTING DOCKER ENVIRONMENT ===" $Cyan
    if (-not (Test-Docker)) {
        Write-Color "Docker is not installed or not available." $Red
        return $false
    }

    # Ensure .env for Docker
    $envFile = Join-Path $PSScriptRoot ".env"
    if (-not (Test-Path $envFile)) {
        Write-Color "Creating .env for Docker..." $Yellow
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
        Write-Color ".env created." $Green
    } else {
        # Ensure Docker-specific settings
        $content = Get-Content $envFile
        $hasDbHost = $content | Where-Object { $_ -match "^DB_HOST=db" }
        if (-not $hasDbHost) {
            Write-Color "Updating .env for Docker..." $Yellow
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
            Write-Color ".env updated." $Green
        }
    }

    # Build
    Write-Color "Building images..." $Yellow
    $buildOk = Retry-Command -ScriptBlock {
        docker-compose build --no-cache 2>&1 | Out-Null
        return $LASTEXITCODE -eq 0
    } -ErrorMessage "Build failed" -MaxRetries 3 -InitialDelay 5

    if (-not $buildOk) {
        Write-Color "Attempting cleanup and rebuild..." $Yellow
        docker system prune -f 2>&1 | Out-Null
        $buildOk = Retry-Command -ScriptBlock {
            docker-compose build --no-cache 2>&1 | Out-Null
            return $LASTEXITCODE -eq 0
        } -ErrorMessage "Build failed again" -MaxRetries 2
    }

    if (-not $buildOk) {
        Write-Color "Failed to build images." $Red
        return $false
    }

    # Up
    Write-Color "Starting containers..." $Yellow
    $upOk = $false
    for ($i = 1; $i -le 3; $i++) {
        Write-Color "   Attempt $i of 3..." $Yellow
        docker-compose up -d 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $upOk = $true
            break
        }
        Write-Color "   Failed, running docker-compose down..." $Yellow
        docker-compose down 2>&1 | Out-Null
        Start-Sleep -Seconds 3
    }

    if (-not $upOk) {
        Write-Color "Failed to start containers." $Red
        return $false
    }

    # Health check
    $healthy = Wait-ForContainers -MaxAttempts 30 -Delay 2
    if (-not $healthy) {
        Write-Color "Containers not healthy, restarting..." $Yellow
        docker-compose restart 2>&1 | Out-Null
        Start-Sleep -Seconds 5
        $healthy = Wait-ForContainers -MaxAttempts 20 -Delay 2
        if (-not $healthy) {
            Write-Color "Containers failed to become healthy. Showing logs..." $Red
            docker-compose logs --tail=30 web 2>&1 | Out-Host
            return $false
        }
    }

    # ============================================================
    # MOSTRAR TODAS LAS URLS DISPONIBLES
    # ============================================================
    $ports = Get-AvailablePorts
    Write-Color "`nContainers started successfully." $Green
    Write-Color "Access the app at:" $Green
    foreach ($p in $ports) {
        Write-Color "  http://localhost:$p" $White
    }
    Write-Color "" $White
    Write-Color "If one doesn't work, try another." $Yellow
    Write-Color "Chrome works best with port 5000 or 8080." $Yellow
    return $true
}

function Stop-Docker {
    param([bool]$RemoveVolumes = $false)
    Write-Color "`n=== STOPPING DOCKER ENVIRONMENT ===" $Cyan
    if (-not (Test-Docker)) {
        Write-Color "Docker not available." $Yellow
        return
    }
    if (-not (Test-DockerContainersExist)) {
        Write-Color "No project containers found." $Yellow
        return
    }
    if ($RemoveVolumes) {
        Write-Color "Removing containers and volumes..." $Yellow
        docker-compose down -v
    } else {
        Write-Color "Stopping containers (preserving volumes)..." $Yellow
        docker-compose down
    }
    if ($LASTEXITCODE -eq 0) {
        Write-Color "Containers stopped successfully." $Green
    } else {
        Write-Color "Failed to stop containers." $Red
    }
}

function Start-Local {
    param([bool]$RunApp = $true)
    Write-Color "`n=== CONFIGURING LOCAL ENVIRONMENT ===" $Cyan

    if (-not (Test-LocalEnv)) {
        Write-Color "No local virtual environment found. Creating one..." $Yellow
        python -m venv .venv.local
        if ($LASTEXITCODE -ne 0) {
            Write-Color "Failed to create virtual environment." $Red
            return
        }
    }

    # Activate
    $venvPath = $null
    if (Test-Path ".venv.local") { $venvPath = ".venv.local" }
    elseif (Test-Path "venv") { $venvPath = "venv" }
    if ($venvPath) {
        $activate = Join-Path $venvPath "Scripts\Activate.ps1"
        if (Test-Path $activate) {
            . $activate
            Write-Color "Virtual environment activated." $Green
        } else {
            Write-Color "Activation script not found." $Red
        }
    }

    # Install dependencies (if requirements.txt exists)
    if (Test-Path "requirements.txt") {
        Write-Color "Installing dependencies..." $Yellow
        pip install -r requirements.txt --quiet
        if ($LASTEXITCODE -ne 0) {
            Write-Color "Failed to install dependencies." $Red
        }
    }

    # Ensure .env for local
    $envFile = ".env"
    if (Test-Path $envFile) {
        $content = Get-Content $envFile -Raw
        if ($content -match "DB_HOST=db") {
            Write-Color "Updating .env for local..." $Yellow
            $newContent = $content -replace "DB_HOST=db", "DB_HOST=localhost" `
                -replace "DB_USER=maintenance_user", "DB_USER=maintenance_user" `
                -replace "DB_PASSWORD=userpass123", "DB_PASSWORD=userpass123" `
                -replace "DB_NAME=maintenance_db", "DB_NAME=maintenance_db" `
                -replace "BASE_URL=http://localhost:5002", "BASE_URL=http://localhost:5000"
            $newContent | Out-File -FilePath $envFile -Encoding UTF8
        }
    } else {
        Write-Color "Creating .env for local..." $Yellow
        @"
FLASK_ENV=development
SECRET_KEY=clave-local-$(Get-Date -Format 'yyyyMMddHHmmss')
DB_HOST=localhost
DB_USER=maintenance_user
DB_PASSWORD=userpass123
DB_NAME=maintenance_db
BASE_URL=http://localhost:5000
"@ | Out-File -FilePath $envFile -Encoding UTF8
        Write-Color ".env created." $Green
    }

    # Run init_db
    $resp = Read-Host "Run init_db.py? (Y/N)"
    if ($resp -match "^[Yy]") {
        Write-Color "Running init_db.py..." $Yellow
        python init_db.py
        if ($LASTEXITCODE -eq 0) {
            Write-Color "init_db.py completed successfully." $Green
        } else {
            Write-Color "init_db.py failed." $Red
        }
    }

    # Run app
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
                Write-Color "No startup script found." $Red
            }
        }
    }
}

function Run-Migration {
    Write-Color "`n=== RUNNING MIGRATION: equipment_id NULL ===" $Cyan
    if (Test-DockerContainersRunning) {
        Write-Color "Applying migration in Docker..." $Yellow
        $ok = Retry-Command -ScriptBlock {
            docker exec -i maintenance_db mysql -u root -prootpass123 maintenance_db -e "ALTER TABLE work_orders MODIFY COLUMN equipment_id INT NULL;" 2>&1 | Out-Null
            return $LASTEXITCODE -eq 0
        } -ErrorMessage "Migration failed in Docker"
        if ($ok) { Write-Color "Migration applied in Docker." $Green }
        else { Write-Color "Migration failed in Docker." $Red }
    } else {
        Write-Color "Applying migration in Local..." $Yellow
        $cmd = 'mysql -u maintenance_user -puserpass123 -h localhost -P 3306 maintenance_db -e "ALTER TABLE work_orders MODIFY COLUMN equipment_id INT NULL;"'
        Invoke-Expression $cmd 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Color "Migration applied in Local." $Green
        } else {
            Write-Color "Migration failed in Local. Ensure MySQL is running." $Red
        }
    }
}

function Show-Status {
    Write-Color "`n=== CURRENT STATUS ===" $Cyan
    if (Test-Docker) {
        if (Test-DockerContainersRunning) {
            Write-Color "[Docker] Containers running" $Green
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
            Write-Color "[Docker] Containers exist (stopped)" $Yellow
        } else {
            Write-Color "[Docker] No project containers" $Yellow
        }
    } else {
        Write-Color "[Docker] Not installed or not available" $Red
    }

    Write-Color "`n[Local]" $Cyan
    if (Test-LocalEnv) {
        Write-Color "  Virtual environment detected" $Green
    } else {
        Write-Color "  Virtual environment not detected" $Yellow
    }
    if (Test-LocalScript) {
        Write-Color "  Startup script available" $Green
    } else {
        Write-Color "  Startup script not found" $Yellow
    }

    # Check local app
    $running = $false
    foreach ($p in @(5000, 5002, 8080)) {
        try {
            $response = Invoke-WebRequest -Uri "http://localhost:$p/health" -Method Head -TimeoutSec 2
            if ($response.StatusCode -eq 200) {
                Write-Color "  Local app running on port $p" $Green
                $running = $true
                break
            }
        } catch {}
    }
    if (-not $running -and -not (Test-DockerContainersRunning)) {
        Write-Color "  Local app not detected" $Red
    }
}

function Show-Menu {
    Clear-Host
    Write-Color "`n======================================================" $Cyan
    Write-Color "   MAINTENANCE SYSTEM - ENVIRONMENT MANAGER" $Cyan
    Write-Color "======================================================" $Cyan

    Show-Status

    Write-Color "`n--- MAIN MENU ---" $Yellow
    Write-Color " 1. Start Docker environment" $Green
    Write-Color " 2. Stop Docker (keep volumes)" $Yellow
    Write-Color " 3. Stop Docker and remove volumes" $Red
    Write-Color " 4. Setup Local environment" $Cyan
    Write-Color " 5. Run Local environment" $Cyan
    Write-Color " 6. Run migration" $Magenta
    Write-Color " 7. Show status" $White
    Write-Color " 8. Exit" $White
    Write-Color "======================================================" $Cyan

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
        default { Write-Color "Invalid option" $Red; Start-Sleep -Seconds 1 }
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
        default {
            Write-Color "Unknown action. Options: docker-up, docker-down, docker-down-v, local, local-init, status, migrate" $Red
            exit 1
        }
    }
} else {
    Show-Menu
}